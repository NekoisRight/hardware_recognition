# -*- coding: utf-8 -*-
"""
⑪ 三模型统一评估（新增模型专用，不改动原 9.evaluate.py 的口径）

把新增的三个模型放到同一套「清洗后无泄漏测试集」上评估，输出结构化指标，
供 Web 端「模型管理」与「模型对比」读取：

    基础卷积神经网络  models/student_basic_cnn.pth       （HardwareCNN · 128px）
    蒸馏模型          models/student_distill_mnv3.pth     （KD MobileNetV3 · 224px）
    AlexNet           models/alexnet_hardware.pth         （AlexNet · 224px）

运行方式（必须在 hardware_recognition 目录下）：
    python 11.evaluate_three_models.py

输出：
    reports/metrics_three_models.json
    reports/comparison_three_models.md
    reports/model_comparison_three.png
    reports/figures/confusion_{key}.png
"""

import argparse
import os
import time

import numpy as np
import torch
from torch.utils.data import DataLoader

import hw_common as hw

MODELS = [
    ('基础卷积神经网络（HardwareCNN·128px）', './models/student_basic_cnn.pth'),
    ('蒸馏模型（KD·MobileNetV3·224px）', './models/student_distill_mnv3.pth'),
    ('AlexNet（自爬取数据集·224px）', './models/alexnet_hardware.pth'),
]

OUT_PATH = os.path.join(hw.REPORT_DIR, 'metrics_three_models.json')


def load_any_model(path, device):
    ckpt = hw.load_checkpoint(path, device)
    classes = ckpt['class_names']
    arch = ckpt.get('arch', 'HardwareCNN')
    if arch == 'resnet18':
        model = hw.build_teacher(len(classes), pretrained=False)
    else:
        model = hw.build_student_by_arch(arch, len(classes),
                                         ckpt.get('img_size', 128), pretrained=False)
    model.load_state_dict(ckpt['model_state_dict'])
    model.to(device).eval()
    pre = hw.Preprocess.from_checkpoint(ckpt)
    n_params = sum(p.numel() for p in model.parameters())
    return model, classes, pre, ckpt, n_params


def benchmark_latency(model, device, img_size, iters=15):
    x = torch.randn(1, 3, img_size, img_size, device=device)
    with torch.inference_mode():
        for _ in range(3):
            model(x)
        started = time.time()
        for _ in range(iters):
            model(x)
    return round((time.time() - started) / iters * 1000, 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--test-dir', default=os.path.join(hw.SPLIT_V2_DIR, 'test'))
    parser.add_argument('--batch-size', type=int, default=32)
    args = parser.parse_args()

    device = hw.get_device()
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    hw.ensure_dir(hw.REPORT_DIR)
    hw.ensure_dir(hw.FIGURE_DIR)

    if not os.path.isdir(args.test_dir):
        print(f'缺少测试集目录：{args.test_dir}，请先运行 python 6.clean_data.py')
        return 1

    samples, names = hw.collect_samples(args.test_dir, verbose=False)
    print(f'测试集：{args.test_dir}，{len(samples)} 张，类别 {names}')

    results = []
    for name, path in MODELS:
        if not os.path.exists(path):
            print(f'跳过（文件不存在）：{name} <- {path}')
            continue
        model, classes, pre, ckpt, n_params = load_any_model(path, device)
        if classes != names:
            print(f'类别顺序不一致，跳过：{classes} vs {names}')
            continue
        loader = DataLoader(hw.HwDataset(samples, pre.transform),
                            batch_size=args.batch_size, shuffle=False, num_workers=0)
        metrics, probs, y_true = hw.evaluate_model(model, loader, device, classes)
        latency = benchmark_latency(model, device, pre.img_size)
        key = os.path.splitext(os.path.basename(path))[0]
        results.append({
            'name': name,
            'key': key,
            'path': path,
            'arch': ckpt.get('arch', 'HardwareCNN'),
            'img_size': pre.img_size,
            'params': int(n_params),
            'latency_ms': latency,
            'accuracy': metrics['accuracy'],
            'macro_f1': metrics['macro_f1'],
            'ece': metrics['ece'],
            'per_class': metrics['per_class'],
            'confusion_matrix': metrics['confusion_matrix'],
            'test_size': len(samples),
            'class_names': classes,
        })
        print(f"\n{name}")
        print(f"  acc={metrics['accuracy']:.4f} macro_f1={metrics['macro_f1']:.4f} "
              f"ece={metrics['ece']:.4f} | {n_params / 1e6:.2f}M 参数 | "
              f"{latency:.2f} ms/张 | 输入 {pre.img_size}px")
        hw.plot_confusion_matrix(np.array(metrics['confusion_matrix']), classes,
                                 os.path.join(hw.FIGURE_DIR, f'confusion_{key}.png'),
                                 title=f'{name} 混淆矩阵（acc={metrics["accuracy"]:.2%}）')

    if not results:
        print('没有可评估的新模型，请先训练三个模型')
        return 1

    hw.plot_comparison(
        [{'name': r['name'], 'accuracy': r['accuracy'], 'macro_f1': r['macro_f1']}
         for r in results],
        os.path.join(hw.REPORT_DIR, 'model_comparison_three.png'),
        title='新增三模型在同一清洗测试集上的表现')

    print('\n' + '=' * 78)
    print('汇总（同一清洗测试集，' + f"{results[0]['test_size']} 张）")
    print('=' * 78)
    rows = [[r['name'], f"{r['accuracy'] * 100:.2f}%", f"{r['macro_f1'] * 100:.2f}%",
             f"{r['ece']:.3f}", f"{r['params'] / 1e6:.2f}M",
             f"{r['latency_ms']:.1f} ms", f"{r['img_size']}px"] for r in results]
    print(hw.format_table(['模型', '准确率', 'Macro F1', 'ECE', '参数量', '延迟', '输入'],
                          rows))

    md = ['| 模型 | 准确率 | Macro F1 | ECE | 参数量 | CPU 延迟 | 输入尺寸 |',
          '|---|---|---|---|---|---|---|']
    for r in results:
        md.append(f"| {r['name']} | {r['accuracy'] * 100:.2f}% | {r['macro_f1'] * 100:.2f}% | "
                  f"{r['ece']:.3f} | {r['params'] / 1e6:.2f}M | {r['latency_ms']:.1f} ms | "
                  f"{r['img_size']}px |")
    with open(os.path.join(hw.REPORT_DIR, 'comparison_three_models.md'), 'w',
              encoding='utf-8') as fh:
        fh.write('\n'.join(md) + '\n')

    hw.save_json({
        'test_dir': args.test_dir,
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'scope': '新增三模型（基础 CNN / 蒸馏 / AlexNet）',
        'results': results,
    }, OUT_PATH)
    print(f'\n结果已保存：{os.path.abspath(OUT_PATH)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())