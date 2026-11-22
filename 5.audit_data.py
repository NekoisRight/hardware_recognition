# -*- coding: utf-8 -*-
"""
⑤ 数据审计（不改动任何原图，只做诊断）

检查项：
    1. 每类数量 / 损坏文件 / 尺寸 / 清晰度
    2. 精确重复（MD5 相同）
    3. 近重复（dHash + aHash + 像素复核），并聚类
    4. 跨类别重复 —— 同一张图被标成两个类别（标签冲突）
    5. 旧 8:2 划分的泄漏：测试集里的图在训练集里有同源副本

输出：
    reports/image_manifest.json        每张图的指纹与质量指标
    reports/audit.json                 审计结果（供 6.clean_data.py 使用）
    reports/audit_summary.txt          可读摘要
    reports/review_sheets/*.png        人工复核拼图

运行方式（必须在 hardware_recognition 目录下）：
    python 5.audit_data.py
"""

import os
import sys
from collections import Counter, defaultdict

import numpy as np

import hw_common as hw

# 近重复判定阈值（保守：宁可漏掉，也不要把不同产品误判成重复）
DHASH_DIST = 6
AHASH_DIST = 8
MAD_THRESH = 0.035
ASPECT_TOL = 0.08


def count_files(root):
    """统计旧划分目录里每类文件数"""
    out = {}
    if not os.path.isdir(root):
        return out
    for cls in hw.class_names_of(root):
        folder = os.path.join(root, cls)
        files = [n for n in os.listdir(folder)
                 if os.path.splitext(n)[1].lower() in hw.VALID_EXTS]
        out[cls] = files
    return out


def main():
    hw.set_seed(42)
    hw.ensure_dir(hw.REPORT_DIR)
    hw.ensure_dir(os.path.join(hw.REPORT_DIR, 'review_sheets'))

    root = hw.DATA_DIR
    if not os.path.isdir(root):
        print(f"未找到原始数据目录：{root}")
        return 1

    print("=" * 78)
    print("① 扫描原始图片")
    print("=" * 78)
    samples, class_names = hw.collect_samples(root)
    paths = [p for p, _ in samples]
    labels = [l for _, l in samples]
    n = len(samples)
    if n == 0:
        print("没有可用图片")
        return 1
    print(f"合计 {n} 张，类别 {class_names}")

    print("\n" + "=" * 78)
    print("② 计算指纹（MD5 + dHash + aHash + 缩略图 + 清晰度）")
    print("=" * 78)
    fp = hw.compute_fingerprints(paths)

    # ---------- 每类基础统计 ----------
    per_class = {}
    for ci, cls in enumerate(class_names):
        idxs = [i for i, l in enumerate(labels) if l == ci]
        sizes = [fp['size'][i] for i in idxs]
        areas = [w * h for w, h in sizes]
        sharp = [float(fp['sharpness'][i]) for i in idxs]
        per_class[cls] = {
            'count': len(idxs),
            'unique_md5': len({fp['md5'][i] for i in idxs}),
            'tiny_images': sum(1 for w, h in sizes if min(w, h) < 128),
            'area_median': int(np.median(areas)) if areas else 0,
            'sharpness_median': round(float(np.median(sharp)), 1) if sharp else 0.0,
            'sharpness_p10': round(float(np.percentile(sharp, 10)), 1) if sharp else 0.0,
            'aspect_median': round(float(np.median([w / max(1, h) for w, h in sizes])), 3),
        }

    # ---------- 精确重复 ----------
    print("\n" + "=" * 78)
    print("③ 精确重复（MD5）")
    print("=" * 78)
    by_md5 = defaultdict(list)
    for i, m in enumerate(fp['md5']):
        if m:
            by_md5[m].append(i)
    exact_groups = [v for v in by_md5.values() if len(v) > 1]
    exact_dups = sum(len(g) - 1 for g in exact_groups)
    exact_cross = []
    for g in exact_groups:
        clss = {class_names[labels[i]] for i in g}
        if len(clss) > 1:
            exact_cross.append(g)
    print(f"MD5 完全相同的图片组：{len(exact_groups)} 组，冗余 {exact_dups} 张")
    print(f"其中跨类别重复（标签冲突）：{len(exact_cross)} 组")
    for g in exact_cross[:20]:
        desc = ', '.join(f"{class_names[labels[i]]}/{os.path.basename(paths[i])}" for i in g)
        print(f"    - {desc}")

    # ---------- 近重复 ----------
    print("\n" + "=" * 78)
    print("④ 近重复（dHash<=%d, aHash<=%d, 像素MAD<=%.3f）"
          % (DHASH_DIST, AHASH_DIST, MAD_THRESH))
    print("=" * 78)
    pairs = hw.find_dup_pairs(fp, dhash_dist=DHASH_DIST, ahash_dist=AHASH_DIST,
                              mad=MAD_THRESH, same_aspect=ASPECT_TOL)
    clusters = hw.build_clusters(n, pairs)
    print(f"近重复候选对：{len(pairs)} 对；聚成 {len(clusters)} 个簇")
    if pairs:
        dvals = Counter(p[2]['dhash'] for p in pairs)
        print("  dHash 距离分布：" + ', '.join(f"{k}:{v}" for k, v in sorted(dvals.items())))

    cross_clusters = []
    for c in clusters:
        clss = {class_names[labels[i]] for i in c}
        if len(clss) > 1:
            cross_clusters.append(c)
    print(f"跨类别近重复簇（标签冲突）：{len(cross_clusters)} 个")

    # 每类去重后数量（簇内保留 1 张，取面积最大）
    def pick_representative(indices):
        return max(indices, key=lambda i: (fp['size'][i][0] * fp['size'][i][1], fp['sharpness'][i]))

    keep_mask = np.ones(n, dtype=bool)
    for c in clusters:
        rep = pick_representative(c)
        for i in c:
            if i != rep:
                keep_mask[i] = False
    kept_per_class = Counter(class_names[labels[i]] for i in range(n) if keep_mask[i])
    dropped_per_class = Counter(class_names[labels[i]] for i in range(n) if not keep_mask[i])
    print("\n去重后每类数量：" + ', '.join(f"{c}:{kept_per_class[c]}" for c in class_names))
    print("去重丢弃：" + ', '.join(f"{c}:{dropped_per_class[c]}" for c in class_names))

    suspicious_dups = sum((len(c) - 1) * (len({class_names[labels[i]] for i in c}) > 1)
                          for c in cross_clusters)

    # ---------- 旧划分泄漏 ----------
    print("\n" + "=" * 78)
    print("⑤ 旧 8:2 划分（hardware_images_split）泄漏检查")
    print("=" * 78)
    train_files = count_files(os.path.join(hw.SPLIT_DIR, 'train'))
    test_files = count_files(os.path.join(hw.SPLIT_DIR, 'test'))
    leakage_info = None
    if not train_files or not test_files:
        print("未找到旧划分目录，跳过（不影响后续清洗）")
    else:
        origin = {}
        for i, (p, _) in enumerate(samples):
            origin[(os.path.basename(os.path.dirname(p)), os.path.basename(p))] = i
        train_idx = {origin[(c, fn)] for c, files in train_files.items()
                     for fn in files if (c, fn) in origin}
        test_idx = {origin[(c, fn)] for c, files in test_files.items()
                    for fn in files if (c, fn) in origin}
        print(f"旧划分：训练 {len(train_idx)} 张 / 测试 {len(test_idx)} 张")

        # 同源关系 = 近重复边 + 完全相同的 MD5
        same_source = defaultdict(set)
        for i, j, _ in pairs:
            same_source[i].add(j)
            same_source[j].add(i)
        for g in exact_groups:
            for a in g:
                for b in g:
                    if a != b:
                        same_source[a].add(b)

        leaked = set()
        for t in test_idx:
            if same_source[t] & train_idx:
                leaked.add(t)
        leak_rate = len(leaked) / max(1, len(test_idx))
        print(f"测试集中与训练集同源的图片：{len(leaked)} 张 / {len(test_idx)} 张 "
              f"（{leak_rate:.1%}）→ 旧测试准确率偏乐观")
        leak_per_class = Counter(class_names[labels[i]] for i in leaked)
        if leaked:
            print("  泄漏分布：" + ', '.join(f"{c}:{leak_per_class[c]}" for c in class_names))

        leakage_info = {
            'train_count': len(train_idx),
            'test_count': len(test_idx),
            'leaked_test_images': len(leaked),
            'leak_rate': round(leak_rate, 4),
            'leaked_by_class': {c: leak_per_class[c] for c in class_names},
            'leaked_paths': [os.path.relpath(paths[i], '.').replace('\\', '/') for i in sorted(leaked)],
        }

    # ---------- 低质量图片 ----------
    sharp_vals = fp['sharpness']
    low_quality = [i for i in range(n)
                   if fp['size'][i][0] * fp['size'][i][1] < 200 * 200]
    low_sharp = [i for i in range(n) if sharp_vals[i] < 30]
    print("\n低分辨率（<200x200）图片：%d 张；极模糊（清晰度<30）图片：%d 张"
          % (len(low_quality), len(low_sharp)))

    # ---------- 保存结果 ----------
    manifest = []
    for i, (p, l) in enumerate(samples):
        manifest.append({
            'path': p.replace('\\', '/'),
            'class': class_names[l],
            'md5': fp['md5'][i],
            'dhash': ''.join('1' if b else '0' for b in fp['dhash'][i]),
            'width': int(fp['size'][i][0]),
            'height': int(fp['size'][i][1]),
            'sharpness': round(float(fp['sharpness'][i]), 2),
            'exact_dup_group': None,
        })
    for gi, g in enumerate(exact_groups):
        for i in g:
            manifest[i]['exact_dup_group'] = gi

    dup_cluster_records = []
    for cid, c in enumerate(clusters):
        dup_cluster_records.append({
            'cluster_id': cid,
            'size': len(c),
            'classes': sorted({class_names[labels[i]] for i in c}),
            'members': [{'index': int(i),
                         'path': paths[i].replace('\\', '/'),
                         'class': class_names[labels[i]]} for i in c],
            'keep_index': int(pick_representative(c)),
        })

    audit = {
        'source_dir': root,
        'total_images': n,
        'class_names': class_names,
        'thresholds': {'dhash_dist': DHASH_DIST, 'ahash_dist': AHASH_DIST,
                       'mad': MAD_THRESH, 'aspect_tol': ASPECT_TOL},
        'per_class': per_class,
        'exact_duplicate_groups': len(exact_groups),
        'exact_duplicate_redundant': exact_dups,
        'exact_cross_class_groups': [[paths[i] for i in g] for g in exact_cross],
        'near_dup_pairs': len(pairs),
        'near_dup_clusters': len(clusters),
        'cross_class_clusters': [[int(i) for i in c] for c in cross_clusters],
        'kept_after_dedupe': {c: int(kept_per_class[c]) for c in class_names},
        'dropped_after_dedupe': {c: int(dropped_per_class[c]) for c in class_names},
        'legacy_split_leakage': leakage_info,
        'low_resolution_count': len(low_quality),
        'blurry_count': len(low_sharp),
        'dup_clusters': dup_cluster_records,
        'suspicious_cross_class_redundant': int(suspicious_dups),
    }
    hw.save_json(manifest, os.path.join(hw.REPORT_DIR, 'image_manifest.json'))
    hw.save_json(audit, os.path.join(hw.REPORT_DIR, 'audit.json'))

    # ---------- 复核拼图 ----------
    sheets = []
    if cross_clusters:
        items = []
        for cid, c in enumerate(cross_clusters):
            for i in c:
                items.append((paths[i],
                              f"X{cid + 1} {class_names[labels[i]]} {os.path.basename(paths[i])}"))
        for page in range(0, len(items), 24):
            out = os.path.join(hw.REPORT_DIR, 'review_sheets', f'cross_class_{page // 24 + 1:02d}.png')
            hw.make_contact_sheet(items[page:page + 24], out, cols=6, cell=190,
                                  title=f'跨类别近重复候选（第{page // 24 + 1}页，X编号=簇号）')
            sheets.append(out)

    big_clusters = [c for c in clusters if len(c) >= 3]
    if big_clusters:
        items = []
        for cid, c in enumerate(big_clusters):
            for i in c:
                items.append((paths[i],
                              f"D{cid + 1} {class_names[labels[i]]} {os.path.basename(paths[i])}"))
        for page in range(0, len(items), 24):
            out = os.path.join(hw.REPORT_DIR, 'review_sheets', f'dup_clusters_{page // 24 + 1:02d}.png')
            hw.make_contact_sheet(items[page:page + 24], out, cols=6, cell=190,
                                  title=f'≥3 张的近重复簇（第{page // 24 + 1}页，D编号=簇号）')
            sheets.append(out)

    # 低清晰度拼图（可能是缩略图/水印图/示意图）
    if low_sharp:
        order = sorted(low_sharp, key=lambda i: sharp_vals[i])[:24]
        items = [(paths[i], f"{class_names[labels[i]]} sharp={sharp_vals[i]:.0f}") for i in order]
        out = os.path.join(hw.REPORT_DIR, 'review_sheets', 'blurry.png')
        hw.make_contact_sheet(items, out, cols=6, cell=190, title='最模糊的 24 张（清晰度最低）')
        sheets.append(out)

    # ---------- 摘要 ----------
    rows = []
    for cls in class_names:
        s = per_class[cls]
        rows.append([cls, s['count'], s['unique_md5'], kept_per_class[cls],
                     dropped_per_class[cls], s['area_median'], s['sharpness_median'],
                     s['sharpness_p10']])
    table = hw.format_table(['类别', '原图数', 'MD5唯一', '去重后', '重复丢弃',
                             '面积中位', '清晰度中位', '清晰度P10'], rows)

    summary = [
        '=' * 78,
        '数据审计摘要（hardware_images 原始数据）',
        '=' * 78,
        f'总图片数：{n}    类别：{", ".join(class_names)}',
        '',
        table,
        '',
        f'精确重复：{len(exact_groups)} 组，冗余 {exact_dups} 张；其中跨类别 {len(exact_cross)} 组',
        f'近重复：{len(pairs)} 对 -> {len(clusters)} 个簇；跨类别簇 {len(cross_clusters)} 个'
        f'（涉及冗余 {suspicious_dups} 张）',
        f'去重后总图片数：{int(keep_mask.sum())} / {n}',
        f'低分辨率(<200x200)：{len(low_quality)} 张；极模糊(清晰度<30)：{len(low_sharp)} 张',
    ]
    if leakage_info:
        summary += [
            '',
            f"旧划分泄漏：测试集 {leakage_info['leaked_test_images']}/{leakage_info['test_count']} 张"
            f"（{leakage_info['leak_rate']:.1%}）与训练集同源",
            '-> 旧报告的 63.98% 含“见过同源图”的水分，清洗后需要重新按组划分再测。',
        ]
    if cross_clusters:
        summary += ['', '跨类别冲突簇明细（需人工确认保留哪一类）：']
        for cid, c in enumerate(cross_clusters):
            summary.append(f'  X{cid + 1}: ' + ' | '.join(
                f"{class_names[labels[i]]}/{os.path.basename(paths[i])}" for i in c))
    summary += ['', '复核拼图：' + ', '.join(os.path.basename(s) for s in sheets)] if sheets else []

    text = '\n'.join(summary)
    with open(os.path.join(hw.REPORT_DIR, 'audit_summary.txt'), 'w', encoding='utf-8') as f:
        f.write(text + '\n')
    print('\n' + text)
    print(f"\n审计结果已保存：{os.path.join(hw.REPORT_DIR, 'audit.json')}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
