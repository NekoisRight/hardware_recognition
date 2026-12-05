# -*- coding: utf-8 -*-
"""
硬件图像识别 —— 数据 / 模型 / 评估 共享工具

被以下脚本复用：
    5.audit_data.py      数据审计（重复、标签冲突、划分泄漏）
    6.clean_data.py      数据清洗 + 无泄漏组划分
    7.train_teacher.py   ResNet18 教师模型
    8.distill_student.py 知识蒸馏（教师 -> HardwareCNN 学生）
    9.evaluate.py        统一评估与图表

所有相对路径都相对 hardware_recognition/ 目录。
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import sys
from collections import defaultdict

import numpy as np
import torch
import torch.nn as nn
from PIL import Image, ImageDraw, ImageFont, ImageOps
from torchvision import transforms

# ---------------- 全局常量 ----------------
VALID_EXTS = {'.jpg', '.jpeg', '.png', '.bmp'}

MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]

# 类别固定顺序：与旧 checkpoint 的 sorted() 结果一致，保证索引不变
CLASS_NAMES = ['CPU', 'GPU', '内存条', '水冷', '风冷']

DATA_DIR = './hardware_images'                  # 原始数据
SPLIT_DIR = './hardware_images_split'           # 旧划分（3.train_cnn.py 用）
SPLIT_V2_DIR = './hardware_images_split_v2'     # 清洗 + 组划分后的数据
MODEL_DIR = './models'
REPORT_DIR = './reports'
FIGURE_DIR = './reports/figures'

plt_font_ready = False


# ---------------- 基础工具 ----------------
def set_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def get_device() -> torch.device:
    return torch.device('cuda' if torch.cuda.is_available() else 'cpu')


def ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def save_json(obj, path: str) -> None:
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def load_json(path: str, default=None):
    if not os.path.exists(path):
        return default
    # utf-8-sig：兼容记事本/PowerShell 保存时带的 BOM
    with open(path, 'r', encoding='utf-8-sig') as f:
        return json.load(f)


def file_md5(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.md5()
    with open(path, 'rb') as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def setup_plt():
    """配置 matplotlib 中文字体（只配置一次）"""
    global plt_font_ready
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    if not plt_font_ready:
        plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
        plt.rcParams['axes.unicode_minus'] = False
        plt_font_ready = True
    return plt


# ---------------- 图片读取 ----------------
def load_image(path: str, rgb: bool = True) -> Image.Image:
    """读取图片并按 EXIF 方向摆正（训练与推理必须用同一套逻辑）"""
    with open(path, 'rb') as f:
        img = Image.open(f)
        img.load()
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass
    return img.convert('RGB') if rgb else img.convert('L')


def scan_images(folder: str) -> list:
    """扫描目录下可正常解码的图片（verify + 完整解码各一次）"""
    valid = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        if os.path.splitext(name)[1].lower() not in VALID_EXTS:
            continue
        try:
            with Image.open(path) as img:
                img.verify()
            with Image.open(path) as img:
                img.convert('RGB').load()
            valid.append(path)
        except Exception as e:
            print(f"[跳过损坏图片] {path} -> {e}")
    return valid


def class_names_of(root: str) -> list:
    """类别目录名，优先按 CLASS_NAMES 顺序，未知类别追加在后"""
    if not os.path.isdir(root):
        return []
    dirs = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
    known = [c for c in CLASS_NAMES if c in dirs]
    extra = sorted(d for d in dirs if d not in CLASS_NAMES)
    return known + extra


def collect_samples(root: str, verbose: bool = True):
    """返回 (samples=[(path, label)], class_names)"""
    names = class_names_of(root)
    samples = []
    for label, cls in enumerate(names):
        folder = os.path.join(root, cls)
        paths = scan_images(folder)
        samples.extend((p, label) for p in paths)
        if verbose:
            print(f"「{cls}」有效图片：{len(paths)} 张")
    return samples, names


# ---------------- 近重复检测（dHash / aHash / 缩略图） ----------------
def dhash64(img: Image.Image, hash_size: int = 8) -> np.ndarray:
    """水平梯度哈希：对缩放/转码鲁棒，适合找出同一张图的不同尺寸版本"""
    gray = img.convert('L').resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.int16)
    return (arr[:, 1:] > arr[:, :-1]).flatten()   # (64,) 0/1


def ahash64(img: Image.Image, hash_size: int = 8) -> np.ndarray:
    """均值哈希：对亮度变化更敏感，作为 dHash 的补充"""
    gray = img.convert('L').resize((hash_size, hash_size), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.float32)
    return (arr > arr.mean()).flatten()


def thumb_vec(img: Image.Image, size: int = 16) -> np.ndarray:
    """16x16 灰度缩略图（均值/方差归一化），用于像素级复核"""
    gray = img.convert('L').resize((size, size), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.float32) / 255.0
    arr = arr - arr.mean()
    std = arr.std()
    if std > 1e-6:
        arr = arr / std
    return arr.flatten()


def sharpness_score(img: Image.Image, max_side: int = 256) -> float:
    """拉普拉斯方差（越大越清晰）"""
    gray = img.convert('L')
    w, h = gray.size
    scale = min(1.0, max_side / max(w, h))
    if scale < 1.0:
        gray = gray.resize((max(1, int(w * scale)), max(1, int(h * scale))),
                           Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.float32)
    lap = (-4 * arr[1:-1, 1:-1] + arr[:-2, 1:-1] + arr[2:, 1:-1]
           + arr[1:-1, :-2] + arr[1:-1, 2:])
    return float(lap.var())


def hamming_matrix(bits: np.ndarray) -> np.ndarray:
    """bits: (N, K) 的 0/1 矩阵 -> (N, N) 汉明距离矩阵（float matmul 实现）"""
    b = bits.astype(np.float32)
    pop = b.sum(axis=1)
    inter = b @ b.T
    dist = pop[:, None] + pop[None, :] - 2 * inter
    np.clip(dist, 0, bits.shape[1], out=dist)
    return np.rint(dist).astype(np.int32)


class UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1

    def groups(self) -> dict:
        out = defaultdict(list)
        for i in range(len(self.parent)):
            out[self.find(i)].append(i)
        return out


def compute_fingerprints(paths: list) -> dict:
    """一次性算好哈希/缩略图/质量指标，避免重复解码"""
    md5s, d_hashes, a_hashes, thumbs, sizes, sharp = [], [], [], [], [], []
    for i, p in enumerate(paths):
        try:
            img = load_image(p, rgb=True)
            md5s.append(file_md5(p))
            d_hashes.append(dhash64(img))
            a_hashes.append(ahash64(img))
            thumbs.append(thumb_vec(img))
            sizes.append(img.size)
            sharp.append(sharpness_score(img))
        except Exception as e:
            print(f"[指纹计算失败] {p} -> {e}")
            md5s.append('')
            d_hashes.append(np.zeros(64, dtype=np.int16))
            a_hashes.append(np.zeros(64, dtype=bool))
            thumbs.append(np.zeros(256, dtype=np.float32))
            sizes.append((0, 0))
            sharp.append(0.0)
        if (i + 1) % 200 == 0:
            print(f"  指纹进度：{i + 1}/{len(paths)}")
    return {
        'md5': md5s,
        'dhash': np.array(d_hashes, dtype=bool),
        'ahash': np.array(a_hashes, dtype=bool),
        'thumb': np.array(thumbs, dtype=np.float32),
        'size': sizes,
        'sharpness': np.array(sharp, dtype=np.float32),
    }


def find_dup_pairs(fingerprints: dict, dhash_dist: int = 6, ahash_dist: int = 8,
                   mad: float = 0.035, same_aspect: float = 0.08):
    """返回需要人工确认的近重复候选对 [(i, j, 指标字典)]

    判定规则（保守）：
        1) dHash 距离 <= dhash_dist
        2) aHash 距离 <= ahash_dist
        3) 16x16 归一化缩略图的平均绝对差 <= mad
        4) 宽高比接近（容差 same_aspect）
    """
    d = fingerprints['dhash'].astype(np.float32)
    a = fingerprints['ahash'].astype(np.float32)
    t = fingerprints['thumb']
    n = d.shape[0]

    dpop = d.sum(1)
    ddist = dpop[:, None] + dpop[None, :] - 2 * (d @ d.T)
    apop = a.sum(1)
    adist = apop[:, None] + apop[None, :] - 2 * (a @ a.T)

    sizes = np.array([[max(1, w), max(1, h)] for w, h in fingerprints['size']], dtype=np.float32)
    aspect = sizes[:, 0] / sizes[:, 1]
    log_asp = np.abs(np.log(aspect[:, None] / aspect[None, :]))

    ii, jj = np.where(np.triu((ddist <= dhash_dist) & (adist <= ahash_dist), k=1))
    ii, jj = np.asarray(ii), np.asarray(jj)
    if len(ii) == 0:
        return []

    # 只对候选对算像素 MAD，避免 N^2 的大矩阵
    diff = np.abs(t[ii] - t[jj])
    md = diff.mean(axis=1)
    keep = (md <= mad) & (log_asp[ii, jj] <= same_aspect)
    ii, jj, md = ii[keep], jj[keep], md[keep]

    pairs = []
    for k in range(len(ii)):
        i, j = int(ii[k]), int(jj[k])
        pairs.append((i, j, {
            'dhash': int(round(ddist[i, j])),
            'ahash': int(round(adist[i, j])),
            'mad': float(round(float(md[k]), 4)),
            'aspect_diff': float(round(float(log_asp[i, j]), 4)),
        }))
    return pairs


def build_clusters(n: int, pairs: list) -> list:
    """把候选对聚成连通分量，返回 [[idx, ...], ...]"""
    uf = UnionFind(n)
    for i, j, _ in pairs:
        uf.union(i, j)
    clusters = [sorted(g) for g in uf.groups().values() if len(g) > 1]
    clusters.sort(key=lambda g: (-len(g), g[0]))
    return clusters


# ---------------- 拼图（人工复核用） ----------------
def _font(size: int = 14):
    for p in (r'C:\Windows\Fonts\msyh.ttc', r'C:\Windows\Fonts\simhei.ttf'):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def make_contact_sheet(items: list, out_path: str, cols: int = 6, cell: int = 190,
                        title: str = ''):
    """items: [(图片路径, 说明文字)]，生成带编号/文字的拼图，方便人工复核"""
    if not items:
        return None
    rows = (len(items) + cols - 1) // cols
    pad, cap_h = 6, 34
    top = 34 if title else 0
    width = cols * (cell + pad) + pad
    height = top + rows * (cell + cap_h + pad) + pad
    canvas = Image.new('RGB', (width, height), (250, 250, 250))
    draw = ImageDraw.Draw(canvas)
    f_cap = _font(13)
    if title:
        draw.text((pad, 8), title, fill=(0, 0, 0), font=_font(18))

    for idx, (path, caption) in enumerate(items):
        r, c = divmod(idx, cols)
        x = pad + c * (cell + pad)
        y = top + pad + r * (cell + cap_h + pad)
        try:
            img = load_image(path, rgb=True)
            img.thumbnail((cell, cell), Image.Resampling.LANCZOS)
            canvas.paste(img, (x + (cell - img.width) // 2, y + (cell - img.height) // 2))
        except Exception:
            draw.rectangle([x, y, x + cell, y + cell], outline=(255, 0, 0), width=2)
        draw.rectangle([x, y, x + cell, y + cell], outline=(200, 200, 200), width=1)
        text = caption if len(caption) <= 30 else caption[:29] + '…'
        draw.text((x + 2, y + cell + 2), text, fill=(20, 20, 20), font=f_cap)

    ensure_dir(os.path.dirname(os.path.abspath(out_path)))
    canvas.save(out_path, quality=88)
    return out_path


# ---------------- 模型 ----------------
class HardwareCNN(nn.Module):
    """轻量级 4 层卷积网络（学生模型）

    与旧版 3.train_cnn.py / 4.classifier_ui.py 完全兼容：
        img_size=128 时结构、参数名、形状逐层一致，旧权重可直接 load。
    img_size 必须能被 16 整除（4 次 MaxPool2d）。
    """

    def __init__(self, num_classes: int = 5, img_size: int = 128):
        super().__init__()
        if img_size % 16 != 0:
            raise ValueError(f'img_size 必须能被 16 整除，当前 {img_size}')
        self.img_size = img_size
        self.features = nn.Sequential(
            nn.Conv2d(3, 32, 3, padding=1), nn.ReLU(inplace=True), nn.MaxPool2d(2),
            nn.Conv2d(32, 64, 3, padding=1), nn.ReLU(inplace=True), nn.MaxPool2d(2),
            nn.Conv2d(64, 128, 3, padding=1), nn.ReLU(inplace=True), nn.MaxPool2d(2),
            nn.Conv2d(128, 128, 3, padding=1), nn.ReLU(inplace=True), nn.MaxPool2d(2),
        )
        feat = img_size // 16
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(0.5),
            nn.Linear(128 * feat * feat, 256), nn.ReLU(inplace=True),
            nn.Dropout(0.5),
            nn.Linear(256, num_classes),
        )

    def forward(self, x):
        return self.classifier(self.features(x))


def build_student(num_classes: int, img_size: int = 128) -> HardwareCNN:
    return HardwareCNN(num_classes=num_classes, img_size=img_size)


class AlexNetHW(nn.Module):
    """AlexNet 卷积神经网络（按实验指导书 3.2 节结构实现）

    结构（5 个卷积层 + 3 个全连接层，深度 8 层）：
        Conv1: 96 个 11x11 卷积核，步长 4 + ReLU + BN + MaxPool(3x3, 2)
        Conv2: 256 个 5x5 卷积核，步长 1 + ReLU + BN + MaxPool(3x3, 2)
        Conv3: 384 个 3x3 卷积核，步长 1 + ReLU
        Conv4: 384 个 3x3 卷积核，步长 1 + ReLU
        Conv5: 256 个 3x3 卷积核，步长 1 + ReLU + MaxPool(3x3, 2)
        Fc6: 4096 + Dropout    Fc7: 4096 + Dropout    Fc8: num_classes

    说明：指导书以 Keras 描述；本项目统一使用 PyTorch，这里按同一结构
    逐层等价实现，并加入 AdaptiveAvgPool(6x6) 以兼容 128 / 224 / 227 输入。
    """

    def __init__(self, num_classes: int = 5, dropout: float = 0.5):
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(3, 96, kernel_size=11, stride=4, padding=2, bias=False),
            nn.ReLU(inplace=True),
            nn.BatchNorm2d(96),
            nn.MaxPool2d(kernel_size=3, stride=2),
            nn.Conv2d(96, 256, kernel_size=5, stride=1, padding=2, bias=False),
            nn.ReLU(inplace=True),
            nn.BatchNorm2d(256),
            nn.MaxPool2d(kernel_size=3, stride=2),
            nn.Conv2d(256, 384, kernel_size=3, stride=1, padding=1),
            nn.ReLU(inplace=True),
            nn.Conv2d(384, 384, kernel_size=3, stride=1, padding=1),
            nn.ReLU(inplace=True),
            nn.Conv2d(384, 256, kernel_size=3, stride=1, padding=1),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(kernel_size=3, stride=2),
        )
        self.avgpool = nn.AdaptiveAvgPool2d((6, 6))
        self.classifier = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(256 * 6 * 6, 4096),
            nn.ReLU(inplace=True),
            nn.Dropout(p=dropout),
            nn.Linear(4096, 4096),
            nn.ReLU(inplace=True),
            nn.Dropout(p=dropout),
            nn.Linear(4096, num_classes),
        )

    def forward(self, x):
        x = self.features(x)
        x = self.avgpool(x)
        x = torch.flatten(x, 1)
        return self.classifier(x)


def build_alexnet(num_classes: int, dropout: float = 0.5) -> AlexNetHW:
    return AlexNetHW(num_classes=num_classes, dropout=dropout)


PRETRAINED_DIR = './models/pretrained'
RESNET18_FILE = 'resnet18-f37072fd.pth'
RESNET50_FILE = 'resnet50-0676ba61.pth'
MOBILENET_FILE = 'mobilenet_v3_small-047dcff4.pth'

# 可选的学生架构：arch 名称 -> 说明
STUDENT_ARCHS = {
    'hardware_cnn': '原项目轻量 CNN（2.34M 参数，从零训练）',
    'mobilenet_v3_small': 'MobileNetV3-Small（预训练，2.54M 参数）',
    'alexnet': 'AlexNet（58.3M 参数，按实验指导书结构）',
    'resnet50': 'ResNet50（ImageNet 预训练迁移，23.5M 参数）',
}


def _load_local_weights(model, filename, fallback_weights=None, tag=''):
    """优先加载项目内自带权重，失败再回退 torchvision 自动下载"""
    local = os.path.join(PRETRAINED_DIR, filename)
    if os.path.exists(local):
        try:
            try:
                sd = torch.load(local, map_location='cpu', weights_only=True)
            except TypeError:
                sd = torch.load(local, map_location='cpu')
            if isinstance(sd, dict) and 'state_dict' in sd:
                sd = sd['state_dict']
            model.load_state_dict(sd, strict=True)
            print(f'{tag}已加载本地预训练权重：{local}')
            return True
        except Exception as e:
            print(f'{tag}本地预训练权重加载失败（{e}），尝试自动下载')
    if fallback_weights is not None:
        try:
            model.load_state_dict(fallback_weights.get_state_dict(progress=True), strict=True)
            print(f'{tag}已加载 torchvision 官方预训练权重')
            return True
        except Exception as e:
            print(f'{tag}预训练权重不可用，随机初始化：{e}')
    return False


def build_teacher(num_classes: int, pretrained: bool = True) -> nn.Module:
    """ResNet18 教师模型：ImageNet 预训练 + 替换分类头

    优先加载项目内自带的权重（models/pretrained/），
    避免离线环境 / 证书问题导致下载失败；找不到时再回退 torchvision 自动下载。
    """
    from torchvision import models
    model = models.resnet18(weights=None)
    if pretrained:
        _load_local_weights(model, RESNET18_FILE, models.ResNet18_Weights.DEFAULT, '教师模型')
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


def build_mobilenet_student(num_classes: int, pretrained: bool = True) -> nn.Module:
    """MobileNetV3-Small 学生模型：预训练初始化 + 替换分类头"""
    from torchvision import models
    model = models.mobilenet_v3_small(weights=None)
    if pretrained:
        _load_local_weights(model, MOBILENET_FILE,
                            models.MobileNet_V3_Small_Weights.DEFAULT, '学生模型')
    in_features = model.classifier[-1].in_features
    model.classifier[-1] = nn.Linear(in_features, num_classes)
    return model


def build_resnet50(num_classes: int, pretrained: bool = True) -> nn.Module:
    """ResNet50 迁移学习模型：3+4+6+3 个残差块，替换为当前类别数。

    与独立训练脚本 resnet50_supplement/train_resnet50.py 的结构一致，
    推理时以 pretrained=False 构建后加载 checkpoint。
    """
    from torchvision import models
    model = models.resnet50(weights=None)
    if pretrained:
        _load_local_weights(model, RESNET50_FILE,
                            models.ResNet50_Weights.DEFAULT, 'ResNet50 迁移模型')
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


def build_student_by_arch(arch: str, num_classes: int, img_size: int = 128,
                          pretrained: bool = True) -> nn.Module:
    """按 checkpoint 里的 arch 字段构建学生模型（训练 / 评估 / 界面共用）"""
    arch = arch or 'HardwareCNN'
    if arch in ('HardwareCNN', 'hardware_cnn'):
        return build_student(num_classes, img_size)
    if arch == 'mobilenet_v3_small':
        return build_mobilenet_student(num_classes, pretrained)
    if arch in ('alexnet', 'AlexNet'):
        return build_alexnet(num_classes)
    if arch in ('resnet50', 'ResNet50'):
        return build_resnet50(num_classes, pretrained)
    raise ValueError(f'未知的学生架构：{arch}')


# ---------------- 预处理 ----------------
def build_eval_transform(img_size: int, mode: str = 'center_crop', crop_pct: float = 0.875):
    """评估/推理预处理。

    mode='center_crop'：短边缩放到 img_size/crop_pct 后中心裁剪，保持宽高比（推荐）
    mode='squash'     ：直接 Resize((img_size, img_size))，与旧脚本/旧界面一致
    """
    if mode == 'squash':
        ops = [transforms.Resize((img_size, img_size))]
    else:
        resize = int(round(img_size / crop_pct))
        ops = [transforms.Resize(resize), transforms.CenterCrop(img_size)]
    ops += [transforms.ToTensor(), transforms.Normalize(mean=MEAN, std=STD)]
    return transforms.Compose(ops)


def build_train_transform(img_size: int, strength: str = 'strong'):
    """训练预处理（strength='strong' 用于小样本抗过拟合）"""
    if strength == 'strong':
        ops = [
            transforms.RandomResizedCrop(img_size, scale=(0.60, 1.0), ratio=(0.75, 1.333)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.ColorJitter(brightness=0.35, contrast=0.35, saturation=0.25, hue=0.05),
            transforms.RandomRotation(degrees=12, fill=(124, 124, 124)),
        ]
    elif strength == 'medium':
        ops = [
            transforms.RandomResizedCrop(img_size, scale=(0.75, 1.0), ratio=(0.8, 1.25)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.15),
        ]
    else:   # 旧版增强，用于复现 baseline
        ops = [
            transforms.Resize((img_size, img_size)),
            transforms.RandomRotation(20),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.RandomResizedCrop(img_size, scale=(0.8, 1.0)),
        ]
    ops += [transforms.ToTensor(), transforms.Normalize(mean=MEAN, std=STD)]
    if strength == 'strong':
        ops.append(transforms.RandomErasing(p=0.20, scale=(0.02, 0.12), value='random'))
    return transforms.Compose(ops)


class HwDataset(torch.utils.data.Dataset):
    """按 (path, label) 列表读取；可选返回图片索引（蒸馏时对齐教师缓存）"""

    def __init__(self, samples, transform=None, return_index: bool = False):
        self.samples = samples
        self.transform = transform
        self.return_index = return_index

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        path, label = self.samples[idx]
        img = load_image(path, rgb=True)
        if self.transform:
            img = self.transform(img)
        if self.return_index:
            return img, label, idx
        return img, label


# ---------------- 训练 / 评估 ----------------
def run_epoch(model, loader, criterion, device, optimizer=None, desc=None,
              teacher=None, kd_alpha=0.0, kd_T=4.0):
    """通用训练/评估循环。

    teacher 不为空且 kd_alpha>0 时启用知识蒸馏损失：
        loss = (1-alpha)*CE(student, y) + alpha*T^2*KL(student/T || teacher/T)
    """
    is_train = optimizer is not None
    model.train() if is_train else model.eval()
    total_loss = correct = total = 0
    desc = desc or ('Train' if is_train else 'Eval ')

    try:
        from tqdm import tqdm
        loop = tqdm(loader, desc=desc, ncols=80, leave=False, disable=None)
    except Exception:
        loop = loader

    use_kd = teacher is not None and kd_alpha > 0.0
    if use_kd:
        teacher.eval()

    for batch in loop:
        if len(batch) == 3:
            images, labels, _ = batch
        else:
            images, labels = batch
        images, labels = images.to(device), labels.to(device)

        with torch.set_grad_enabled(is_train):
            outputs = model(images)
            loss = _combined_loss(outputs, labels, criterion, teacher, images,
                                  kd_alpha, kd_T) if use_kd else criterion(outputs, labels)
            if is_train:
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                optimizer.step()

        total_loss += loss.item() * images.size(0)
        correct += (outputs.argmax(1) == labels).sum().item()
        total += labels.size(0)
        if hasattr(loop, 'set_postfix'):
            loop.set_postfix(loss=f"{loss.item():.4f}", acc=f"{correct / max(1, total):.4f}")

    return total_loss / max(1, total), correct / max(1, total)


def _combined_loss(student_logits, labels, ce_criterion, teacher, images, alpha, T):
    with torch.no_grad():
        teacher_logits = teacher(images)          # 教师与学生吃同一张增广图
    ce = ce_criterion(student_logits, labels)
    kd = nn.functional.kl_div(
        nn.functional.log_softmax(student_logits / T, dim=1),
        nn.functional.softmax(teacher_logits / T, dim=1),
        reduction='batchmean',
    ) * (T * T)
    return (1.0 - alpha) * ce + alpha * kd


@torch.no_grad()
def predict_logits(model, loader, device):
    """返回 (logits[N,C], labels[N])"""
    model.eval()
    out_logits, out_labels = [], []
    for batch in loader:
        images, labels = batch[0].to(device), batch[1]
        out_logits.append(model(images).float().cpu())
        out_labels.append(labels.clone())
    return torch.cat(out_logits), torch.cat(out_labels)


@torch.no_grad()
def evaluate_model(model, loader, device, class_names: list):
    """完整评估：返回 (metrics 字典, 概率矩阵, 真实标签)"""
    model.eval()
    logits, labels = predict_logits(model, loader, device)
    probs = torch.softmax(logits, dim=1).numpy()
    y_true = labels.numpy()
    y_pred = probs.argmax(1)
    cm = confusion_matrix(y_true, y_pred, len(class_names))
    metrics = per_class_metrics(cm, class_names)
    metrics['ece'] = round(expected_calibration_error(probs, y_true), 4)
    metrics['confusion_matrix'] = cm.tolist()
    return metrics, probs, y_true


def confusion_matrix(y_true, y_pred, n_classes: int) -> np.ndarray:
    cm = np.zeros((n_classes, n_classes), dtype=np.int64)
    for t, p in zip(y_true, y_pred):
        cm[int(t), int(p)] += 1
    return cm


def per_class_metrics(cm: np.ndarray, class_names: list) -> dict:
    """由混淆矩阵算每类 precision / recall / f1 及 macro 平均"""
    cm = cm.astype(np.float64)
    n = len(class_names)
    rows, cols = cm.sum(1), cm.sum(0)
    per = []
    for i, name in enumerate(class_names):
        tp = cm[i, i]
        prec = tp / cols[i] if cols[i] > 0 else 0.0
        rec = tp / rows[i] if rows[i] > 0 else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0
        per.append({'class': name, 'precision': round(float(prec), 4),
                    'recall': round(float(rec), 4), 'f1': round(float(f1), 4),
                    'support': int(rows[i])})
    return {
        'per_class': per,
        'accuracy': round(float(np.trace(cm) / max(1, cm.sum())), 4),
        'macro_precision': round(float(np.mean([p['precision'] for p in per])), 4),
        'macro_recall': round(float(np.mean([p['recall'] for p in per])), 4),
        'macro_f1': round(float(np.mean([p['f1'] for p in per])), 4),
        'support': int(cm.sum()),
    }


def expected_calibration_error(probs: np.ndarray, y_true: np.ndarray, n_bins: int = 10) -> float:
    """ECE：界面展示的置信度是否可信，值越小越可信"""
    conf = probs.max(axis=1)
    pred = probs.argmax(axis=1)
    acc = (pred == y_true).astype(np.float32)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        m = (conf > bins[i]) & (conf <= bins[i + 1])
        if not m.any():
            continue
        ece += m.sum() * abs(acc[m].mean() - conf[m].mean())
    return float(ece / max(1, len(conf)))


def plot_confusion_matrix(cm: np.ndarray, class_names: list, out_path: str,
                          title: str = '混淆矩阵', normalize: bool = True):
    plt = setup_plt()
    mat = cm.astype(np.float64)
    if normalize:
        row = mat.sum(1, keepdims=True)
        mat = np.divide(mat, np.maximum(row, 1))
    fig, ax = plt.subplots(figsize=(6.4, 5.4))
    im = ax.imshow(mat, cmap='Blues', vmin=0, vmax=1 if normalize else None)
    ax.set_xticks(range(len(class_names)))
    ax.set_yticks(range(len(class_names)))
    ax.set_xticklabels(class_names, rotation=30, ha='right')
    ax.set_yticklabels(class_names)
    ax.set_xlabel('预测类别')
    ax.set_ylabel('真实类别')
    ax.set_title(title)
    thresh = mat.max() * 0.55 if mat.size else 0.5
    for i in range(len(class_names)):
        for j in range(len(class_names)):
            val = mat[i, j]
            text = f'{val:.2f}' if normalize else f'{int(cm[i, j])}'
            ax.text(j, i, text, ha='center', va='center', fontsize=9,
                    color='white' if val > thresh else '#222222')
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    ensure_dir(os.path.dirname(os.path.abspath(out_path)))
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'混淆矩阵已保存：{out_path}')
    return out_path


def plot_history(history: dict, out_path: str, title: str = '训练曲线',
                 val_label: str = '验证集'):
    plt = setup_plt()
    va = history['val_acc'] if 'val_acc' in history else history['test_acc']
    vl = history['val_loss'] if 'val_loss' in history else history['test_loss']
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    epochs = range(1, len(history['train_acc']) + 1)
    axes[0].plot(epochs, history['train_acc'], 'o-', label='训练准确率', markersize=3)
    axes[0].plot(epochs, va, 's-', label=f'{val_label}准确率', markersize=3)
    axes[0].set_title(f'{title} - 准确率')
    axes[0].set_xlabel('Epoch')
    axes[0].set_ylabel('Accuracy')
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    axes[1].plot(epochs, history['train_loss'], 'o-', label='训练损失', markersize=3)
    axes[1].plot(epochs, vl, 's-', label=f'{val_label}损失', markersize=3)
    axes[1].set_title(f'{title} - 损失')
    axes[1].set_xlabel('Epoch')
    axes[1].set_ylabel('Loss')
    axes[1].legend()
    axes[1].grid(alpha=0.3)
    fig.tight_layout()
    ensure_dir(os.path.dirname(os.path.abspath(out_path)))
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'训练曲线已保存：{out_path}')
    return out_path


def plot_comparison(rows: list, out_path: str, title: str = '模型准确率对比'):
    """rows: [{'name':..., 'accuracy':..., 'macro_f1':...}]，横向柱状图"""
    plt = setup_plt()
    names = [r['name'] for r in rows]
    acc = [r['accuracy'] * 100 for r in rows]
    f1 = [r.get('macro_f1', 0) * 100 for r in rows]
    y = np.arange(len(rows))
    fig, ax = plt.subplots(figsize=(9.5, max(3.2, 0.62 * len(rows) + 1.6)))
    h = 0.36
    b1 = ax.barh(y - h / 2, acc, h, label='准确率', color='#3b7dd8')
    b2 = ax.barh(y + h / 2, f1, h, label='Macro F1', color='#f0a03c')
    for bars in (b1, b2):
        for b in bars:
            v = b.get_width()
            ax.text(v + 0.8, b.get_y() + b.get_height() / 2, f'{v:.1f}%',
                    va='center', fontsize=9)
    ax.set_yticks(y)
    ax.set_yticklabels(names)
    ax.invert_yaxis()
    ax.set_xlim(0, 105)
    ax.set_xlabel('百分比 (%)')
    ax.set_title(title)
    ax.legend(loc='lower right')
    ax.grid(axis='x', alpha=0.3)
    fig.tight_layout()
    ensure_dir(os.path.dirname(os.path.abspath(out_path)))
    fig.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'对比图已保存：{out_path}')
    return out_path


# ---------------- checkpoint ----------------
def save_checkpoint(path: str, model, class_names: list, img_size: int,
                    preprocess: dict, metrics: dict, extra: dict = None):
    payload = {
        'model_state_dict': model.state_dict(),
        'class_names': class_names,
        'img_size': img_size,
        'preprocess': preprocess,
        'metrics': metrics,
        'arch': 'HardwareCNN',
        'saved_at': __import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
    if extra:
        payload.update(extra)
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    torch.save(payload, path)


def load_checkpoint(path: str, device=None):
    device = device or get_device()
    return torch.load(path, map_location=device, weights_only=False)


class Preprocess:
    """把 checkpoint 里的预处理配置转成 PIL 变换（界面与评估共用）"""

    def __init__(self, img_size: int = 128, mode: str = 'center_crop', crop_pct: float = 0.875):
        self.img_size = int(img_size)
        self.mode = mode
        self.crop_pct = float(crop_pct)
        self.transform = build_eval_transform(self.img_size, self.mode, self.crop_pct)

    @classmethod
    def from_checkpoint(cls, ckpt: dict):
        pre = (ckpt or {}).get('preprocess') or {}
        return cls(
            img_size=int(pre.get('img_size', (ckpt or {}).get('img_size', 128))),
            mode=pre.get('mode', 'squash'),          # 缺省 = 旧模型的 Resize 挤压
            crop_pct=float(pre.get('crop_pct', 0.875)),
        )

    def to_dict(self) -> dict:
        return {'img_size': self.img_size, 'mode': self.mode, 'crop_pct': self.crop_pct}


# ---------------- 输出表 ----------------
def format_table(headers: list, rows: list) -> str:
    """等宽对齐的中文表格（中文按 2 个字符宽度对齐）"""
    def w(s):
        return sum(2 if ord(ch) > 127 else 1 for ch in str(s))
    cols = len(headers)
    widths = []
    for c in range(cols):
        widths.append(max([w(headers[c])] + [w(r[c]) for r in rows]))
    def line(cells, fill=' '):
        return '| ' + ' | '.join(str(c) + fill * (widths[i] - w(c)) for i, c in enumerate(cells)) + ' |'
    sep = '|' + '|'.join('-' * (widths[i] + 2) for i in range(cols)) + '|'
    out = [line(headers), sep] + [line(r) for r in rows]
    return '\n'.join(out)
