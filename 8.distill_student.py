# -*- coding: utf-8 -*-
"""
⑧ 知识蒸馏：ResNet18 教师 -> HardwareCNN 学生

原理：
    学生不仅学习真实标签（硬标签 CE），还学习教师在每张图上的“软标签”分布：
        L = (1 - alpha) * CE(student, y) + alpha * T^2 * KL(softmax(student/T) || softmax(teacher/T))
    温度 T 把教师的知识（类间相似度，如 GPU 与水冷显卡的相似性）放大，
    T^2 用于让梯度量级不随 T 变化。软标签比 one-hot 携带更多信息，
    在小数据集上能显著提升小模型精度。

两种模式（对照实验必需）：
    --mode ce   只用硬标签训练（对照组，衡量“蒸馏本身”带来多少提升）
    --mode kd   知识蒸馏（实验组）

教师输入用 224（其训练尺寸），学生输入由 --img-size 决定；
KD 时把学生那一批增广图直接上采样给教师，保证师生看到完全相同的内容。

运行方式（必须在 hardware_recognition 目录下）：
    python 8.distill_student.py --mode ce  --img-size 128 --tag ce128
    python 8.distill_student.py --mode kd  --img-size 128 --tag kd128
    python 8.distill_student.py --mode kd  --img-size 192 --tag kd192 --deploy

输出：
    models/student_<tag>.pth
    reports/metrics_student_<tag>.json
    reports/figures/history_student_<tag>.png
    reports/figures/confusion_student_<tag>.png
    --deploy 时额外写 models/hardware_classification_model.pth（界面直接可用）
"""

import argparse
import copy
import os
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader

import hw_common as hw

TEACHER_PATH = './models/teacher_resnet18.pth'
DEPLOY_PATH = './models/hardware_classification_model.pth'
TRAIN_DIR = hw.SPLIT_V2_DIR


def make_loader(samples, transform, batch_size=32, shuffle=False):
    return DataLoader(hw.HwDataset(samples, transform), batch_size=batch_size,
                      shuffle=shuffle, num_workers=0)


def load_teacher(path, device, num_classes):
    if not os.path.exists(path):
        raise FileNotFoundError(f'未找到教师模型 {path}，请先运行 python 7.train_teacher.py --mode train')
    ckpt = hw.load_checkpoint(path, device)
    teacher = hw.build_teacher(len(ckpt['class_names']), pretrained=False)
    teacher.load_state_dict(ckpt['model_state_dict'])
    teacher.to(device).eval()
    for p in teacher.parameters():
        p.requires_grad_(False)
    print(f"教师模型已加载：{path}（类别 {ckpt['class_names']}，"
          f"测试准确率 {ckpt.get('metrics', {}).get('accuracy', '?')}）")
    return teacher, ckpt['class_names'], int(ckpt.get('img_size', 224))


def cosine_lr(epoch, total_epochs, warmup=2):
    if epoch < warmup:
        return (epoch + 1) / max(1, warmup)
    p = (epoch - warmup) / max(1, total_epochs - warmup)
    return 0.5 * (1.0 + np.cos(np.pi * p))


def train_one_epoch(student, teacher, loader, ce_criterion, optimizer, device,
                    img_size, teacher_size, alpha, temperature, use_kd):
    student.train()
    total_loss = correct = total = ce_sum = kd_sum = 0
    try:
        from tqdm import tqdm
        loop = tqdm(loader, desc='KD Train' if use_kd else 'CE Train',
                    ncols=80, leave=False, disable=None)
    except Exception:
        loop = loader

    for images, labels in loop:
        images, labels = images.to(device), labels.to(device)
        logits = student(images)
        ce = ce_criterion(logits, labels)

        if use_kd:
            t_input = images if img_size == teacher_size else F.interpolate(
                images, size=(teacher_size, teacher_size), mode='bilinear', antialias=True)
            with torch.inference_mode():
                t_logits = teacher(t_input)
            kd = F.kl_div(F.log_softmax(logits / temperature, dim=1),
                          F.softmax(t_logits / temperature, dim=1),
                          reduction='batchmean') * (temperature ** 2)
            loss = (1.0 - alpha) * ce + alpha * kd
            kd_sum += kd.item() * images.size(0)
        else:
            loss = ce

        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()

        total_loss += loss.item() * images.size(0)
        ce_sum += ce.item() * images.size(0)
        correct += (logits.argmax(1) == labels).sum().item()
        total += labels.size(0)
        if hasattr(loop, 'set_postfix'):
            loop.set_postfix(loss=f'{loss.item():.4f}', acc=f'{correct / max(1, total):.4f}')

    n = max(1, total)
    return {'loss': total_loss / n, 'ce': ce_sum / n, 'kd': kd_sum / n,
            'acc': correct / n}


def benchmark_latency(model, device, img_size, iters=15):
    """单张图片推理延迟（CPU，含预处理外的时间）"""
    model.eval()
    x = torch.randn(1, 3, img_size, img_size, device=device)
    with torch.inference_mode():
        for _ in range(3):
            model(x)
        t = time.time()
        for _ in range(iters):
            model(x)
    return round((time.time() - t) / iters * 1000, 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['ce', 'kd'], default='kd')
    parser.add_argument('--arch', choices=list(hw.STUDENT_ARCHS.keys()),
                        default='mobilenet_v3_small',
                        help='学生架构：hardware_cnn=原项目轻量 CNN；mobilenet_v3_small=预训练小模型')
    parser.add_argument('--img-size', type=int, default=224)
    parser.add_argument('--epochs', type=int, default=30)
    parser.add_argument('--batch-size', type=int, default=32)
    parser.add_argument('--lr', type=float, default=3e-4)
    parser.add_argument('--alpha', type=float, default=0.6, help='软标签损失权重')
    parser.add_argument('--temperature', type=float, default=4.0)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--tag', default='')
    parser.add_argument('--deploy', action='store_true', help='同时写界面使用的模型文件')
    parser.add_argument('--teacher', default=TEACHER_PATH)
    args = parser.parse_args()

    tag = args.tag or f"{args.arch}_{args.mode}{args.img_size}"
    device = hw.get_device()
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    hw.set_seed(args.seed)
    hw.ensure_dir(hw.REPORT_DIR)
    hw.ensure_dir(hw.FIGURE_DIR)
    hw.ensure_dir(hw.MODEL_DIR)

    print('=' * 78)
    print(f"知识蒸馏：mode={args.mode} 学生={args.arch} 输入={args.img_size}px "
          f"epochs={args.epochs} alpha={args.alpha} T={args.temperature}")
    print('=' * 78)

    train_root, val_root = os.path.join(TRAIN_DIR, 'train'), os.path.join(TRAIN_DIR, 'val')
    test_root = os.path.join(TRAIN_DIR, 'test')
    for d in (train_root, val_root, test_root):
        if not os.path.isdir(d):
            print(f'缺少目录：{d}，请先运行 python 6.clean_data.py')
            return 1

    train_samples, class_names = hw.collect_samples(train_root, verbose=False)
    val_samples, _ = hw.collect_samples(val_root, verbose=False)
    test_samples, _ = hw.collect_samples(test_root, verbose=False)
    print(f'数据：train {len(train_samples)} / val {len(val_samples)} / '
          f'test {len(test_samples)}，类别 {class_names}')

    use_kd = args.mode == 'kd'
    teacher, teacher_size = None, 224
    if use_kd:
        teacher, t_classes, teacher_size = load_teacher(args.teacher, device, len(class_names))
        if t_classes != class_names:
            print(f'教师类别顺序不一致：{t_classes} vs {class_names}')
            return 1
        print(f'教师输入尺寸 {teacher_size}px，学生输入 {args.img_size}px（KD 时上采样对齐）')

    train_loader = make_loader(train_samples,
                               hw.build_train_transform(args.img_size, 'strong'),
                               args.batch_size, shuffle=True)
    val_loader = make_loader(val_samples, hw.build_eval_transform(args.img_size),
                             args.batch_size)
    test_loader = make_loader(test_samples, hw.build_eval_transform(args.img_size),
                              args.batch_size)

    student = hw.build_student_by_arch(args.arch, len(class_names), args.img_size,
                                       pretrained=True).to(device)
    n_params = sum(p.numel() for p in student.parameters())
    print(f'学生模型：{hw.STUDENT_ARCHS[args.arch]}，参数量 {n_params / 1e6:.2f}M，'
          f'输入 {args.img_size}px')

    ce_criterion = nn.CrossEntropyLoss(label_smoothing=0.1)
    optimizer = torch.optim.AdamW(student.parameters(), lr=args.lr, weight_decay=1e-4)
    base_lr = args.lr

    history = {'train_loss': [], 'train_acc': [], 'val_loss': [], 'val_acc': [],
               'val_macro_f1': [], 'kd_loss': []}
    best_score, best_state, best_epoch = -1.0, copy.deepcopy(student.state_dict()), -1
    started = time.time()

    for epoch in range(args.epochs):
        for g in optimizer.param_groups:
            g['lr'] = base_lr * cosine_lr(epoch, args.epochs, warmup=2)
        t0 = time.time()
        tr = train_one_epoch(student, teacher, train_loader, ce_criterion, optimizer, device,
                             args.img_size, teacher_size, args.alpha, args.temperature, use_kd)
        val_metrics, val_probs, val_y = hw.evaluate_model(student, val_loader, device, class_names)
        val_loss = float(-np.mean(np.log(np.clip(
            val_probs[np.arange(len(val_y)), val_y], 1e-12, 1.0))))

        history['train_loss'].append(tr['loss'])
        history['train_acc'].append(tr['acc'])
        history['val_loss'].append(val_loss)
        history['val_acc'].append(float(val_metrics['accuracy']))
        history['val_macro_f1'].append(float(val_metrics['macro_f1']))
        history['kd_loss'].append(tr['kd'])

        score = val_metrics['macro_f1']
        flag = ''
        if score > best_score:
            best_score, best_epoch = score, epoch + 1
            best_state = copy.deepcopy(student.state_dict())
            flag = '  <- 最优'
        kd_msg = f" kd {tr['kd']:.3f}" if use_kd else ''
        print(f"Epoch {epoch + 1:02d}/{args.epochs} lr={optimizer.param_groups[0]['lr']:.2e} | "
              f"train loss {tr['loss']:.4f} ce {tr['ce']:.4f}{kd_msg} acc {tr['acc']:.4f} | "
              f"val loss {val_loss:.4f} acc {val_metrics['accuracy']:.4f} "
              f"f1 {val_metrics['macro_f1']:.4f} | {time.time() - t0:.1f}s{flag}")

    student.load_state_dict(best_state)
    student.eval()

    test_metrics, probs, y_true = hw.evaluate_model(student, test_loader, device, class_names)
    print(f"\n最佳 epoch={best_epoch}  验证 macro_f1={best_score:.4f}")
    print(f"测试集：accuracy={test_metrics['accuracy']:.4f} "
          f"macro_f1={test_metrics['macro_f1']:.4f} ece={test_metrics['ece']:.4f}")
    for p in test_metrics['per_class']:
        print(f"  {p['class']:6s} P={p['precision']:.3f} R={p['recall']:.3f} "
              f"F1={p['f1']:.3f} n={p['support']}")

    latency = benchmark_latency(student, device, args.img_size)
    print(f'单张推理延迟（CPU）：{latency:.2f} ms/张')
    if use_kd:
        t_latency = benchmark_latency(teacher, device, teacher_size)
        print(f'教师单张推理延迟（CPU）：{t_latency:.2f} ms/张（学生是它的 '
              f'{t_latency / max(latency, 1e-6):.1f} 倍速）')
    else:
        t_latency = None

    hw.plot_history(history, os.path.join(hw.FIGURE_DIR, f'history_student_{tag}.png'),
                    title=f'学生模型（{tag}）')
    hw.plot_confusion_matrix(np.array(test_metrics['confusion_matrix']), class_names,
                             os.path.join(hw.FIGURE_DIR, f'confusion_student_{tag}.png'),
                             title=f"学生模型 {tag} 混淆矩阵（acc={test_metrics['accuracy']:.2%}）")

    preprocess = {'img_size': args.img_size, 'mode': 'center_crop', 'crop_pct': 0.875}
    extra = {
        'arch': 'mobilenet_v3_small' if args.arch == 'mobilenet_v3_small' else 'HardwareCNN',
        'student_arch': args.arch,
        'stage': f'student_{args.mode}',
        'mode': args.mode,
        'alpha': args.alpha if use_kd else 0.0,
        'temperature': args.temperature if use_kd else None,
        'teacher_path': args.teacher if use_kd else None,
        'n_params': int(n_params),
        'latency_ms': latency,
        'teacher_latency_ms': t_latency,
        'test_metrics': test_metrics,
        'history': history,
        'best_epoch': best_epoch,
        'train_size': len(train_samples),
        'test_size': len(test_samples),
        'epochs': args.epochs,
    }
    out_path = os.path.join(hw.MODEL_DIR, f'student_{tag}.pth')
    hw.save_checkpoint(out_path, student, class_names, args.img_size, preprocess,
                       test_metrics, extra=extra)
    print(f'学生模型已保存：{os.path.abspath(out_path)}')

    if args.deploy:
        hw.save_checkpoint(DEPLOY_PATH, student, class_names, args.img_size, preprocess,
                           test_metrics, extra=extra)
        print(f'已部署为界面模型：{os.path.abspath(DEPLOY_PATH)}')

    hw.save_json({args.mode: test_metrics, 'history': history, 'extra': {
        k: v for k, v in extra.items() if k not in ('test_metrics', 'history')}},
        os.path.join(hw.REPORT_DIR, f'metrics_student_{tag}.json'))
    print(f'总用时 {(time.time() - started) / 60:.1f} 分钟')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
