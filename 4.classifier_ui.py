# -*- coding: utf-8 -*-
"""
④ 电脑硬件图像识别 GUI（Tkinter）

功能：
    - 选择本地图片
    - 打开 / 关闭摄像头（实时预览）
    - 识别并显示：物品名称 + 置信度

模型：./models/hardware_classification_model.pth

运行方式（必须在 hardware_recognition 目录下）：
    python 4.classifier_ui.py
"""

import json
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np
import torch
from PIL import Image, ImageTk

# 模型结构与预处理定义在 hw_common.py 里，保证训练 / 评估 / 界面完全一致
from hw_common import Preprocess, build_student_by_arch, load_image

MODEL_PATH = './models/hardware_classification_model.pth'
REGISTRY_PATH = './models/model_registry.json'
FALLBACK_CLASSES = ['CPU', 'GPU', '内存条', '水冷', '风冷']

DISPLAY_W, DISPLAY_H = 640, 360
CAMERA_W, CAMERA_H = 640, 360


def available_models():
    """读取模型注册表，返回可选模型（文件存在且已启用）。

    注册表由 Web 端「模型管理」维护；没有注册表时退化为原部署模型，
    保持旧使用方式完全不变。
    """
    entries = []
    if os.path.exists(REGISTRY_PATH):
        try:
            with open(REGISTRY_PATH, 'r', encoding='utf-8-sig') as fh:
                data = json.load(fh)
            deployed = data.get('deployed_key')
            for item in data.get('models', []):
                path = item.get('path') or ''
                if not os.path.isabs(path):
                    path = os.path.join('.', path)
                if not item.get('enabled', True) or not os.path.exists(path):
                    continue
                entries.append({
                    'key': item.get('key'),
                    'name': item.get('name') or item.get('key'),
                    'path': path,
                    'deployed': item.get('key') == deployed,
                })
        except Exception as exc:
            print(f'读取模型注册表失败（回退默认模型）：{exc}')
    if not entries:
        entries = [{'key': 'deployed', 'name': '部署模型', 'path': MODEL_PATH,
                    'deployed': True}]
    return entries


def load_model(path=MODEL_PATH):
    """加载指定 checkpoint；模型缺失时只警告，界面仍可运行

    checkpoint 里有 img_size / preprocess 元信息，界面按训练时的尺寸和预处理走，
    不再硬编码 128（兼容旧 checkpoint：没有这些字段时按 128 + Resize 挤压处理）。
    """
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    if not os.path.exists(path):
        return None, device, FALLBACK_CLASSES, Preprocess(128, 'squash')

    try:
        checkpoint = torch.load(path, map_location=device,
                                weights_only=False)   # 本地训练产物，含类别名等元信息
        class_names = checkpoint.get('class_names', FALLBACK_CLASSES)
        pre = Preprocess.from_checkpoint(checkpoint)
        arch = checkpoint.get('arch', 'HardwareCNN')
        model = build_student_by_arch(arch, len(class_names), pre.img_size,
                                      pretrained=False)
        model.load_state_dict(checkpoint['model_state_dict'])
        model.to(device)
        model.eval()
        print(f"模型结构：{arch} | 文件：{path}")
        return model, device, class_names, pre
    except Exception as e:
        print(f"模型加载失败：{e}")
        return None, device, FALLBACK_CLASSES, Preprocess(128, 'squash')


def open_camera(index=0, width=CAMERA_W, height=CAMERA_H, warmup_reads=5):
    """打开摄像头：DSHOW 优先，失败再试 MSMF；预热丢掉无效首帧"""
    for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF):
        cap = cv2.VideoCapture(index, backend)
        if not cap.isOpened():
            cap.release()
            continue
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        for _ in range(warmup_reads):
            ret, _ = cap.read()
            if ret:
                return cap
            time.sleep(0.1)
        cap.release()
    return None


class HardwareRecognizerApp:
    def __init__(self, root):
        self.root = root
        self.root.title('电脑硬件图像识别系统')
        self.root.geometry('740x700')
        self.root.resizable(False, False)

        self.model_entries = available_models()
        self.model_entry = next((item for item in self.model_entries
                                 if item.get('deployed')), self.model_entries[0])
        self.model, self.device, self.class_names, self.pre = load_model(
            self.model_entry['path'])
        if self.model is None:
            messagebox.showwarning('提示',
                                   f'未找到模型文件：{self.model_entry["path"]}\n'
                                   '界面仍可打开，但无法进行识别。\n'
                                   '请先运行 python 7.train_teacher.py 与 8.distill_student.py')
        else:
            print(f"模型加载成功：{self.model_entry['name']}，类别：{self.class_names}，"
                  f"输入尺寸：{self.pre.img_size}px，预处理：{self.pre.mode}")

        # 预处理与训练 / 评估脚本共用同一套定义（hw_common.build_eval_transform）
        self.transform = self.pre.transform

        # 摄像头状态
        self.cap = None
        self.is_camera_open = False
        self.camera_failed = False         # 子线程只置标志，主线程负责复位界面
        self.current_frame = None          # 原始 BGR 帧，用于识别
        self.frame_queue = queue.Queue(maxsize=1)
        self.camera_thread = None

        # 当前数据源：'image' / 'camera' / None
        self.source_mode = None
        self.current_image = None          # PIL RGB 图片

        self._build_ui()

    # ---------------- 界面 ----------------
    def _build_ui(self):
        title = tk.Label(self.root, text='电脑硬件图像识别系统',
                         font=('Microsoft YaHei', 20, 'bold'))
        title.pack(pady=12)

        # 模型选择（新增）：读取 Web 端「模型管理」维护的注册表
        model_frame = tk.Frame(self.root)
        model_frame.pack(pady=(0, 6))
        tk.Label(model_frame, text='识别模型：',
                 font=('Microsoft YaHei', 11)).pack(side=tk.LEFT)
        self.model_combo = ttk.Combobox(
            model_frame, state='readonly', width=46,
            values=[self._entry_label(item) for item in self.model_entries])
        self.model_combo.current(self.model_entries.index(self.model_entry))
        self.model_combo.pack(side=tk.LEFT, padx=6)
        self.model_combo.bind('<<ComboboxSelected>>', self.on_model_selected)
        tk.Button(model_frame, text='重载模型列表', command=self.reload_model,
                  font=('Microsoft YaHei', 10)).pack(side=tk.LEFT, padx=4)

        self.image_frame = tk.Frame(self.root, width=DISPLAY_W, height=DISPLAY_H,
                                    bg='#f0f0f0', relief=tk.GROOVE, borderwidth=2)
        self.image_frame.pack(pady=5)
        self.image_frame.pack_propagate(False)   # 固定显示区域大小

        self.image_label = tk.Label(self.image_frame,
                                    text='请选择图片或打开摄像头',
                                    font=('Microsoft YaHei', 14),
                                    bg='#f0f0f0', fg='#888888')
        self.image_label.pack(expand=True, fill=tk.BOTH)

        # 按钮区
        btn_frame = tk.Frame(self.root)
        btn_frame.pack(pady=12)

        def make_btn(text, command, width=14):
            return tk.Button(btn_frame, text=text, command=command,
                             font=('Microsoft YaHei', 12), width=width, height=1)

        make_btn('选择图片', self.choose_image).pack(side=tk.LEFT, padx=6)
        make_btn('打开摄像头', self.open_camera).pack(side=tk.LEFT, padx=6)
        make_btn('关闭摄像头', self.close_camera).pack(side=tk.LEFT, padx=6)
        make_btn('开始识别', self.predict, width=12).pack(side=tk.LEFT, padx=6)

        # 结果显示区
        result_frame = tk.Frame(self.root, relief=tk.GROOVE, borderwidth=2,
                                bg='#ffffff', width=640, height=110)
        result_frame.pack(pady=10)
        result_frame.pack_propagate(False)

        self.name_label = tk.Label(result_frame, text='识别结果：--',
                                   font=('Microsoft YaHei', 18, 'bold'),
                                   bg='#ffffff', fg='#1a5fb4')
        self.name_label.pack(pady=(14, 4))

        self.conf_label = tk.Label(result_frame, text='置信度：--',
                                   font=('Microsoft YaHei', 14),
                                   bg='#ffffff', fg='#333333')
        self.conf_label.pack()

        self.status_label = tk.Label(self.root, text='就绪',
                                     font=('Microsoft YaHei', 10), fg='#666666')
        self.status_label.pack(side=tk.BOTTOM, pady=4)

        self.root.protocol('WM_DELETE_WINDOW', self.on_close)

    def _entry_label(self, entry):
        return f"{entry['name']}（{entry['key']}）"

    def on_model_selected(self, event=None):
        index = self.model_combo.current()
        if index < 0:
            return
        self._switch_model(self.model_entries[index])

    def _switch_model(self, entry):
        model, device, class_names, pre = load_model(entry['path'])
        if model is None:
            messagebox.showerror(
                '模型加载失败',
                f'无法加载模型文件：\n{entry["path"]}\n\n'
                '请确认文件存在且与当前模型架构匹配。')
            self.model_combo.current(self.model_entries.index(self.model_entry))
            return
        self.model_entry = entry
        self.model, self.device = model, device
        self.class_names, self.pre = class_names, pre
        self.transform = pre.transform
        self.status_label.config(
            text=f"已切换模型：{entry['name']} · {pre.img_size}px · {pre.mode}")
        print(f"已切换模型：{entry['name']}（{entry['key']}）"
              f" | 输入 {pre.img_size}px | 预处理 {pre.mode}")

    def reload_model(self):
        current_key = self.model_entry['key']
        self.model_entries = available_models()
        self.model_combo['values'] = [self._entry_label(item)
                                      for item in self.model_entries]
        index = next((i for i, item in enumerate(self.model_entries)
                      if item['key'] == current_key), 0)
        self.model_combo.current(index)
        self._switch_model(self.model_entries[index])

    def _show_pil_image(self, image):
        """在显示区展示 PIL 图片（必须持有 PhotoImage 引用）"""
        display = image.copy()
        display.thumbnail((DISPLAY_W - 10, DISPLAY_H - 10))
        photo = ImageTk.PhotoImage(display)
        self.image_label.config(image=photo, text='')
        self.image_label.photo = photo      # ★ 防止被垃圾回收导致空白

    # ---------------- 本地图片 ----------------
    def choose_image(self):
        path = filedialog.askopenfilename(
            title='选择硬件图片',
            filetypes=[('图片文件', '*.jpg *.jpeg *.png *.bmp'),
                       ('所有文件', '*.*')]
        )
        if not path:
            return
        try:
            image = load_image(path)      # 与训练一致：按 EXIF 摆正 + 转 RGB
        except Exception as e:
            messagebox.showerror('错误', f'无法读取该图片：\n{e}')
            return

        self.current_image = image
        self.source_mode = 'image'
        self._show_pil_image(image)
        self.status_label.config(text=f'已选择图片：{os.path.basename(path)}')

    # ---------------- 摄像头 ----------------
    def open_camera(self):
        if self.is_camera_open:
            return
        self.status_label.config(text='正在打开摄像头...')
        self.root.update_idletasks()

        cap = open_camera()
        if cap is None:
            messagebox.showerror(
                '错误',
                '打开摄像头失败！\n\n'
                '排查顺序：\n'
                '1. 关闭其他占用摄像头的程序\n'
                '2. 检查 Windows 相机隐私权限\n'
                '3. 尝试其他摄像头索引（0 / 1）\n'
                '4. 更新摄像头驱动'
            )
            self.status_label.config(text='摄像头打开失败')
            return

        self.cap = cap
        self.is_camera_open = True
        self.camera_failed = False
        self.source_mode = 'camera'
        while not self.frame_queue.empty():     # 清空旧帧
            try:
                self.frame_queue.get_nowait()
            except queue.Empty:
                break

        self.camera_thread = threading.Thread(target=self._camera_read_loop, daemon=True)
        self.camera_thread.start()
        self.status_label.config(text='摄像头已打开，点击「开始识别」拍照识别')
        self._update_camera_display()

    def _camera_read_loop(self):
        """子线程：只读帧放入队列，不操作任何 Tk 控件"""
        while self.is_camera_open and self.cap is not None:
            try:
                ret, frame = self.cap.read()
            except Exception:
                ret, frame = False, None

            if not ret:
                # 读帧失败：只置标志 + 释放设备，由主线程的定时器复位界面
                self.camera_failed = True
                self.is_camera_open = False
                cap, self.cap = self.cap, None
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
                break

            self.current_frame = frame          # 原图用于识别
            small = cv2.resize(frame, (CAMERA_W, CAMERA_H))
            try:
                self.frame_queue.put_nowait(small)
            except queue.Full:                  # 丢旧帧，保证实时性
                try:
                    self.frame_queue.get_nowait()
                    self.frame_queue.put_nowait(small)
                except queue.Empty:
                    pass

    def _update_camera_display(self):
        """主线程：定时取帧并刷新界面"""
        if self.camera_failed:
            self._on_camera_lost()
            return
        if not self.is_camera_open:
            return
        try:
            frame = self.frame_queue.get_nowait()
            img_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)   # ★ BGR → RGB
            photo = ImageTk.PhotoImage(image=Image.fromarray(img_rgb))
            self.image_label.config(image=photo, text='')
            self.image_label.photo = photo
        except queue.Empty:
            pass
        self.root.after(30, self._update_camera_display)        # 约 33 FPS

    def _on_camera_lost(self):
        self.camera_failed = False
        self.cap = None
        self.is_camera_open = False
        self.current_frame = None
        if self.source_mode == 'camera':
            self.source_mode = None
        self.image_label.config(image='', text='摄像头已断开')
        self.status_label.config(text='摄像头读取失败，已自动关闭')

    def close_camera(self):
        if not self.is_camera_open and self.cap is None:
            return
        self.is_camera_open = False
        self.camera_failed = False
        cap, self.cap = self.cap, None
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
        self.current_frame = None
        if self.source_mode == 'camera':
            self.source_mode = None
        self.image_label.config(image='', text='摄像头已关闭')
        self.status_label.config(text='摄像头已关闭')

    # ---------------- 识别 ----------------
    def predict(self):
        if self.model is None:
            messagebox.showwarning('提示', '模型未加载，无法识别。\n'
                                           '请先运行 python 7.train_teacher.py --mode train\n'
                                           '再运行 python 8.distill_student.py --mode kd --deploy')
            return

        image = None
        if self.source_mode == 'camera' and self.current_frame is not None:
            img_rgb = cv2.cvtColor(self.current_frame, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(img_rgb)
        elif self.current_image is not None:
            image = self.current_image
        else:
            messagebox.showwarning('提示', '请先选择本地图片或打开摄像头！')
            return

        try:
            tensor = self.transform(image).unsqueeze(0).to(self.device)
            with torch.no_grad():
                outputs = self.model(tensor)
                prob = torch.softmax(outputs, dim=1)
                confidence, pred_idx = torch.max(prob, 1)

            name = self.class_names[pred_idx.item()]
            conf = confidence.item() * 100

            self.name_label.config(text=f'识别结果：{name}')
            self.conf_label.config(text=f'置信度：{conf:.2f}%')
            self.status_label.config(text='识别完成')
            print(f"识别结果：{name} | 置信度：{conf:.2f}%")
        except Exception as e:
            messagebox.showerror('错误', f'识别失败：\n{e}')

    # ---------------- 退出 ----------------
    def on_close(self):
        self.is_camera_open = False
        if self.cap is not None:
            try:
                self.cap.release()      # ★ 必须释放，否则下次打不开
            except Exception:
                pass
            self.cap = None
        self.root.destroy()


def main():
    root = tk.Tk()
    app = HardwareRecognizerApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()