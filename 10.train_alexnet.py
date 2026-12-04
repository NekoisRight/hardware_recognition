# -*- coding: utf-8 -*-
"""
⑩ AlexNet 硬件图像分类实验（参考《基于AlexNet的cifar100图片分类实验》）

本脚本把实验指导书中的 AlexNet 实验流程（模型构建 -> 模型训练 -> 图片识别）
迁移到本项目的「自爬取硬件数据集」上：

    数据集：hardware_images/（1.download_data.py 爬取的 5 类硬件图片）
            清洗后的无泄漏划分 hardware_images_split_v2/
            （train 516 / val 70 / test 144）
    模型：  AlexNet —— 5 个卷积层 + 3 个全连接层，深度 8 层：
            Conv1 96@11x11/s4 + ReLU + BN + MaxPool(3x3/s2)
            Conv2 256@5x5/s1  + ReLU + BN + MaxPool(3x3/s2)
            Conv3 384@3x3/s1  + ReLU
            Conv4 384@3x3/s1  + ReLU
            Conv5 256@3x3/s1  + ReLU + MaxPool(3x3/s2)
            Fc6 4096 + Dropout -> Fc7 4096 + Dropout -> Fc8 classes
    训练：  数据增强（随机裁剪/翻转/颜色抖动/随机擦除）、标签平滑交叉熵、
            SGD + Nesterov 动量、余弦学习率、按验证集 Macro-F1 保存最优模型；
            TensorBoard 日志写入 logs/（未安装 tensorboard 时自动跳过）。
    识别：  --predict 图片路径 输出概率最大的 5 个结果（对应指导书步骤 3）。

运行方式（必须在 hardware_recognition 目录下）：
    python 10.train_alexnet.py --epochs 40
    python 10.train_alexnet.py --predict test/example.jpg

输出：
    models/alexnet_hardware.pth
    reports/metrics_alexnet_hardware.json
    reports/figures/history_alexnet_hardware.png
    reports/figures/confusion_alexnet_hardware.png
    logs/alexnet/（TensorBoard，可选）
"""

import argparse
import copy
import json
import os
import time

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

import hw_common as hw

DEFAULT_TAG = 'alexnet_hardware'


def make_loader(samples, transform, batch_size, shuffle=False):
    return DataLoader(hw.HwDataset(samples, transform), batch_size=batch_size,
                      shuffle=shuffle, num_workers=0)


def cosine_lr(epoch, total_epochs, warmup=2):
    if epoch < warmup:
        return (epoch + 1) / max(1, warmup)
    p = (epoch - warmup) / max(1, total_epochs - warmup)
    return 0.5 * (1.0 + np.cos(np.pi * p))


def train_one_epoch(model, loader, criterion, optimizer, device):
    model.train()
    total_loss = correct = total = 0
    try:
        from tqdm import tqdm
        loop = tqdm(loader, desc='AlexNet Train', ncols=80, leave=False, disable=None)
    except Exception:
        loop = loader

    for images, labels in loop:
        images, labels = images.to(device), labels.to(device)
        logits = model(images)
        loss = criterion(logits, labels)
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()

        total_loss += loss.item() * images.size(0)
        correct += (logits.argmax(1) == labels).sum().item()
        total += labels.size(0)
        if hasattr(loop, 'set_postfix'):
            loop.set_postfix(loss=f'{loss.item():.4f}',
                             acc=f'{correct / max(1, total):.4f}')
    n = max(1, total)
    return total_loss / n, correct / n


def benchmark_latency(model, device, img_size, iters=15):
    """CPU 单张推理延迟（不含图片解码与预处理）"""
    model.eval()
    x = torch.randn(1, 3, img_size, img_size, device=device)
    with torch.inference_mode():
        for _ in range(3):
            model(x)
        started = time.time()
        for _ in range(iters):
            model(x)
    return round((time.time() - started) / iters * 1000, 2)


def load_for_predict(path, device):
    ckpt = hw.load_checkpoint(path, device)
    classes = ckpt.get('class_names') or hw.CLASS_NAMES
    model = hw.build_alexnet(len(classes)).to(device)
    model.load_state_dict(ckpt['model_state_dict'])
    model.eval()
    pre = hw.Preprocess.from_checkpoint(ckpt)
    return model, classes, pre, ckpt


def predict_image(image_path, model_path, device, topk=5):
    """对应实验指导书步骤 3：对一张图片做识别，输出概率最大的 5 个结果。"""
    if not os.path.exists(model_path):
        raise FileNotFoundError(f'未找到模型：{model_path}，请先训练')
    if not os.path.exists(image_path):
        raise FileNotFoundError(f'未找到待识别图片：{image_path}')

    model, class_names, pre, ckpt = load_for_predict(model_path, device)
    image = hw.load_image(image_path, rgb=True)
    tensor = pre.transform(image).unsqueeze(0).to(device)
    with torch.inference_mode():
        probs = torch.softmax(model(tensor), dim=1)[0].cpu().numpy()

    order = np.argsort(probs)[::-1][:topk]
    rows = [{'rank': i + 1, 'class': class_names[idx],
             'probability': round(float(probs[idx]), 6),
             'percent': f'{probs[idx] * 100:.2f}%'}
            for i, idx in enumerate(order)]
    result = {
        'image': os.path.abspath(image_path),
        'model': os.path.abspath(model_path),
        'model_arch': ckpt.get('arch', 'alexnet'),
        'img_size': pre.img_size,
        'top1': rows[0] if rows else None,
        'top5': rows,
    }

    print(f'\n图片：{result["image"]}')
    print(f'模型：{result["model"]}（输入 {pre.img_size}px）')
    print(f'{"排名":<6}{"类别":<10}{"概率":>10}')
    print('-' * 30)
    for row in rows:
        print(f'{row["rank"]:<8}{row["class"]:<12}{row["percent"]:>10}')
    print(f'\n识别结果：{rows[0]["class"]}（{rows[0]["percent"]}）')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description='AlexNet 硬件图像分类实验')
    parser.add_argument('--data-root', default=hw.SPLIT_V2_DIR,
                        help='数据根目录（需包含 train/val/test 子目录）')
    parser.add_argument('--epochs', type=int, default=40)
    parser.add_argument('--batch-size', type=int, default=32)
    parser.add_argument('--img-size', type=int, default=224,
                        help='输入尺寸（指导书为 227；本项目沿用 224 中心裁剪）')
    parser.add_argument('--lr', type=float, default=0.01)
    parser.add_argument('--weight-decay', type=float, default=5e-4)
    parser.add_argument('--dropout', type=float, default=0.5)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--tag', default=DEFAULT_TAG)
    parser.add_argument('--predict', default='', help='训练完成后对指定图片做识别（Top-5）')
    parser.add_argument('--predict-only', default='',
                        help='跳过训练，直接用已有模型对指定图片做识别（Top-5）')
    parser.add_argument('--no-tensorboard', action='store_true')
    args = parser.parse_args()

    device = hw.get_device()
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    hw.set_seed(args.seed)
    hw.ensure_dir(hw.MODEL_DIR)
    hw.ensure_dir(hw.REPORT_DIR)
    hw.ensure_dir(hw.FIGURE_DIR)

    model_path = os.path.join(hw.MODEL_DIR, f'{args.tag}.pth')

    if args.predict_only:
        predict_image(args.predict_only, model_path, device)
        return 0

    print('=' * 78)
    print(f'AlexNet 实验：数据={args.data_root} 输入={args.img_size}px '
          f'epochs={args.epochs} batch={args.batch_size} lr={args.lr} '
          f'device={device}')
    print('=' * 78)
    print('网络结构：Conv1(96@11x11/s4+ReLU+BN+Pool) -> Conv2(256@5x5+ReLU+BN+Pool)'
          ' -> Conv3(384@3x3+ReLU) -> Conv4(384@3x3+ReLU)'
          ' -> Conv5(256@3x3+ReLU+Pool) -> FC6(4096)+Dropout'
          ' -> FC7(4096)+Dropout -> FC8(classes)')

    train_root = os.path.join(args.data_root, 'train')
    val_root = os.path.join(args.data_root, 'val')
    test_root = os.path.join(args.data_root, 'test')
    for folder in (train_root, val_root, test_root):
        if not os.path.isdir(folder):
            print(f'缺少目录：{folder}，请先运行 python 6.clean_data.py')
            return 1

    train_samples, class_names = hw.collect_samples(train_root, verbose=False)
    val_samples, _ = hw.collect_samples(val_root, verbose=False)
    test_samples, _ = hw.collect_samples(test_root, verbose=False)
    print(f'数据：train {len(train_samples)} / val {len(val_samples)} / '
          f'test {len(test_samples)}，类别 {class_names}')
    if not train_samples or not test_samples:
        print('数据集为空，请检查数据目录')
        return 1

    train_loader = make_loader(train_samples,
                               hw.build_train_transform(args.img_size, 'strong'),
                               args.batch_size, shuffle=True)
    val_loader = make_loader(val_samples,
                             hw.build_eval_transform(args.img_size),
                             args.batch_size)
    test_loader = make_loader(test_samples,
                              hw.build_eval_transform(args.img_size),
                              args.batch_size)

    model = hw.build_alexnet(len(class_names), dropout=args.dropout).to(device)
    n_params = sum(p.numel() for p in model.parameters())
    print(f'AlexNet 参数量：{n_params / 1e6:.2f}M')

    criterion = nn.CrossEntropyLoss(label_smoothing=0.1)
    optimizer = torch.optim.SGD(model.parameters(), lr=args.lr, momentum=0.9,
                                weight_decay=args.weight_decay, nesterov=True)
    base_lr = args.lr

    writer = None
    if not args.no_tensorboard:
        try:
            from torch.utils.tensorboard import SummaryWriter
            log_dir = hw.ensure_dir(os.path.join('logs', args.tag))
            writer = SummaryWriter(log_dir=log_dir)
            print(f'TensorBoard 日志：{os.path.abspath(log_dir)}（tensorboard --logdir=logs）')
        except Exception:
            print('未安装 tensorboard，跳过日志写入（pip install tensorboard 可启用）')

    history = {'train_loss': [], 'train_acc': [], 'val_loss': [], 'val_acc': [],
               'val_macro_f1': [], 'lr': []}
    best_score, best_state, best_epoch = -1.0, copy.deepcopy(model.state_dict()), -1
    started = time.time()

    for epoch in range(args.epochs):
        lr = base_lr * cosine_lr(epoch, args.epochs, warmup=2)
        for group in optimizer.param_groups:
            group['lr'] = lr
        t0 = time.time()
        train_loss, train_acc = train_one_epoch(model, train_loader, criterion,
                                                optimizer, device)
        val_metrics, val_probs, val_y = hw.evaluate_model(model, val_loader, device,
                                                          class_names)
        val_loss = float(-np.mean(np.log(np.clip(
            val_probs[np.arange(len(val_y)), val_y], 1e-12, 1.0))))

        history['train_loss'].append(train_loss)
        history['train_acc'].append(train_acc)
        history['val_loss'].append(val_loss)
        history['val_acc'].append(float(val_metrics['accuracy']))
        history['val_macro_f1'].append(float(val_metrics['macro_f1']))
        history['lr'].append(lr)

        flag = ''
        if val_metrics['macro_f1'] > best_score:
            best_score = val_metrics['macro_f1']
            best_epoch = epoch + 1
            best_state = copy.deepcopy(model.state_dict())
            flag = '  <- 最优'
        print(f"Epoch {epoch + 1:02d}/{args.epochs} lr={lr:.2e} | "
              f"train loss {train_loss:.4f} acc {train_acc:.4f} | "
              f"val loss {val_loss:.4f} acc {val_metrics['accuracy']:.4f} "
              f"f1 {val_metrics['macro_f1']:.4f} | {time.time() - t0:.1f}s{flag}")

        if writer is not None:
            writer.add_scalar('loss/train', train_loss, epoch + 1)
            writer.add_scalar('loss/val', val_loss, epoch + 1)
            writer.add_scalar('acc/train', train_acc, epoch + 1)
            writer.add_scalar('acc/val', val_metrics['accuracy'], epoch + 1)
            writer.add_scalar('macro_f1/val', val_metrics['macro_f1'], epoch + 1)
            writer.add_scalar('lr', lr, epoch + 1)

    model.load_state_dict(best_state)
    model.eval()
    if writer is not None:
        writer.close()

    test_metrics, _, _ = hw.evaluate_model(model, test_loader, device, class_names)
    latency = benchmark_latency(model, device, args.img_size)
    print(f'\n最佳 epoch={best_epoch} 验证 macro_f1={best_score:.4f}')
    print(f"测试集：accuracy={test_metrics['accuracy']:.4f} "
          f"macro_f1={test_metrics['macro_f1']:.4f} ece={test_metrics['ece']:.4f}")
    for row in test_metrics['per_class']:
        print(f"  {row['class']:6s} P={row['precision']:.3f} R={row['recall']:.3f} "
              f"F1={row['f1']:.3f} n={row['support']}")
    print(f'CPU 单张推理延迟：{latency:.2f} ms')

    hw.plot_history(history, os.path.join(hw.FIGURE_DIR, f'history_{args.tag}.png'),
                    title=f'AlexNet（{args.tag}）')
    hw.plot_confusion_matrix(np.array(test_metrics['confusion_matrix']), class_names,
                             os.path.join(hw.FIGURE_DIR, f'confusion_{args.tag}.png'),
                             title=f"AlexNet 混淆矩阵（acc={test_metrics['accuracy']:.2%}）")

    preprocess = {'img_size': args.img_size, 'mode': 'center_crop', 'crop_pct': 0.875}
    extra = {
        'arch': 'alexnet',
        'family': 'alexnet',
        'stage': 'alexnet',
        'dropout': args.dropout,
        'n_params': int(n_params),
        'latency_ms': latency,
        'test_metrics': test_metrics,
        'history': history,
        'best_epoch': best_epoch,
        'train_size': len(train_samples),
        'val_size': len(val_samples),
        'test_size': len(test_samples),
        'epochs': args.epochs,
        'dataset': args.data_root,
        'doc_reference': '基于AlexNet的cifar100图片分类实验（迁移到自爬取硬件数据集）',
    }
    hw.save_checkpoint(model_path, model, class_names, args.img_size, preprocess,
                       test_metrics, extra=extra)
    print(f'模型已保存：{os.path.abspath(model_path)}')

    hw.save_json({'alexnet': test_metrics, 'history': history,
                  'extra': {k: v for k, v in extra.items()
                            if k not in ('test_metrics', 'history')}},
                 os.path.join(hw.REPORT_DIR, f'metrics_{args.tag}.json'))
    print(f'总用时 {(time.time() - started) / 60:.1f} 分钟')

    if args.predict:
        predict_image(args.predict, model_path, device)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())