# -*- coding: utf-8 -*-
"""
② 训练集 / 测试集划分（8:2）

输入：./hardware_images/<类别>/      原始图片
输出：./hardware_images_split/
        ├── train/<类别>/   每类 80%
        └── test/<类别>/    每类 20%

运行方式（必须在 hardware_recognition 目录下）：
    python 2.split_data.py
"""

import os
import random
import shutil

SOURCE_DIR = './hardware_images'
TARGET_DIR = './hardware_images_split'
TRAIN_RATIO = 0.8
RANDOM_SEED = 42
VALID_EXTS = {'.jpg', '.jpeg', '.png', '.bmp'}


def collect_images(folder):
    """收集一个类别目录下的所有合法图片（后缀统一转小写后判断）

    注意：不要用 glob('*.jpg') + glob('*.JPG') 累加，
    Windows 上 glob 不区分大小写，会把同一张图统计两次。
    """
    return [
        os.path.join(folder, name)
        for name in os.listdir(folder)
        if os.path.isfile(os.path.join(folder, name))
        and os.path.splitext(name)[1].lower() in VALID_EXTS
    ]


def main():
    if not os.path.isdir(SOURCE_DIR):
        print(f"未找到原始数据目录：{SOURCE_DIR}")
        print("请先运行 python 1.download_data.py 采集图片")
        return

    class_names = sorted(
        d for d in os.listdir(SOURCE_DIR)
        if os.path.isdir(os.path.join(SOURCE_DIR, d))
    )
    if not class_names:
        print(f"{SOURCE_DIR} 下没有任何类别文件夹！")
        return

    train_root = os.path.join(TARGET_DIR, 'train')
    test_root = os.path.join(TARGET_DIR, 'test')

    # 清理旧的划分结果，避免残留文件干扰统计
    if os.path.exists(TARGET_DIR):
        print(f"检测到旧的划分目录，先删除：{TARGET_DIR}")
        shutil.rmtree(TARGET_DIR)

    print("========== 开始划分训练集/测试集（8:2）==========")
    total_train = total_test = 0

    for cls in class_names:
        src = os.path.join(SOURCE_DIR, cls)
        images = collect_images(src)
        if not images:
            print(f"类别「{cls}」没有图片，跳过")
            continue

        random.seed(RANDOM_SEED)        # 固定种子，保证每次划分结果一致
        random.shuffle(images)
        split_idx = int(len(images) * TRAIN_RATIO)
        train_images = images[:split_idx]
        test_images = images[split_idx:]

        train_dir = os.path.join(train_root, cls)
        test_dir = os.path.join(test_root, cls)
        os.makedirs(train_dir, exist_ok=True)
        os.makedirs(test_dir, exist_ok=True)

        for img_path in train_images:
            shutil.copy2(img_path, os.path.join(train_dir, os.path.basename(img_path)))
        for img_path in test_images:
            shutil.copy2(img_path, os.path.join(test_dir, os.path.basename(img_path)))

        total_train += len(train_images)
        total_test += len(test_images)
        print(f"「{cls}」：总{len(images)}张 → 训练集{len(train_images)}张 | 测试集{len(test_images)}张")

    print("\n========== 数据集划分完成 ==========")
    print(f"整体统计：训练集{total_train}张 | 测试集{total_test}张")
    print(f"输出目录：{os.path.abspath(TARGET_DIR)}")


if __name__ == '__main__':
    main()