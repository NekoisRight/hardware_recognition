# -*- coding: utf-8 -*-
"""
③ 硬件图片分类 CNN 训练与评估

输入：./hardware_images_split/train, ./hardware_images_split/test
输出：./models/hardware_classification_model.pth
      ./training_history.png
      ./prediction_<类别>.png

运行方式（必须在 hardware_recognition 目录下）：
    python 3.train_cnn.py
"""

import os
import copy
import matplotlib
matplotlib.use('Agg')                 # 无 GUI 环境也能画图，只保存文件不弹窗
import matplotlib.pyplot as plt
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from torchvision import transforms
from PIL import Image, UnidentifiedImageError
from tqdm import tqdm
from datetime import datetime

# ---------------- 全局配置 ----------------
IMG_SIZE = 128
BATCH_SIZE = 32
EPOCHS = 50
LR = 0.001
DATA_DIR = './hardware_images_split'
MODEL_DIR = './models'
MODEL_PATH = os.path.join(MODEL_DIR, 'hardware_classification_model.pth')
HISTORY_PATH = './training_history.png'

MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]
VALID_EXTS = {'.jpg', '.jpeg', '.png', '.bmp'}

plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False


# ---------------- 模型定义 ----------------
class HardwareCNN(nn.Module):
    """4 层卷积 + 2 层全连接的轻量 CNN（输入 128×128×3）"""

    def __init__(self, num_classes=5):
        super().__init__()
        self.features = nn.Sequential(
            # [3,128,128] -> [32,64,64]
            nn.Conv2d(3, 32, kernel_size=3, padding=1),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            # [32,64,64] -> [64,32,32]
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            # [64,32,32] -> [128,16,16]
            nn.Conv2d(64, 128, kernel_size=3, padding=1),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            # [128,16,16] -> [128,8,8]
            nn.Conv2d(128, 128, kernel_size=3, padding=1),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
        )
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(0.5),
            nn.Linear(128 * 8 * 8, 256),   # 输入尺寸若改为 224，这里要改成 128*14*14
            nn.ReLU(inplace=True),
            nn.Dropout(0.5),
            nn.Linear(256, num_classes),
        )

    def forward(self, x):
        return self.classifier(self.features(x))


# ---------------- 数据加载 ----------------
def scan_valid_images(folder):
    """扫描目录下的图片，并用 verify() 过滤损坏文件"""
    valid = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path) or os.path.splitext(name)[1].lower() not in VALID_EXTS:
            continue
        try:
            with Image.open(path) as img:
                img.verify()           # 检查文件头是否完整
            with Image.open(path) as img:
                img.convert('RGB').load()   # 完整解码一次，顺带发现截断文件
            valid.append(path)
        except (UnidentifiedImageError, OSError, ValueError):
            print(f"跳过损坏/无效图片：{path}")
    return valid


class HardwareDataset(Dataset):
    """按 (路径, 标签) 列表读取，读图时统一转 RGB"""

    def __init__(self, samples, transform=None):
        self.samples = samples
        self.transform = transform

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        path, label = self.samples[idx]
        with open(path, 'rb') as f:
            img = Image.open(f)
            img = img.convert('RGB')   # 灰度图 / RGBA 图统一成 3 通道
        if self.transform:
            img = self.transform(img)
        return img, label


def build_dataset(root):
    """构建 (样本列表, 类别名列表)"""
    class_names = sorted(
        d for d in os.listdir(root)
        if os.path.isdir(os.path.join(root, d))
    )
    samples = []
    for label, cls in enumerate(class_names):
        cls_dir = os.path.join(root, cls)
        for path in scan_valid_images(cls_dir):
            samples.append((path, label))
        print(f"「{cls}」有效图片：{sum(1 for _, l in samples if l == label)} 张")
    return samples, class_names


# ---------------- 训练 / 验证 ----------------
def run_epoch(model, loader, criterion, device, optimizer=None):
    """optimizer 不为 None 时是训练模式，否则是评估模式"""
    is_train = optimizer is not None
    model.train() if is_train else model.eval()

    total_loss = 0.0
    correct = 0
    total = 0
    desc = 'Train' if is_train else 'Test '

    context = torch.enable_grad() if is_train else torch.no_grad()
    with context:
        loop = tqdm(loader, desc=desc, ncols=80, leave=False)
        for images, labels in loop:
            images, labels = images.to(device), labels.to(device)

            with torch.set_grad_enabled(is_train):
                outputs = model(images)
                loss = criterion(outputs, labels)
                if is_train:
                    optimizer.zero_grad()
                    loss.backward()
                    optimizer.step()

            # 按样本数加权累加，得到真实平均损失
            total_loss += loss.item() * images.size(0)
            _, predicted = torch.max(outputs, 1)
            correct += (predicted == labels).sum().item()
            total += labels.size(0)
            loop.set_postfix(loss=f"{loss.item():.4f}",
                             acc=f"{correct / total:.4f}")

    return total_loss / total, correct / total


def plot_history(history, save_path):
    """保存训练曲线（左：准确率，右：损失）"""
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    epochs = range(1, len(history['train_acc']) + 1)

    axes[0].plot(epochs, history['train_acc'], 'o-', label='训练准确率')
    axes[0].plot(epochs, history['test_acc'], 's-', label='测试准确率')
    axes[0].set_title('准确率曲线')
    axes[0].set_xlabel('Epoch')
    axes[0].set_ylabel('Accuracy')
    axes[0].legend()
    axes[0].grid(alpha=0.3)

    axes[1].plot(epochs, history['train_loss'], 'o-', label='训练损失')
    axes[1].plot(epochs, history['test_loss'], 's-', label='测试损失')
    axes[1].set_title('损失曲线')
    axes[1].set_xlabel('Epoch')
    axes[1].set_ylabel('Loss')
    axes[1].legend()
    axes[1].grid(alpha=0.3)

    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"训练曲线已保存：{save_path}")


def visualize_prediction(model, device, class_names, test_root):
    """从测试集取一张图预测，并把结果画到文件"""
    try:
        sample_path, sample_label = None, 0
        for label, cls in enumerate(class_names):
            cls_dir = os.path.join(test_root, cls)
            if not os.path.isdir(cls_dir):
                continue
            for name in sorted(os.listdir(cls_dir)):
                if os.path.splitext(name)[1].lower() in VALID_EXTS:
                    sample_path, sample_label = os.path.join(cls_dir, name), label
                    break
            if sample_path:
                break
        if not sample_path:
            return

        transform = transforms.Compose([
            transforms.Resize((IMG_SIZE, IMG_SIZE)),
            transforms.ToTensor(),
            transforms.Normalize(mean=MEAN, std=STD),
        ])
        with open(sample_path, 'rb') as f:
            image = Image.open(f).convert('RGB')

        model.eval()
        with torch.no_grad():
            logits = model(transform(image).unsqueeze(0).to(device))
            prob = torch.softmax(logits, dim=1)
            confidence, idx = torch.max(prob, 1)

        pred_cls = class_names[idx.item()]
        conf = confidence.item() * 100

        plt.figure(figsize=(4.5, 4.5))
        plt.imshow(image)
        plt.axis('off')
        plt.title(f"预测结果：{pred_cls}\n置信度：{conf:.2f}%")
        out_path = f"./prediction_{pred_cls}.png"
        plt.savefig(out_path, dpi=150, bbox_inches='tight')
        plt.close()
        print(f"预测结果可视化已保存：{out_path}（真实类别：{class_names[sample_label]}）")
    except Exception as e:
        print(f"可视化预测失败（不影响模型）：{e}")


# ---------------- 主函数 ----------------
def main():
    if not os.path.isdir(DATA_DIR):
        print(f"未找到划分后的数据集目录：{DATA_DIR}")
        print("请先运行 python 2.split_data.py")
        return

    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f"使用计算设备：{device}")

    train_root = os.path.join(DATA_DIR, 'train')
    test_root = os.path.join(DATA_DIR, 'test')

    train_samples, class_names = build_dataset(train_root)
    test_samples, test_class_names = build_dataset(test_root)
    if class_names != test_class_names:
        print("训练集与测试集的类别不一致，请重新运行 2.split_data.py")
        return
    if not train_samples or not test_samples:
        print("数据集为空，请检查图片是否已下载")
        return

    num_classes = len(class_names)
    print(f"类别（{num_classes} 个）：{class_names}")
    print(f"训练样本：{len(train_samples)} 张 | 测试样本：{len(test_samples)} 张")

    train_transform = transforms.Compose([
        transforms.Resize((IMG_SIZE, IMG_SIZE)),
        transforms.RandomRotation(20),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomResizedCrop(IMG_SIZE, scale=(0.8, 1.0)),
        transforms.ToTensor(),
        transforms.Normalize(mean=MEAN, std=STD),
    ])
    test_transform = transforms.Compose([
        transforms.Resize((IMG_SIZE, IMG_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(mean=MEAN, std=STD),
    ])

    train_loader = DataLoader(
        HardwareDataset(train_samples, train_transform),
        batch_size=BATCH_SIZE, shuffle=True, num_workers=0   # Windows 下必须为 0
    )
    test_loader = DataLoader(
        HardwareDataset(test_samples, test_transform),
        batch_size=BATCH_SIZE, shuffle=False, num_workers=0
    )

    model = HardwareCNN(num_classes=num_classes).to(device)
    print("模型结构：")
    print(model)

    criterion = nn.CrossEntropyLoss(label_smoothing=0.1)   # 网络数据有噪声，标签平滑更稳
    optimizer = optim.Adam(model.parameters(), lr=LR)
    # 学习率衰减：每 15 个 epoch 减半，后期收敛更稳
    scheduler = optim.lr_scheduler.StepLR(optimizer, step_size=15, gamma=0.5)

    history = {'train_loss': [], 'train_acc': [], 'test_loss': [], 'test_acc': []}
    best_acc = 0.0
    best_state = copy.deepcopy(model.state_dict())
    os.makedirs(MODEL_DIR, exist_ok=True)

    print("开始训练模型...")
    for epoch in range(EPOCHS):
        train_loss, train_acc = run_epoch(model, train_loader, criterion, device, optimizer)
        test_loss, test_acc = run_epoch(model, test_loader, criterion, device)
        scheduler.step()

        history['train_loss'].append(train_loss)
        history['train_acc'].append(train_acc)
        history['test_loss'].append(test_loss)
        history['test_acc'].append(test_acc)

        print(f"Epoch {epoch + 1}/{EPOCHS} 总结（lr={optimizer.param_groups[0]['lr']:.6f}）：")
        print(f"训练损失: {train_loss:.4f} | 训练准确率: {train_acc:.4f}")
        print(f"测试损失: {test_loss:.4f} | 测试准确率: {test_acc:.4f}")

        if test_acc > best_acc:
            best_acc = test_acc
            best_state = copy.deepcopy(model.state_dict())
            print(f"  ★ 测试准确率创新高，记录最优权重（{best_acc:.4f}）")

    # 保存训练曲线（失败不影响模型）
    try:
        plot_history(history, HISTORY_PATH)
    except Exception as e:
        print(f"训练曲线绘制失败：{e}")
        print("Epoch | TrainLoss | TrainAcc | TestLoss | TestAcc")
        for i in range(EPOCHS):
            print(f"{i + 1:5d} | {history['train_loss'][i]:9.4f} | "
                  f"{history['train_acc'][i]:8.4f} | {history['test_loss'][i]:8.4f} | "
                  f"{history['test_acc'][i]:7.4f}")

    # 用测试集表现最好的权重做最终评估并保存
    model.load_state_dict(best_state)
    final_loss, final_acc = run_epoch(model, test_loader, criterion, device)
    correct = int(round(final_acc * len(test_samples)))
    print(f"测试集最终准确率：{final_acc:.4f} ({correct}/{len(test_samples)})")
    print(f"训练过程中最高测试准确率：{best_acc:.4f}")

    torch.save({
        'model_state_dict': model.state_dict(),
        'optimizer_state_dict': optimizer.state_dict(),
        'class_names': class_names,        # ★ 推理时必须使用同一顺序
        'final_accuracy': final_acc,
        'best_accuracy': max(best_acc, final_acc),
        'epochs': EPOCHS,
        'img_size': IMG_SIZE,
        'history': history,
        'saved_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }, MODEL_PATH)
    print(f"模型已保存为：{os.path.abspath(MODEL_PATH)}")

    visualize_prediction(model, device, class_names, test_root)


if __name__ == '__main__':
    main()