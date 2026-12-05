# -*- coding: utf-8 -*-
"""视觉推理服务：复用 hw_common 的模型与预处理，提供分类、区域提议、对比。

说明：
    - 部署模型是一个 5 类分类器，不是训练过的检测头；
    - 界面上的 Bounding Box 来自「真实分类 + OpenCV 启发式区域提议」，
      每一个框的类别与置信度都是对框内裁剪图重新推理得到的真实结果；
    - OCR 引擎未部署，ocr 模式只返回文本行候选区域，不伪造文字内容。
"""

import io
import json
import os
import sys
import threading
import time
import uuid
from collections import Counter
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
from PIL import Image, ImageOps

from . import config, model_registry as mr
from .utils import clamp, format_bytes, utcnow_iso

if str(config.ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(config.ROOT_DIR))

try:  # 复用项目根目录的共享定义，保证与训练 / 评估 / Tkinter 同口径
    import hw_common as hw
except Exception as exc:  # pragma: no cover - 环境缺失时给出可读错误
    hw = None
    _HW_IMPORT_ERROR = exc
else:
    _HW_IMPORT_ERROR = None

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None


MODE_LABELS = {
    'detect': 'OBJECT DETECTION // 目标检测',
    'ocr': 'TEXT OCR // 文字提取',
    'segment': 'CONTOUR SEGMENTATION // 轮廓分割',
    'compare': 'MODEL COMPARISON // 模型对比',
}

FALLBACK_METRICS = {
    'student_kd_mnv3': {'accuracy': 0.875, 'macro_f1': 0.876, 'latency_ms': 4.3},
    'student_ce_mnv3': {'accuracy': 0.8611, 'macro_f1': 0.866, 'latency_ms': 4.3},
    'teacher_resnet18': {'accuracy': 0.8542, 'macro_f1': 0.861, 'latency_ms': 7.2},
    'student_ce128': {'accuracy': 0.6042, 'macro_f1': 0.609, 'latency_ms': 1.3},
    'student_kd128': {'accuracy': 0.5625, 'macro_f1': 0.554, 'latency_ms': 1.3},
    'student_basic_cnn': {'accuracy': None, 'macro_f1': None, 'latency_ms': None},
    'student_distill_mnv3': {'accuracy': None, 'macro_f1': None, 'latency_ms': None},
    'alexnet_hardware': {'accuracy': None, 'macro_f1': None, 'latency_ms': None},
}


# ---------------------------------------------------------------- 图像输入
class ImagePayload:
    def __init__(self, image: Image.Image, meta: dict):
        self.image = image
        self.meta = meta


def _human_bytes(size: int) -> str:
    return format_bytes(size)


def read_image(raw: bytes, filename: str = '') -> ImagePayload:
    """字节流 -> RGB PIL 图 + 元信息；超限抛 ValueError。"""
    if not raw:
        raise ValueError('空文件：请选择一张图片')
    if len(raw) > config.MAX_UPLOAD_BYTES:
        raise ValueError(f'文件过大（{format_bytes(len(raw))}），上限 16 MB')
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception as exc:
        raise ValueError(f'无法解析图片：{exc}') from exc

    fmt = (img.format or '').upper()
    original_size = img.size
    img = ImageOps.exif_transpose(img).convert('RGB')
    if max(img.size) > config.MAX_IMAGE_SIDE:
        img.thumbnail((config.MAX_IMAGE_SIDE, config.MAX_IMAGE_SIDE),
                      Image.LANCZOS)
    meta = {
        'filename': filename or 'upload',
        'width': img.size[0],
        'height': img.size[1],
        'original_width': original_size[0],
        'original_height': original_size[1],
        'format': fmt or 'UNKNOWN',
        'size_bytes': len(raw),
        'size_human': _human_bytes(len(raw)),
        'downscaled': img.size != original_size,
    }
    return ImagePayload(img, meta)


def open_image_path(path) -> ImagePayload:
    path = str(path)
    with open(path, 'rb') as fh:
        raw = fh.read()
    payload = read_image(raw, os.path.basename(path))
    return payload


# ---------------------------------------------------------------- 模型注册表
class _Model:
    def __init__(self, spec: dict, model, class_names: List[str], pre, ckpt: dict,
                 params: int):
        self.key = spec['key']
        self.label = spec.get('label') or spec['key']
        self.name = spec.get('name') or self.label
        self.family = spec.get('family') or 'custom'
        self.note = spec.get('note') or ''
        self.path = str(spec['path'])
        self.model = model
        self.class_names = class_names
        self.pre = pre
        self.ckpt = ckpt
        self.params = params
        self.arch = ckpt.get('arch', spec.get('arch') or 'HardwareCNN')
        self.img_size = int(pre.img_size)
        self.preprocess = pre.to_dict()


class ModelRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._cache: Dict[str, _Model] = {}
        self._metrics = self._read_metrics()
        if torch is not None:
            torch.set_num_threads(max(1, min(6, os.cpu_count() or 4)))

    # --- 指标 ---
    @staticmethod
    def _read_metrics() -> dict:
        out = {}
        for path in (config.METRICS_PATH, config.THREE_MODEL_METRICS_PATH,
                     config.RESNET50_METRICS_PATH):
            try:
                with open(path, 'r', encoding='utf-8-sig') as fh:
                    data = json.load(fh)
            except Exception:
                continue
            for row in data.get('results', []):
                out[row.get('key', '')] = {
                    'accuracy': row.get('accuracy'),
                    'macro_f1': row.get('macro_f1'),
                    'ece': row.get('ece'),
                    'latency_ms': row.get('latency_ms'),
                    'params': row.get('params'),
                    'img_size': row.get('img_size'),
                    'test_size': row.get('test_size'),
                }
        return out

    def reload_metrics(self) -> None:
        self._metrics = self._read_metrics()

    def metric_for(self, key: str) -> dict:
        base = dict(FALLBACK_METRICS.get(key, {}))
        base.update({k: v for k, v in self._metrics.get(key, {}).items()
                     if v is not None})
        return base

    # --- 加载 ---
    def _load(self, spec: dict) -> _Model:
        if _HW_IMPORT_ERROR is not None:
            raise RuntimeError(f'无法导入 hw_common：{_HW_IMPORT_ERROR}')
        path = str(spec['path'])
        if not os.path.exists(path):
            raise FileNotFoundError(f'模型文件不存在：{path}')
        ckpt = torch.load(path, map_location='cpu', weights_only=False)
        class_names = ckpt.get('class_names') or config.CLASS_NAMES
        arch = ckpt.get('arch', spec.get('arch') or 'HardwareCNN')
        img_size = int(ckpt.get('img_size', spec.get('img_size') or 128))
        if arch == 'resnet18':
            model = hw.build_teacher(len(class_names), pretrained=False)
        else:
            model = hw.build_student_by_arch(arch, len(class_names), img_size,
                                             pretrained=False)
        model.load_state_dict(ckpt['model_state_dict'])
        model.to('cpu').eval()
        pre = hw.Preprocess.from_checkpoint(ckpt)
        n_params = int(sum(p.numel() for p in model.parameters()))
        return _Model(spec, model, class_names, pre, ckpt, n_params)

    def get(self, key: str) -> _Model:
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                return cached
            spec = mr.get_spec(key)
            loaded = self._load(spec)
            self._cache[key] = loaded
            return loaded

    def model_for(self, key: Optional[str] = None) -> _Model:
        """按 key 取模型；key 为空时用当前部署模型。"""
        return self.get(key) if key else self.deployed()

    def deployed_key(self) -> str:
        key = mr.deployed_key()
        try:
            spec = mr.get_spec(key)
        except KeyError:
            key = 'student_kd_mnv3'
            spec = mr.get_spec(key)
        if not os.path.exists(str(spec['path'])):
            # 部署文件被移除时回退到原部署模型，避免整个系统不可用
            key = 'student_kd_mnv3'
        return key

    def deployed(self) -> _Model:
        return self.get(self.deployed_key())

    def available_specs(self) -> List[dict]:
        return [dict(s, exists=os.path.exists(str(s['path'])))
                for s in mr.specs()]

    def enabled_specs(self) -> List[dict]:
        return [dict(s, exists=os.path.exists(str(s['path'])))
                for s in mr.specs(enabled_only=True)]

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
        self.reload_metrics()

    # --- 元信息 ---
    def meta_for(self, m: _Model) -> dict:
        metric = self.metric_for(m.key)
        return {
            'key': m.key,
            'name': m.name,
            'label': m.label,
            'family': m.family,
            'note': m.note,
            'arch': m.arch,
            'img_size': m.img_size,
            'preprocess': m.preprocess,
            'class_names': m.class_names,
            'params': m.params,
            'params_human': f'{m.params / 1e6:.2f}M',
            'accuracy': metric.get('accuracy'),
            'macro_f1': metric.get('macro_f1'),
            'ece': metric.get('ece'),
            'latency_ms': metric.get('latency_ms'),
            'device': 'cpu',
            'torch': torch.__version__,
            'status': 'ready',
            'file': os.path.basename(m.path),
            'framework': f'PyTorch {torch.__version__} / CPU',
            'deployed': m.key == self.deployed_key(),
        }

    def deployed_meta(self) -> dict:
        key = self.deployed_key()
        try:
            m = self.get(key)
        except Exception as exc:
            spec = next((s for s in mr.specs() if s['key'] == key), None) or {}
            metric = self.metric_for(key)
            return {
                'key': key,
                'name': spec.get('name') or 'DELIVERED MODEL',
                'label': spec.get('label') or key,
                'family': spec.get('family') or 'custom',
                'note': spec.get('note') or '',
                'arch': spec.get('arch') or 'mobilenet_v3_small',
                'img_size': spec.get('img_size') or 224,
                'class_names': config.CLASS_NAMES,
                'params': 0,
                'params_human': 'n/a',
                'accuracy': metric.get('accuracy'),
                'macro_f1': metric.get('macro_f1'),
                'ece': metric.get('ece'),
                'latency_ms': metric.get('latency_ms'),
                'device': 'cpu',
                'status': 'unavailable',
                'error': str(exc),
                'file': os.path.basename(str(spec.get('path') or '')),
                'deployed': True,
            }
        return self.meta_for(m)

    # --- 推理 ---
    def classify(self, model: _Model, image: Image.Image) -> Tuple[List[dict], float]:
        started = time.perf_counter()
        tensor = model.pre.transform(image).unsqueeze(0)
        with self._infer_lock, torch.inference_mode():
            logits = model.model(tensor)
            probs = torch.softmax(logits, dim=1)[0].tolist()
        latency = (time.perf_counter() - started) * 1000
        rows = [
            {
                'class': name,
                'label': config.CLASS_LABELS.get(name, name),
                'prob': round(float(p), 6),
                'confidence_pct': round(float(p) * 100, 2),
            }
            for name, p in zip(model.class_names, probs)
        ]
        rows.sort(key=lambda r: r['prob'], reverse=True)
        return rows, round(latency, 2)


registry = ModelRegistry()


# ---------------------------------------------------------------- 区域提议
def _analysis_bgr(image: Image.Image, max_side: int = 720):
    bgr = np.array(image)[:, :, ::-1].copy()
    h, w = bgr.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    if scale < 1.0:
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)),
                         interpolation=cv2.INTER_AREA)
    return bgr, scale


def _scale_box(box, inv_scale, width, height, margin: int = 4):
    x, y, w, h = box
    x1 = int(max(0, (x - margin) * inv_scale))
    y1 = int(max(0, (y - margin) * inv_scale))
    x2 = int(min(width, (x + w + margin) * inv_scale))
    y2 = int(min(height, (y + h + margin) * inv_scale))
    return [x1, y1, x2, y2]


def propose_regions(image: Image.Image, max_regions: int = 3) -> List[dict]:
    """梯度形态学 + 轮廓，返回候选框（原图坐标系）。"""
    if cv2 is None:
        return [_center_region(image)]
    bgr, scale = _analysis_bgr(image)
    inv = 1.0 / scale
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    kernel = np.ones((5, 5), np.uint8)
    grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, kernel)
    _, thresh = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE,
                              np.ones((11, 11), np.uint8), iterations=3)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    h, w = bgr.shape[:2]
    frame_area = float(h * w)
    candidates = []
    for contour in contours:
        x, y, cw, ch = cv2.boundingRect(contour)
        area_ratio = (cw * ch) / frame_area
        if area_ratio < 0.03 or area_ratio > 0.92:
            continue
        bbox = _scale_box((x, y, cw, ch), inv, image.size[0], image.size[1])
        bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if bw < 24 or bh < 24:
            continue
        candidates.append({
            'bbox': bbox,
            'area_ratio': round((bw * bh) / float(image.size[0] * image.size[1]), 4),
        })
    candidates.sort(key=lambda c: c['area_ratio'], reverse=True)
    # 去掉几乎重复的框
    picked: List[dict] = []
    for cand in candidates:
        if any(_iou(cand['bbox'], p['bbox']) > 0.72 for p in picked):
            continue
        picked.append(cand)
        if len(picked) >= max_regions:
            break
    return picked or [_center_region(image)]


def _center_region(image: Image.Image) -> dict:
    w, h = image.size
    x1, y1 = int(w * 0.14), int(h * 0.14)
    x2, y2 = int(w * 0.86), int(h * 0.86)
    return {'bbox': [x1, y1, x2, y2],
            'area_ratio': round(((x2 - x1) * (y2 - y1)) / float(w * h), 4)}


def _iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    if inter <= 0:
        return 0.0
    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    return inter / float(area_a + area_b - inter)


def _crop(image: Image.Image, bbox) -> Image.Image:
    x1, y1, x2, y2 = [int(v) for v in bbox]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(image.size[0], max(x2, x1 + 2)), min(image.size[1], max(y2, y1 + 2))
    return image.crop((x1, y1, x2, y2))


# ---------------------------------------------------------------- 各模式
def _base_payload(payload: ImagePayload, mode: str, source: str,
                  model_meta: dict) -> dict:
    return {
        'request_id': uuid.uuid4().hex[:12],
        'mode': mode,
        'mode_label': MODE_LABELS.get(mode, mode.upper()),
        'source': source,
        'filename': payload.meta.get('filename'),
        'image': payload.meta,
        'model': model_meta,
        'engine': f'ENGINE v{config.APP_VERSION}',
        'generated_at': utcnow_iso(),
        'threshold_default': 0.75,
        'class_names': model_meta.get('class_names', config.CLASS_NAMES),
    }


def predict_detect(payload: ImagePayload, source: str = 'upload',
                   model_key: Optional[str] = None) -> dict:
    model = registry.model_for(model_key)
    meta = registry.meta_for(model)
    total_started = time.perf_counter()

    distribution, full_latency = registry.classify(model, payload.image)
    primary = distribution[0]

    detections = []
    for idx, region in enumerate(propose_regions(payload.image, 3), start=1):
        crop = _crop(payload.image, region['bbox'])
        crop_dist, crop_latency = registry.classify(model, crop)
        top = crop_dist[0]
        detections.append({
            'id': f'OBJECT_{idx:02d}',
            'class': top['class'],
            'label': top['label'],
            'confidence': top['prob'],
            'confidence_pct': top['confidence_pct'],
            'bbox': region['bbox'],
            'area_ratio': region['area_ratio'],
            'latency_ms': crop_latency,
            'source': 'region-crop',
            'status': 'MATCH' if top['prob'] >= 0.75 else 'REVIEW',
        })

    # 保证主结果一定出现在框列表里：若无同类别框，用最大区域 + 整图推理结果
    if not any(d['class'] == primary['class'] for d in detections) or not detections:
        region = max(detections, key=lambda d: d['area_ratio']) if detections \
            else _center_region(payload.image)
        bbox = region.get('bbox') if isinstance(region, dict) and 'bbox' in region \
            else _center_region(payload.image)['bbox']
        detections.insert(0, {
            'id': 'OBJECT_00',
            'class': primary['class'],
            'label': primary['label'],
            'confidence': primary['prob'],
            'confidence_pct': primary['confidence_pct'],
            'bbox': bbox,
            'area_ratio': region.get('area_ratio', 0.5),
            'latency_ms': full_latency,
            'source': 'full-frame',
            'status': 'MATCH' if primary['prob'] >= 0.75 else 'REVIEW',
        })

    detections.sort(key=lambda d: d['confidence'], reverse=True)
    detections = detections[:3]
    for idx, det in enumerate(detections, start=1):
        det['id'] = f'OBJECT_{idx:02d}'

    total_latency = (time.perf_counter() - total_started) * 1000
    out = _base_payload(payload, 'detect', source, meta)
    out.update({
        'primary': {
            'class': primary['class'],
            'label': primary['label'],
            'confidence': primary['prob'],
            'confidence_pct': primary['confidence_pct'],
            'status': 'MATCH' if primary['prob'] >= 0.75 else 'REVIEW',
        },
        'distribution': distribution,
        'detections': detections,
        'latency_ms': round(total_latency, 2),
        'inference_ms': full_latency,
        'regions_proposed': len(detections),
        'notes': [
            '分类器输出 + OpenCV 梯度形态学区域提议；框内类别/置信度为裁剪重推理真实结果。',
            '部署模型 ECE≈0.139，置信度偏乐观，低置信样本请人工复核。',
        ],
    })
    return out


def predict_segment(payload: ImagePayload, source: str = 'upload',
                    model_key: Optional[str] = None) -> dict:
    model_meta = registry.meta_for(registry.model_for(model_key))
    started = time.perf_counter()
    regions = []
    if cv2 is not None:
        image = payload.image
        bgr, scale = _analysis_bgr(image)
        inv = 1.0 / scale
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        _, thresh = cv2.threshold(blur, 0, 255,
                                  cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE,
                                  np.ones((5, 5), np.uint8), iterations=1)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN,
                                  np.ones((3, 3), np.uint8), iterations=1)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        h, w = bgr.shape[:2]
        frame_area = float(h * w)
        rows = []
        for contour in contours:
            area = cv2.contourArea(contour)
            ratio = area / frame_area
            if ratio < 0.004:
                continue
            x, y, cw, ch = cv2.boundingRect(contour)
            epsilon = 0.012 * cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, epsilon, True).reshape(-1, 2)
            points = [[int(px * inv), int(py * inv)] for px, py in approx][:48]
            if len(points) < 3:
                points = [[int(x * inv), int(y * inv)],
                          [int((x + cw) * inv), int(y * inv)],
                          [int((x + cw) * inv), int((y + ch) * inv)],
                          [int(x * inv), int((y + ch) * inv)]]
            rows.append({
                'bbox': _scale_box((x, y, cw, ch), inv, image.size[0], image.size[1], 2),
                'points': points,
                'area_ratio': round(ratio, 4),
                'vertices': int(len(approx)),
            })
        rows.sort(key=lambda r: r['area_ratio'], reverse=True)
        for idx, row in enumerate(rows[:8], start=1):
            regions.append({
                'id': f'REGION_{idx:02d}',
                'label': 'CONTOUR',
                'bbox': row['bbox'],
                'points': row['points'],
                'area_ratio': row['area_ratio'],
                'vertices': row['vertices'],
                'confidence': round(clamp(0.35 + row['area_ratio'] * 1.8, 0.05, 0.99), 2),
                'status': 'TRACE',
            })
    latency = (time.perf_counter() - started) * 1000
    out = _base_payload(payload, 'segment', source, model_meta)
    out.update({
        'primary': None,
        'distribution': [],
        'detections': regions,
        'regions': regions,
        'latency_ms': round(latency, 2),
        'inference_ms': round(latency, 2),
        'notes': [
            '轮廓分割：Otsu 阈值 + 形态学 + 多边形逼近，未经过语义分割网络训练。',
            '颜色越亮的区域面积占比越大，可用于快速圈定硬件主体。',
        ],
    })
    return out


def predict_ocr(payload: ImagePayload, source: str = 'upload',
                model_key: Optional[str] = None) -> dict:
    model_meta = registry.meta_for(registry.model_for(model_key))
    started = time.perf_counter()
    regions = []
    if cv2 is not None:
        image = payload.image
        bgr, scale = _analysis_bgr(image, 960)
        inv = 1.0 / scale
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        grad = cv2.Sobel(gray, cv2.CV_8U, 1, 0, ksize=3)
        _, thresh = cv2.threshold(grad, 0, 255,
                                  cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE,
                                  np.ones((3, 13), np.uint8), iterations=1)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN,
                                  np.ones((3, 3), np.uint8), iterations=1)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        h, w = bgr.shape[:2]
        rows = []
        for contour in contours:
            x, y, cw, ch = cv2.boundingRect(contour)
            if ch < 10 or cw < 30:
                continue
            aspect = cw / float(ch)
            if aspect < 1.6 or aspect > 26:
                continue
            if cw * ch < 0.0008 * w * h:
                continue
            # 文本行通常不会占据整帧：过滤掉大面积色块与整幅画面
            if ch > h * 0.35 or cw > w * 0.94 or cw * ch > 0.32 * w * h:
                continue
            bbox = _scale_box((x, y, cw, ch), inv, image.size[0], image.size[1], 3)
            patch = gray[max(0, y):y + ch, max(0, x):x + cw]
            ink = float((patch < 128).mean()) if patch.size else 0.0
            confidence = clamp(0.45 + min(ink, 0.35) * 1.2, 0.2, 0.97)
            rows.append({
                'bbox': bbox,
                'confidence': round(confidence, 2),
                'aspect': round(aspect, 2),
            })
        rows.sort(key=lambda r: (r['bbox'][1], r['bbox'][0]))
        for idx, row in enumerate(rows[:8], start=1):
            regions.append({
                'id': f'TEXT_{idx:02d}',
                'label': 'TEXT LINE',
                'bbox': row['bbox'],
                'confidence': row['confidence'],
                'confidence_pct': round(row['confidence'] * 100, 2),
                'aspect': row['aspect'],
                'status': 'CANDIDATE',
            })
    latency = (time.perf_counter() - started) * 1000
    out = _base_payload(payload, 'ocr', source, model_meta)
    out.update({
        'primary': None,
        'distribution': [],
        'detections': regions,
        'latency_ms': round(latency, 2),
        'inference_ms': round(latency, 2),
        'ocr_engine': {
            'deployed': False,
            'name': None,
            'message': '本机未部署 OCR 文字识别引擎，仅输出文本行候选区域；'
                       '接入 tesseract / easyocr 后可在此返回转录文本。',
        },
        'notes': [
            'ocr 模式只做文本行候选定位，未伪造任何文字识别结果。',
            '如需真实转录，请安装 tesseract 或 easyocr 并在后端 /api/predict 扩展。',
        ],
    })
    return out


def predict_compare(payload: ImagePayload, source: str = 'upload',
                    model_key: Optional[str] = None) -> dict:
    started_all = time.perf_counter()
    deployment = registry.deployed_key()
    rows = []
    for spec in registry.enabled_specs():
        if not os.path.exists(str(spec['path'])):
            rows.append({
                'key': spec['key'], 'label': spec['label'], 'name': spec.get('name'),
                'note': spec.get('note', ''), 'status': 'missing',
                'error': 'checkpoint 不存在',
            })
            continue
        try:
            model = registry.get(spec['key'])
            distribution, latency = registry.classify(model, payload.image)
            metric = registry.metric_for(spec['key'])
            top = distribution[0]
            rows.append({
                'key': spec['key'],
                'label': spec['label'],
                'name': spec.get('name') or spec['label'],
                'note': spec.get('note', ''),
                'family': spec.get('family'),
                'arch': model.arch,
                'img_size': model.img_size,
                'params': model.params,
                'params_human': f'{model.params / 1e6:.2f}M',
                'accuracy': metric.get('accuracy'),
                'macro_f1': metric.get('macro_f1'),
                'top1': top['class'],
                'top1_label': top['label'],
                'confidence': top['prob'],
                'confidence_pct': top['confidence_pct'],
                'latency_ms': latency,
                'top3': distribution[:3],
                'deployed': spec['key'] == deployment,
                'status': 'MATCH' if top['prob'] >= 0.75 else 'REVIEW',
            })
        except Exception as exc:
            rows.append({
                'key': spec['key'], 'label': spec['label'], 'name': spec.get('name'),
                'note': spec.get('note', ''), 'status': 'error', 'error': str(exc),
            })
    out = {
        'request_id': uuid.uuid4().hex[:12],
        'mode': 'compare',
        'mode_label': MODE_LABELS['compare'],
        'source': source,
        'filename': payload.meta.get('filename'),
        'image': payload.meta,
        'models': rows,
        'deployed_key': deployment,
        'consensus': _consensus(rows),
        'latency_ms': round((time.perf_counter() - started_all) * 1000, 2),
        'engine': f'ENGINE v{config.APP_VERSION}',
        'generated_at': utcnow_iso(),
        'threshold_default': 0.75,
        'notes': [
            f'同一张图依次通过 {len(rows)} 个已启用 checkpoint，类别与置信度均为真实推理。',
            '准确率取自 reports/metrics_comparison.json、metrics_three_models.json '
            '与 metrics_resnet50.json（清洗后无泄漏测试集 144 张）。',
        ],
    }
    return out


def _consensus(rows: List[dict]) -> dict:
    votes = [r['top1'] for r in rows if r.get('top1')]
    if not votes:
        return {'class': None, 'agreement': 0, 'total': len(rows)}
    counter = Counter(votes)
    top_class, count = counter.most_common(1)[0]
    return {'class': top_class, 'agreement': count, 'total': len(votes)}


def predict(payload: ImagePayload, mode: str = 'detect', source: str = 'upload',
            model_key: Optional[str] = None) -> dict:
    if mode == 'segment':
        return predict_segment(payload, source, model_key)
    if mode == 'ocr':
        return predict_ocr(payload, source, model_key)
    if mode == 'compare':
        return predict_compare(payload, source, model_key)
    return predict_detect(payload, source, model_key)
