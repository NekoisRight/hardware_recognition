# -*- coding: utf-8 -*-
"""
⑦ ResNet18 教师模型（迁移学习）

两种模式：
    --mode oof      K 折交叉验证，为每张图生成“没见过的模型”给出的预测概率，
                    用于找出疑似错标样本（标签噪声筛查）
    --mode train    用清洗后的数据正式训练教师模型，并保存到 models/teacher_resnet18.pth

运行方式（必须在 hardware_recognition 目录下）：
    python 7.train_teacher.py --mode oof            # 约 15~20 分钟（CPU）
    python 7.train_teacher.py --mode train          # 约 20 分钟（CPU）
    python 7.train_teacher.py --mode train --epochs 40

输出：
    reports/teacher_oof.json          OOF 预测（筛查用）
    reports/teacher_screening.json    可疑样本清单 + 建议
    reports/review_sheets/suspect_*.png  可疑样本复核拼图
    reports/metrics_teacher.json      正式训练的评估指标
    reports/figures/confusion_teacher.png
    models/teacher_resnet18.pth
"""

import argparse
import copy
import os
import time
from collections import Counter, defaultdict

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

import hw_common as hw

TEACHER_PATH = './models/teacher_resnet18.pth'
TRAIN_DIR = hw.SPLIT_V2_DIR


# ---------------- 训练工具 ----------------
def make_loader(samples, transform, batch_size=32, shuffle=False):
    return DataLoader(hw.HwDataset(samples, transform), batch_size=batch_size,
                      shuffle=shuffle, num_workers=0, drop_last=False)


def mixup_batch(x, y, alpha, device):
    lam = float(np.random.beta(alpha, alpha))
    perm = torch.randperm(x.size(0), device=device)
    return lam * x + (1 - lam) * x[perm], y, y[perm], lam


def train_one_epoch(model, loader, criterion, optimizer, device, desc='Train'):
    model.train()
    total_loss = correct = total = 0
    try:
        from tqdm import tqdm
        loop = tqdm(loader, desc=desc, ncols=80, leave=False, disable=None)
    except Exception:
        loop = loader
    for images, labels in loop:
        images, labels = images.to(device), labels.to(device)
        if np.random.rand() < 0.5:            # 一半 batch 用 mixup
            images, labels_a, labels_b, lam = mixup_batch(images, labels, 0.2, device)
        else:
            labels_a, labels_b, lam = labels, labels, 1.0

        outputs = model(images)
        loss = lam * criterion(outputs, labels_a) + (1 - lam) * criterion(outputs, labels_b)
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()

        total_loss += loss.item() * images.size(0)
        correct += (outputs.argmax(1) == labels).sum().item()
        total += labels.size(0)
        if hasattr(loop, 'set_postfix'):
            loop.set_postfix(loss=f'{loss.item():.4f}', acc=f'{correct / max(1, total):.4f}')
    return total_loss / max(1, total), correct / max(1, total)


def cosine_lr(epoch, total_epochs, warmup=2):
    if epoch < warmup:
        return (epoch + 1) / max(1, warmup)
    p = (epoch - warmup) / max(1, total_epochs - warmup)
    return 0.5 * (1.0 + np.cos(np.pi * p))


def train_model(samples_train, samples_val, class_names, img_size, epochs, batch_size,
                lr, device, seed, tag='teacher', select_metric='macro_f1',
                aug_strength='strong'):
    """通用迁移学习训练：返回 (最佳模型, 历史记录, 验证集指标)"""
    hw.set_seed(seed)
    train_tf = hw.build_train_transform(img_size, aug_strength)
    eval_tf = hw.build_eval_transform(img_size)
    train_loader = make_loader(samples_train, train_tf, batch_size, shuffle=True)
    val_loader = make_loader(samples_val, eval_tf, batch_size, shuffle=False)

    model = hw.build_teacher(len(class_names), pretrained=True).to(device)
    criterion = nn.CrossEntropyLoss(label_smoothing=0.1)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    base_lrs = [g['lr'] for g in optimizer.param_groups]

    history = {'train_loss': [], 'train_acc': [], 'val_loss': [], 'val_acc': [],
               'val_macro_f1': []}
    best_score, best_state, best_metrics, best_epoch = -1.0, None, None, -1
    started = time.time()

    for epoch in range(epochs):
        lr_scale = cosine_lr(epoch, epochs, warmup=2)
        for g, base in zip(optimizer.param_groups, base_lrs):
            g['lr'] = base * lr_scale

        t0 = time.time()
        tr_loss, tr_acc = train_one_epoch(model, train_loader, criterion, optimizer,
                                          device, desc=f'Epoch {epoch + 1}')
        metrics, val_probs, val_y = hw.evaluate_model(model, val_loader, device, class_names)
        va_loss = float(-np.mean(np.log(np.clip(
            val_probs[np.arange(len(val_y)), val_y], 1e-12, 1.0))))

        history['train_loss'].append(tr_loss)
        history['train_acc'].append(tr_acc)
        history['val_loss'].append(va_loss)
        history['val_acc'].append(float(metrics['accuracy']))
        history['val_macro_f1'].append(float(metrics['macro_f1']))

        score = metrics[select_metric]
        flag = ''
        if score > best_score:
            best_score = score
            best_state = copy.deepcopy(model.state_dict())
            best_metrics = metrics
            best_epoch = epoch + 1
            flag = '  <- 最优'
        print(f"Epoch {epoch + 1:02d}/{epochs} lr={optimizer.param_groups[0]['lr']:.2e} | "
              f"train loss {tr_loss:.4f} acc {tr_acc:.4f} | "
              f"val loss {va_loss:.4f} acc {metrics['accuracy']:.4f} "
              f"f1 {metrics['macro_f1']:.4f} | {time.time() - t0:.1f}s{flag}")

    model.load_state_dict(best_state)
    print(f"[{tag}] 最佳 epoch={best_epoch}，验证集 macro_f1={best_score:.4f}，"
          f"总用时 {(time.time() - started) / 60:.1f} 分钟")
    history['best_epoch'] = best_epoch
    return model, history, best_metrics


# ---------------- 模式 1：OOF 标签筛查 ----------------
def group_folds(manifest, n_folds, seed):
    """按类别 + 重复组做 K 折，保证同一重复组只在同一折"""
    rng = np.random.RandomState(seed)
    by_class = defaultdict(list)
    for rec in manifest:
        by_class[rec['class']].append(rec['group'])
    fold_of_group = {}
    for cls, gids in by_class.items():
        uniq = sorted(set(gids))
        rng.shuffle(uniq)
        for k, g in enumerate(uniq):
            fold_of_group[g] = k % n_folds
    return [fold_of_group[rec['group']] for rec in manifest]


def run_oof(args, device):
    print('=' * 78)
    print('OOF 标签噪声筛查：K 折交叉验证（每张图只由没见过它的模型预测）')
    print('=' * 78)
    manifest = hw.load_json(os.path.join(hw.REPORT_DIR, 'clean_manifest.json'))
    if not manifest:
        print('未找到 reports/clean_manifest.json，请先运行 python 6.clean_data.py')
        return 1
    class_names = hw.CLASS_NAMES
    print(f'样本 {len(manifest)} 张，K={args.folds} 折，输入 {args.img_size}px，'
          f'每折 {args.epochs} epoch')

    folds = group_folds(manifest, args.folds, args.seed)
    samples = [(m['source'], class_names.index(m['class'])) for m in manifest]
    eval_tf = hw.build_eval_transform(args.img_size)

    oof_logits = np.zeros((len(samples), len(class_names)), dtype=np.float32)
    for k in range(args.folds):
        print(f'\n--- 第 {k + 1}/{args.folds} 折 ---')
        tr_idx = [i for i, f in enumerate(folds) if f != k]
        va_idx = [i for i, f in enumerate(folds) if f == k]
        model, _, met = train_model(
            [samples[i] for i in tr_idx], [samples[i] for i in va_idx],
            class_names, args.img_size, args.epochs, args.batch_size, args.lr,
            device, args.seed + k, tag=f'fold{k + 1}', aug_strength='medium')
        loader = make_loader([samples[i] for i in va_idx], eval_tf, args.batch_size)
        logits, _ = hw.predict_logits(model, loader, device)
        oof_logits[va_idx] = logits.numpy()
        print(f'第 {k + 1} 折验证准确率：{met["accuracy"]:.4f}（macro_f1={met["macro_f1"]:.4f}）')

    probs = torch.softmax(torch.from_numpy(oof_logits), dim=1).numpy()
    y_true = np.array([s[1] for s in samples])
    y_pred = probs.argmax(1)
    oof_acc = float((y_pred == y_true).mean())
    print(f'\nOOF 总体准确率：{oof_acc:.4f}（这是“诚实”的数据集难度参考）')

    records = []
    for i, m in enumerate(manifest):
        p_given = float(probs[i, y_true[i]])
        p_max = float(probs[i].max())
        pred = int(y_pred[i])
        records.append({
            'path': m['source'],
            'class': m['class'],
            'split': m.get('split', ''),
            'group': m.get('group', -1),
            'pred_class': class_names[pred],
            'probs': [round(float(p), 4) for p in probs[i]],
            'p_given': round(p_given, 4),
            'p_max': round(p_max, 4),
            'margin': round(p_max - p_given, 4),
        })

    # 可疑判定：预测不是原标签且置信度高，或原标签概率极低
    for r in records:
        r['suspect'] = bool((r['pred_class'] != r['class'] and r['margin'] >= 0.5)
                            or r['p_given'] <= 0.10)
    suspects = [r for r in records if r['suspect']]
    suspects.sort(key=lambda r: (r['p_given'], -r['margin']))

    print(f'可疑样本：{len(suspects)} 张（{len(suspects) / len(records):.1%}）')
    per_class = Counter(r['class'] for r in suspects)
    print('  分布：' + ', '.join(f'{c}:{per_class[c]}' for c in class_names))
    conf_pairs = Counter((r['class'], r['pred_class']) for r in suspects)
    print('  主要错法（原标签->预测）：' +
          ', '.join(f'{a}->{b}:{n}' for (a, b), n in conf_pairs.most_common(10)))

    hw.save_json({
        'n_folds': args.folds,
        'img_size': args.img_size,
        'oof_accuracy': round(oof_acc, 4),
        'records': records,
    }, os.path.join(hw.REPORT_DIR, 'teacher_oof.json'))

    hw.save_json({
        'oof_accuracy': round(oof_acc, 4),
        'suspect_count': len(suspects),
        'suspect_ratio': round(len(suspects) / len(records), 4),
        'per_class': {c: per_class[c] for c in class_names},
        'top_confusions': [{'from': a, 'to': b, 'count': n}
                           for (a, b), n in conf_pairs.most_common(20)],
        'suspects': suspects,
    }, os.path.join(hw.REPORT_DIR, 'teacher_screening.json'))

    # 复核拼图
    sheet_dir = os.path.join(hw.REPORT_DIR, 'review_sheets')
    hw.ensure_dir(sheet_dir)
    top = suspects[:args.sheets_max]
    cells = [(r['path'], f"{os.path.basename(r['path'])} 真:{r['class']} "
                          f"预:{r['pred_class']} p={r['p_given']:.2f}")
             for r in top]
    for page in range(0, len(cells), 24):
        out = os.path.join(sheet_dir, f"suspect_{page // 24 + 1:02d}.png")
        hw.make_contact_sheet(cells[page:page + 24], out, cols=6, cell=200,
                              title=f'可疑样本 第{page // 24 + 1}页 '
                                    f'（真=原标签，预=OOF预测，p=原标签概率）')
        print(f'  复核拼图：{out}')

    txt = [f'OOF 准确率：{oof_acc:.4f}', f'可疑样本：{len(suspects)} 张',
           '原标签 -> 预测  计数：']
    txt += [f'  {a} -> {b}: {n}' for (a, b), n in conf_pairs.most_common(20)]
    txt += ['', '前 60 个可疑样本：']
    for r in suspects[:60]:
        txt.append(f"  {r['path']}  真:{r['class']} 预:{r['pred_class']} "
                   f"p_given={r['p_given']:.3f}")
    with open(os.path.join(hw.REPORT_DIR, 'teacher_screening.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(txt) + '\n')
    return 0


# ---------------- 模式 2：正式训练 ----------------
def run_train(args, device):
    print('=' * 78)
    print('正式训练教师模型（ResNet18 迁移学习）')
    print('=' * 78)
    train_root = os.path.join(TRAIN_DIR, 'train')
    val_root = os.path.join(TRAIN_DIR, 'val')
    test_root = os.path.join(TRAIN_DIR, 'test')
    for d in (train_root, val_root, test_root):
        if not os.path.isdir(d):
            print(f'缺少目录：{d}，请先运行 python 6.clean_data.py')
            return 1

    train_samples, class_names = hw.collect_samples(train_root, verbose=False)
    val_samples, _ = hw.collect_samples(val_root, verbose=False)
    test_samples, _ = hw.collect_samples(test_root, verbose=False)
    print(f'train {len(train_samples)} / val {len(val_samples)} / test {len(test_samples)}，'
          f'类别 {class_names}')

    model, history, val_metrics = train_model(
        train_samples, val_samples, class_names, args.img_size, args.epochs,
        args.batch_size, args.lr, device, args.seed, tag='teacher')

    test_loader = make_loader(test_samples, hw.build_eval_transform(args.img_size),
                              args.batch_size)
    test_metrics, probs, y_true = hw.evaluate_model(model, test_loader, device, class_names)
    print(f"\n测试集：accuracy={test_metrics['accuracy']:.4f} "
          f"macro_f1={test_metrics['macro_f1']:.4f} ece={test_metrics['ece']:.4f}")
    for p in test_metrics['per_class']:
        print(f"  {p['class']:6s} P={p['precision']:.3f} R={p['recall']:.3f} "
              f"F1={p['f1']:.3f} n={p['support']}")

    hw.plot_history(history, os.path.join(hw.REPORT_DIR, 'figures', 'history_teacher.png'),
                    title='ResNet18 教师模型')
    hw.plot_confusion_matrix(np.array(test_metrics['confusion_matrix']), class_names,
                             os.path.join(hw.REPORT_DIR, 'figures', 'confusion_teacher.png'),
                             title=f"教师模型混淆矩阵（测试集 acc={test_metrics['accuracy']:.2%}）")

    extra = {
        'arch': 'resnet18',
        'stage': 'teacher',
        'test_metrics': test_metrics,
        'val_metrics': val_metrics,
        'history': history,
        'epochs': args.epochs,
        'train_size': len(train_samples),
        'val_size': len(val_samples),
        'test_size': len(test_samples),
    }
    hw.save_checkpoint(TEACHER_PATH, model, class_names, args.img_size,
                       {'img_size': args.img_size, 'mode': 'center_crop', 'crop_pct': 0.875},
                       test_metrics, extra=extra)
    hw.save_json({'teacher': test_metrics, 'history': history, 'val': val_metrics},
                 os.path.join(hw.REPORT_DIR, 'metrics_teacher.json'))
    print(f'\n教师模型已保存：{os.path.abspath(TEACHER_PATH)}')
    print(f"最佳验证 epoch：{history['best_epoch']}")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['oof', 'train'], default='train')
    parser.add_argument('--epochs', type=int, default=30)
    parser.add_argument('--img-size', type=int, default=224)
    parser.add_argument('--batch-size', type=int, default=32)
    parser.add_argument('--lr', type=float, default=3e-4)
    parser.add_argument('--folds', type=int, default=5)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--sheets-max', type=int, default=120)
    args = parser.parse_args()

    if args.mode == 'oof':
        args.epochs = args.epochs if args.epochs != 30 else 9
        args.img_size = args.img_size if args.img_size != 224 else 160
        args.lr = args.lr if args.lr != 3e-4 else 5e-4

    device = hw.get_device()
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    print(f'计算设备：{device} | 线程：{torch.get_num_threads()}')
    hw.ensure_dir(hw.REPORT_DIR)
    hw.ensure_dir(hw.FIGURE_DIR)
    hw.ensure_dir(hw.MODEL_DIR)

    return run_oof(args, device) if args.mode == 'oof' else run_train(args, device)


if __name__ == '__main__':
    raise SystemExit(main())
