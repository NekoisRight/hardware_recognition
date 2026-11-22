# -*- coding: utf-8 -*-
"""
⑥ 数据清洗 + 无泄漏划分

处理链：
    1. 精确/近重复去重（同一张图只保留一张，优先保留清晰、面积大的）
    2. 应用人工复核后的标签决策 data_clean_overrides.json
       - action=remove  ：剔除（错标、无关、广告图、包装盒等）
       - action=relabel ：改到正确类别
    3. 按“重复簇”整体划分 train / val / test（70% / 10% / 20%），
       保证同一张图的不同版本不会同时出现在训练集和测试集里（无泄漏）
    4. 复制到 hardware_images_split_v2/，并输出清单供后续训练/审计复用

输出：
    hardware_images_split_v2/{train,val,test}/<类别>/*.jpg
    reports/clean_manifest.json     清洗后每张图：来源、类别、所在划分、重复组
    reports/clean_report.json       清洗统计（前后对比、每个决策是否命中）
    reports/review_sheets/class_*.png  按类别的人工复核拼图（可选）

运行方式（必须在 hardware_recognition 目录下）：
    python 6.clean_data.py                 # 完整清洗 + 划分
    python 6.clean_data.py --dry-run       # 只看统计，不写文件
    python 6.clean_data.py --review-sheets # 顺便生成每类复核拼图
"""

import argparse
import os
import re
import shutil
from collections import Counter, defaultdict

import numpy as np

import hw_common as hw

OVERRIDES_PATH = './data_clean_overrides.json'
OUT_DIR = './hardware_images_split_v2'
SPLIT_RATIOS = (0.70, 0.10, 0.20)      # train / val / test
SEED = 42

# 与 5.audit_data.py 保持一致的近重复阈值
DHASH_DIST = 6
AHASH_DIST = 8
MAD_THRESH = 0.035
ASPECT_TOL = 0.08


def load_overrides(path):
    """读取人工复核决策；文件不存在时返回空决策（只做去重）

    返回 (decisions, removes, relabels)：
        decisions: [{'path','action','to','reason'}, ...]（原始顺序，便于回溯）
        removes:   set(path)
        relabels:  dict(path -> 目标类别)
    """
    data = hw.load_json(path, default=None)
    if not data:
        print(f"未找到人工复核决策文件（{path}），本次只做去重 + 无泄漏划分")
        print("  提示：先运行 7.train_teacher.py --mode oof 生成可疑清单，复核后写入该文件")
        return [], set(), {}
    decisions = []
    norm = lambda p: os.path.normpath(p).replace('\\', '/')
    for d in data.get('decisions', []):
        action = str(d.get('action', '')).lower()
        p = norm(d.get('path', ''))
        if not p:
            continue
        if action == 'remove':
            decisions.append({'path': p, 'action': 'remove', 'to': '', 'reason': d.get('reason', '')})
        elif action == 'relabel':
            target = d.get('to') or d.get('to_class') or d.get('class')
            if not target:
                print(f"[忽略] relabel 决策缺少目标类别：{d}")
                continue
            decisions.append({'path': p, 'action': 'relabel', 'to': target,
                              'reason': d.get('reason', '')})
        else:
            print(f"[忽略] 未知 action：{d}")
    removes = {d['path'] for d in decisions if d['action'] == 'remove'}
    relabels = {d['path']: d['to'] for d in decisions if d['action'] == 'relabel'}
    print(f"人工复核决策：剔除 {len(removes)} 张，改标 {len(relabels)} 张，"
          f"共 {len(decisions)} 条")
    return decisions, removes, relabels


def make_decision_sheets(decisions, class_names):
    """把决策涉及的图片渲染成拼图，方便人工二次确认（剔除/改标各一组）"""
    sheet_dir = os.path.join(hw.REPORT_DIR, 'review_sheets')
    hw.ensure_dir(sheet_dir)
    groups = {'remove': [], 'relabel': []}
    for d in decisions:
        path = d['path']
        cls = os.path.basename(os.path.dirname(path))
        base = os.path.basename(path)
        if not os.path.exists(path):
            print(f"[警告] 决策路径不存在：{path}")
            continue
        if d['action'] == 'remove':
            groups['remove'].append((path, f"{cls}/{base} {d['reason']}"))
        else:
            groups['relabel'].append((path, f"{base} -> {d['to']} {d['reason']}"))
    for action, items in groups.items():
        if not items:
            continue
        items.sort(key=lambda x: x[0])
        for page in range(0, len(items), 24):
            out = os.path.join(sheet_dir, f'decisions_{action}_{page // 24 + 1:02d}.png')
            title = ('待剔除图片' if action == 'remove' else '待改标图片') + \
                    f' 第{page // 24 + 1}页（共{(len(items) - 1) // 24 + 1}页，{len(items)} 张）'
            hw.make_contact_sheet(items[page:page + 24], out, cols=6, cell=200, title=title)
            print(f'  决策复核拼图：{out}')
    return groups


def dedupe(samples, labels, bounds, paths):
    """返回 (保留的样本下标集合, 重复簇列表, 簇代表)

    bounds: 同一张图可能是同一重复簇里的一张；簇内只保留一张。
    """
    fp = hw.compute_fingerprints(paths)
    pairs = hw.find_dup_pairs(fp, dhash_dist=DHASH_DIST, ahash_dist=AHASH_DIST,
                              mad=MAD_THRESH, same_aspect=ASPECT_TOL)
    clusters = hw.build_clusters(len(paths), pairs)
    return fp, pairs, clusters


def build_groups(clusters, n):
    """每个样本的重复组 id（无重复的样本各自成组）"""
    group_of = list(range(n))
    for gid, c in enumerate(clusters):
        for i in c:
            group_of[i] = gid
    return group_of


def group_stratified_split(records, ratios, seed):
    """按类别 + 重复组 划分 train/val/test

    records: [{'class': str, 'group': int}, ...]
    返回 [{'class','group','split'}, ...]
    """
    rng = np.random.RandomState(seed)
    by_class = defaultdict(list)
    for r in records:
        by_class[r['class']].append(r)

    out = []
    for cls, recs in by_class.items():
        groups = defaultdict(list)
        for r in recs:
            groups[r['group']].append(r)
        gids = sorted(groups.keys())
        rng.shuffle(gids)
        # 大组优先分配，尽量让每个划分的图片数贴近目标比例
        gids.sort(key=lambda g: len(groups[g]), reverse=True)

        total = len(recs)
        targets = {name: int(total * ratio) for name, ratio in
                   zip(('train', 'val', 'test'), ratios)}
        counts = {k: 0 for k in targets}
        assigned = {}
        # 先分 val / test（数量少，先满足），再剩下的全部进 train
        for name in ('test', 'val'):
            for gid in gids:
                if gid in assigned:
                    continue
                size = len(groups[gid])
                if counts[name] + size <= targets[name]:
                    assigned[gid] = name
                    counts[name] += size
        for gid in gids:
            if gid not in assigned:
                assigned[gid] = 'train'
                counts['train'] += len(groups[gid])

        # 兜底：val / test 若为空，从 train 里挪一个最小的组过去
        for name in ('test', 'val'):
            if counts[name] == 0:
                train_gids = [g for g in gids if assigned.get(g) == 'train']
                if len(train_gids) > 1:
                    gid = min(train_gids, key=lambda g: len(groups[g]))
                    assigned[gid] = name
                    counts[name] += len(groups[gid])
                    counts['train'] -= len(groups[gid])

        for r in recs:
            r2 = dict(r)
            r2['split'] = assigned[r['group']]
            out.append(r2)
    return out


def convert_review_tsv(tsv_path, out_path):
    """把人工/AI 复核记录的 TSV 转成 data_clean_overrides.json

    每行格式（竖线或制表符分隔）：
        文件名 | remove  | -    | 理由
        文件名 | relabel | 目标类别 | 理由
    类别由文件名前缀推断（如 CPU_102.jpg -> CPU），路径为 hardware_images/<类别>/<文件名>。
    """
    if not os.path.exists(tsv_path):
        print(f'[from-tsv] 找不到复核文件：{tsv_path}')
        return None
    decisions, seen = [], {}
    skipped = 0
    with open(tsv_path, 'r', encoding='utf-8-sig') as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith('```') or line.startswith('TOTAL') \
                    or line.startswith('SHEET_OK') or line.startswith('#'):
                continue
            parts = [p.strip() for p in (re.split(r'[|\t]', line))]
            if len(parts) < 2:
                skipped += 1
                continue
            fname, action = parts[0], parts[1].lower()
            target = parts[2] if len(parts) > 2 else ''
            reason = parts[3] if len(parts) > 3 else ''
            cls = fname.split('_')[0]
            # 复核记录里可能省略扩展名，这里逐个后缀尝试
            candidates = []
            if os.path.splitext(fname)[1].lower() in hw.VALID_EXTS:
                candidates.append(f'{hw.DATA_DIR}/{cls}/{fname}')
            else:
                candidates += [f'{hw.DATA_DIR}/{cls}/{fname}{ext}'
                               for ext in ('.jpg', '.jpeg', '.png', '.bmp')]
            path = next((c for c in candidates if os.path.exists(c)), None)
            if action not in ('remove', 'relabel'):
                skipped += 1
                continue
            if action == 'relabel' and (not target or target == '-'):
                skipped += 1
                continue
            if not os.path.exists(path):
                print(f'[from-tsv] 第{lineno}行文件不存在，跳过：{path}')
                skipped += 1
                continue
            if path in seen:
                skipped += 1
                continue
            seen[path] = True
            decisions.append({
                'path': os.path.normpath(path).replace('\\', '/'),
                'action': action,
                'to': target if action == 'relabel' else '',
                'reason': reason,
                'source': f'{os.path.basename(tsv_path)}:{lineno}',
            })

    by_action = Counter(d['action'] for d in decisions)
    by_class = Counter(os.path.basename(os.path.dirname(d['path'])) for d in decisions)
    payload = {
        'version': 1,
        'note': '人工视觉复核结果（错标/无关图片处理）。由 6.clean_data.py --from-tsv 生成。',
        'source': os.path.basename(tsv_path),
        'decisions': decisions,
    }
    hw.save_json(payload, out_path)
    print(f'[from-tsv] 已转换 {len(decisions)} 条决策（跳过 {skipped} 行）-> {out_path}')
    print('           动作：' + ', '.join(f'{k}:{v}' for k, v in by_action.items()))
    print('           类别：' + ', '.join(f'{k}:{v}' for k, v in by_class.items()))
    return payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true', help='只统计，不写文件')
    parser.add_argument('--review-sheets', action='store_true', help='生成每类复核拼图')
    parser.add_argument('--decision-sheets', action='store_true',
                        help='只把决策文件里的图片渲染成拼图，供人工二次确认')
    parser.add_argument('--from-tsv', default='', help='从复核 TSV 生成决策 JSON')
    parser.add_argument('--convert-only', action='store_true',
                        help='配合 --from-tsv：只生成决策 JSON，不做清洗/划分')
    parser.add_argument('--overrides', default=OVERRIDES_PATH)
    args = parser.parse_args()

    if args.from_tsv:
        if convert_review_tsv(args.from_tsv, args.overrides) is None:
            return 1
        if args.convert_only:
            return 0

    hw.set_seed(SEED)
    hw.ensure_dir(hw.REPORT_DIR)

    print("=" * 78)
    print("① 扫描原始数据")
    print("=" * 78)
    samples, class_names = hw.collect_samples(hw.DATA_DIR)
    paths = [p for p, _ in samples]
    cls_of = [class_names[l] for _, l in samples]
    n = len(samples)
    print(f"原始图片：{n} 张，类别：{class_names}")

    # 人工决策可以先于指纹加载：方便用 --decision-sheets 单独复核决策文件
    decisions, removes, relabels = load_overrides(args.overrides)
    if args.decision_sheets:
        make_decision_sheets(decisions, class_names)
        return 0

    print("\n" + "=" * 78)
    print("② 指纹 + 近重复检测")
    print("=" * 78)
    fp, pairs, clusters = dedupe(samples, None, None, paths)
    print(f"近重复候选对：{len(pairs)}，重复簇：{len(clusters)}")

    # ---------- 应用人工决策 ----------
    applied_remove, applied_relabel, missed = [], [], []
    kept = []
    for i, p in enumerate(paths):
        rel = os.path.relpath(p, '.').replace('\\', '/')
        if rel in removes:
            applied_remove.append(rel)
            continue
        if rel in relabels:
            target = relabels[rel]
            if target not in class_names:
                print(f"[警告] 未知目标类别 {target}，跳过改标：{rel}")
            else:
                applied_relabel.append((rel, cls_of[i], target))
                cls_of[i] = target
        kept.append(i)
    known_removes = set(removes)
    known_relabels = set(relabels)
    for rel in known_removes:
        if rel not in set(os.path.relpath(p, '.').replace('\\', '/') for p in paths):
            missed.append(rel)
    for rel in known_relabels:
        if rel not in set(os.path.relpath(p, '.').replace('\\', '/') for p in paths):
            missed.append(rel)
    if missed:
        print(f"[警告] 有 {len(missed)} 条决策路径在原始数据中不存在：{missed[:5]}")

    # ---------- 去重 ----------
    # 簇内若被人工剔除/改标，重新挑代表
    group_of = build_groups(clusters, n)
    kept_set = set(kept)
    removed_by_dedupe = []
    final_keep = list(kept_set)
    for c in clusters:
        members = [i for i in c if i in kept_set]
        if len(members) <= 1:
            continue
        # 代表：面积最大、清晰度高优先
        rep = max(members, key=lambda i: (fp['size'][i][0] * fp['size'][i][1], fp['sharpness'][i]))
        for i in members:
            if i != rep:
                kept_set.discard(i)
                removed_by_dedupe.append(i)

    final_idx = sorted(kept_set)
    print(f"去重丢弃 {len(removed_by_dedupe)} 张，人工剔除 {len(applied_remove)} 张，"
          f"改标 {len(applied_relabel)} 张 -> 剩余 {len(final_idx)} 张")

    # ---------- 划分 ----------
    print("\n" + "=" * 78)
    print("③ 按重复组做 70/10/20 分层划分（同一张图不跨集合）")
    print("=" * 78)
    records = [{'idx': i, 'class': cls_of[i], 'group': group_of[i]} for i in final_idx]
    records = group_stratified_split(records, SPLIT_RATIOS, SEED)

    split_stats = Counter()
    for r in records:
        split_stats[(r['split'], r['class'])] += 1
    for split in ('train', 'val', 'test'):
        row = [f"{split:5s}"] + [f"{c}:{split_stats[(split, c)]:3d}" for c in class_names]
        print('  ' + '  '.join(row))

    # ---------- 写出 ----------
    if args.dry_run:
        print("\n[dry-run] 不写文件")
        return 0

    if os.path.exists(OUT_DIR):
        print(f"\n删除旧目录：{OUT_DIR}")
        shutil.rmtree(OUT_DIR)
    for split in ('train', 'val', 'test'):
        for cls in class_names:
            os.makedirs(os.path.join(OUT_DIR, split, cls), exist_ok=True)

    used_names = defaultdict(set)
    manifest = []
    for r in sorted(records, key=lambda x: (x['split'], x['class'], x['idx'])):
        src = paths[r['idx']]
        cls = r['class']
        base = os.path.basename(src)
        dst_dir = os.path.join(OUT_DIR, r['split'], cls)
        name, ext = os.path.splitext(base)
        k = 1
        while base in used_names[dst_dir]:
            base = f"{name}_{k}{ext}"
            k += 1
        used_names[dst_dir].add(base)
        dst = os.path.join(dst_dir, base)
        shutil.copy2(src, dst)
        manifest.append({
            'path': dst.replace('\\', '/'),
            'source': os.path.relpath(src, '.').replace('\\', '/'),
            'class': cls,
            'split': r['split'],
            'group': int(r['group']),
            'md5': fp['md5'][r['idx']],
        })

    report = {
        'source': hw.DATA_DIR,
        'output': OUT_DIR,
        'split_ratios': SPLIT_RATIOS,
        'seed': SEED,
        'total_before': n,
        'total_after': len(records),
        'removed_by_overrides': len(applied_remove),
        'relabeled': len(applied_relabel),
        'removed_by_dedupe': len(removed_by_dedupe),
        'dup_pairs': len(pairs),
        'dup_clusters': len(clusters),
        'per_class_before': dict(Counter(cls_of)),
        'per_split_class': {f'{s}/{c}': split_stats[(s, c)] for s in ('train', 'val', 'test')
                            for c in class_names},
        'decisions_applied': {
            'remove': applied_remove,
            'relabel': [{'path': p, 'from': a, 'to': b} for p, a, b in applied_relabel],
            'missing': missed,
        },
    }
    hw.save_json(manifest, os.path.join(hw.REPORT_DIR, 'clean_manifest.json'))
    hw.save_json(report, os.path.join(hw.REPORT_DIR, 'clean_report.json'))

    print("\n" + "=" * 78)
    print("④ 清洗结果")
    print("=" * 78)
    rows = []
    for cls in class_names:
        total_cls = sum(1 for r in records if r['class'] == cls)
        rows.append([cls, sum(1 for c in cls_of if c == cls), total_cls,
                     split_stats[('train', cls)], split_stats[('val', cls)],
                     split_stats[('test', cls)]])
    print(hw.format_table(['类别', '原图数', '清洗后', 'train', 'val', 'test'], rows))
    print(f"\n清洗后总图片：{len(records)}（原 {n}）；输出目录：{os.path.abspath(OUT_DIR)}")
    print(f"清单：{os.path.join(hw.REPORT_DIR, 'clean_manifest.json')}")

    # ---------- 复核拼图 ----------
    if args.review_sheets:
        print("\n生成按类别复核拼图...")
        sheet_dir = os.path.join(hw.REPORT_DIR, 'review_sheets')
        hw.ensure_dir(sheet_dir)
        per_class = defaultdict(list)
        for m in manifest:
            per_class[m['class']].append(m)
        for cls, items in per_class.items():
            items = sorted(items, key=lambda m: (m['split'], m['source']))
            cells = [(m['source'], f"{os.path.basename(m['source'])} [{m['split'][0]}]")
                     for m in items]
            for page in range(0, len(cells), 40):
                out = os.path.join(sheet_dir, f'class_{cls}_{page // 40 + 1:02d}.png')
                hw.make_contact_sheet(cells[page:page + 40], out, cols=8, cell=180,
                                      title=f'{cls} 第{page // 40 + 1}页（共{(len(cells) - 1) // 40 + 1}页）')
            print(f"  {cls}: {len(cells)} 张 -> {(len(cells) - 1) // 40 + 1} 页")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
