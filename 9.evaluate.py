# -*- coding: utf-8 -*-
"""
⑨ 统一评估与对比

做三件事：
    1. 复现旧报告的口径：旧模型在旧测试集（hardware_images_split/test）上的准确率
    2. 所有模型在同一套“清洗后、无泄漏”的测试集上重新打分（唯一公平的比较口径）
    3. 输出对比表、混淆矩阵、准确率-延迟散点图，并生成 Markdown 表格片段

运行方式（必须在 hardware_recognition 目录下）：
    python 9.evaluate.py

输出：
    reports/metrics_comparison.json
    reports/comparison_table.md
    reports/model_comparison.png
    reports/figures/accuracy_vs_latency.png
    reports/figures/confusion_*.png
"""

import argparse
import json
import os
import time

import numpy as np
import torch
from torch.utils.data import DataLoader

import hw_common as hw

# 展示名 -> checkpoint 路径（不存在的模型会自动跳过）
MODELS = [
    ('旧模型（原数据/128px 挤压）', './models/legacy_baseline.pth'),
    ('教师 ResNet18（224px）', './models/teacher_resnet18.pth'),
    ('学生 CE·原架构（128px）', './models/student_ce128.pth'),
    ('学生 KD·原架构（128px）', './models/student_kd128.pth'),
    ('学生 CE·MobileNetV3（224px）', './models/student_ce_mnv3.pth'),
    ('学生 KD·MobileNetV3（224px·部署）', './models/student_kd_mnv3.pth'),
]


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
        t = time.time()
        for _ in range(iters):
            model(x)
    return round((time.time() - t) / iters * 1000, 2)


def eval_on_dir(model, pre, class_names, root, device, batch_size=32):
    samples, names = hw.collect_samples(root, verbose=False)
    if [n for n in names if n in class_names] != class_names:
        raise RuntimeError(f'目录 {root} 的类别与模型不一致：{names} vs {class_names}')
    loader = DataLoader(hw.HwDataset(samples, pre.transform), batch_size=batch_size,
                        shuffle=False, num_workers=0)
    metrics, probs, y_true = hw.evaluate_model(model, loader, device, class_names)
    return metrics, probs, y_true, samples


def legacy_protocol_check(device):
    """复现旧报告口径：旧模型 + 旧测试集 + 旧预处理"""
    path = './models/legacy_baseline.pth'
    test_root = os.path.join(hw.SPLIT_DIR, 'test')
    if not (os.path.exists(path) and os.path.isdir(test_root)):
        return None
    model, classes, pre, ckpt, _ = load_any_model(path, device)
    metrics, _, _, samples = eval_on_dir(model, pre, classes, test_root, device)
    saved = ckpt.get('final_accuracy')
    # evaluate_model 把 accuracy 四舍五入到 4 位小数，比较时用同样精度，
    # 否则 0.6452 vs 0.645161… 会被 1e-6 容差判成“不一致”（假阴性）。
    acc = metrics['accuracy']
    match = (saved is None) or abs(round(float(saved), 4) - acc) < 1e-4
    return {
        'accuracy': acc,
        'correct': int(round(acc * len(samples))),
        'total': len(samples),
        'saved_final_accuracy': saved,
        'match_saved': bool(match),
        'per_class': metrics['per_class'],
    }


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

    print('=' * 78)
    print('① 旧报告口径复现（旧模型 + 旧测试集 + 旧预处理）')
    print('=' * 78)
    legacy = legacy_protocol_check(device)
    if legacy:
        print(f"旧口径准确率：{legacy['accuracy']:.4f} "
              f"({legacy['correct']}/{legacy['total']})，"
              f"checkpoint 记录：{legacy['saved_final_accuracy']}，"
              f"一致：{legacy['match_saved']}")
    else:
        print('跳过（缺少旧模型或旧测试集）')

    print('\n' + '=' * 78)
    print('② 统一口径：所有模型在清洗后无泄漏测试集上评估')
    print(f"   测试集：{args.test_dir}")
    print('=' * 78)

    results = []
    for name, path in MODELS:
        if not os.path.exists(path):
            print(f'跳过（文件不存在）：{name} <- {path}')
            continue
        model, classes, pre, ckpt, n_params = load_any_model(path, device)
        metrics, probs, y_true, samples = eval_on_dir(
            model, pre, classes, args.test_dir, device, args.batch_size)
        latency = benchmark_latency(model, device, pre.img_size)
        key = os.path.splitext(os.path.basename(path))[0]
        results.append({
            'name': name,
            'key': key,
            'path': path,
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
        print('没有可评估的模型')
        return 1

    # ---------- 对比图 ----------
    hw.plot_comparison(
        [{'name': r['name'], 'accuracy': r['accuracy'], 'macro_f1': r['macro_f1']}
         for r in results],
        os.path.join(hw.REPORT_DIR, 'model_comparison.png'),
        title='各模型在同一清洗测试集上的表现')

    # 准确率 - 延迟散点
    plt = hw.setup_plt()
    fig, ax = plt.subplots(figsize=(8.2, 5.2))
    for r in results:
        ax.scatter(r['latency_ms'], r['accuracy'] * 100, s=90)
        ax.annotate(r['name'], (r['latency_ms'], r['accuracy'] * 100),
                    textcoords='offset points', xytext=(7, 4), fontsize=9)
    ax.set_xlabel('CPU 单张推理延迟 (ms)')
    ax.set_ylabel('测试准确率 (%)')
    ax.set_title('准确率 vs 推理延迟（越靠左上越好）')
    ax.grid(alpha=0.3)
    fig.tight_layout()
    scatter_path = os.path.join(hw.FIGURE_DIR, 'accuracy_vs_latency.png')
    fig.savefig(scatter_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'\n准确率-延迟散点图：{scatter_path}')

    # ---------- 汇总 ----------
    print('\n' + '=' * 78)
    print('③ 汇总（同一清洗测试集，' + f"{results[0]['test_size']} 张）")
    print('=' * 78)
    rows = []
    for r in results:
        rows.append([r['name'], f"{r['accuracy'] * 100:.2f}%", f"{r['macro_f1'] * 100:.2f}%",
                     f"{r['ece']:.3f}", f"{r['params'] / 1e6:.2f}M",
                     f"{r['latency_ms']:.1f} ms", f"{r['img_size']}px"])
    print(hw.format_table(['模型', '准确率', 'Macro F1', 'ECE', '参数量', '延迟', '输入'],
                          rows))

    md = ['| 模型 | 准确率 | Macro F1 | ECE | 参数量 | CPU 延迟 | 输入尺寸 |',
          '|---|---|---|---|---|---|---|']
    for r in results:
        md.append(f"| {r['name']} | {r['accuracy'] * 100:.2f}% | {r['macro_f1'] * 100:.2f}% | "
                  f"{r['ece']:.3f} | {r['params'] / 1e6:.2f}M | {r['latency_ms']:.1f} ms | "
                  f"{r['img_size']}px |")
    with open(os.path.join(hw.REPORT_DIR, 'comparison_table.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(md) + '\n')

    hw.save_json({
        'test_dir': args.test_dir,
        'legacy_protocol': legacy,
        'results': results,
    }, os.path.join(hw.REPORT_DIR, 'metrics_comparison.json'))

    # 每类指标表（部署模型）
    deployed = [r for r in results if 'kd_mnv3' in r['key']]
    target = deployed[0] if deployed else results[-1]
    print(f"\n{target['name']} 每类指标：")
    print(hw.format_table(['类别', 'Precision', 'Recall', 'F1', '样本数'],
                          [[p['class'], f"{p['precision']:.3f}", f"{p['recall']:.3f}",
                            f"{p['f1']:.3f}", p['support']] for p in target['per_class']]))

    print(f"\n结果已保存：{os.path.join(hw.REPORT_DIR, 'metrics_comparison.json')}")
    print(f"Markdown 表格：{os.path.join(hw.REPORT_DIR, 'comparison_table.md')}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
