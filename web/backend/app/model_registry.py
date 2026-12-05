# -*- coding: utf-8 -*-
"""模型注册表：模型清单、部署指针、启用状态与上传校验。

设计目标：
    - 不改变原项目默认行为：默认部署模型仍是 KD MobileNetV3
      （models/hardware_classification_model.pth）；
    - 用 models/model_registry.json 持久化模型清单与部署指针，
      首次运行自动生成，后续训练 / 上传的新模型可直接登记；
    - 内置模型只允许启停与部署，不允许删除；上传模型可删除；
    - 所有路径都相对项目根目录，避免把绝对路径写进配置文件。
"""

import json
import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

import torch

from . import config

# 让 Web 进程也能 import 项目根目录的 hw_common（模型结构定义）
if str(config.ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(config.ROOT_DIR))

KEY_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{1,47}$')
DEFAULT_DEPLOYED = 'student_kd_mnv3'
MAX_MODEL_BYTES = 256 * 1024 * 1024

ARCH_CHOICES = [
    {'value': 'hardware_cnn', 'label': 'HardwareCNN · 基础卷积神经网络'},
    {'value': 'mobilenet_v3_small', 'label': 'MobileNetV3-Small · 蒸馏/轻量模型'},
    {'value': 'alexnet', 'label': 'AlexNet · 5 卷积 + 3 全连接'},
    {'value': 'resnet18', 'label': 'ResNet18 · 教师模型'},
    {'value': 'resnet50', 'label': 'ResNet50 · 预训练迁移模型'},
]

# 内置模型：路径相对项目根目录；built_in 模型不可删除
DEFAULT_MODELS = [
    {
        'key': 'student_kd_mnv3',
        'name': '蒸馏模型 · MobileNetV3（原部署）',
        'label': 'DEPLOYED · KD-MobileNetV3',
        'family': 'distill',
        'arch': 'mobilenet_v3_small',
        'img_size': 224,
        'path': 'models/hardware_classification_model.pth',
        'note': '原项目部署模型：知识蒸馏 MobileNetV3-Small（224px）',
        'built_in': True,
        'enabled': True,
    },
    {
        'key': 'student_basic_cnn',
        'name': '基础卷积神经网络',
        'label': 'BASIC CNN · HardwareCNN',
        'family': 'basic_cnn',
        'arch': 'hardware_cnn',
        'img_size': 128,
        'path': 'models/student_basic_cnn.pth',
        'note': '4 层卷积 + 2 层全连接的轻量 CNN，从零训练（128px）',
        'built_in': True,
        'enabled': True,
    },
    {
        'key': 'student_distill_mnv3',
        'name': '蒸馏模型',
        'label': 'DISTILLED · MobileNetV3',
        'family': 'distill',
        'arch': 'mobilenet_v3_small',
        'img_size': 224,
        'path': 'models/student_distill_mnv3.pth',
        'note': 'ResNet18 教师蒸馏到 MobileNetV3-Small（224px）',
        'built_in': True,
        'enabled': True,
    },
    {
        'key': 'alexnet_hardware',
        'name': 'AlexNet',
        'label': 'ALEXNET · HW-CLASSIFIER',
        'family': 'alexnet',
        'arch': 'alexnet',
        'img_size': 224,
        'path': 'models/alexnet_hardware.pth',
        'note': '按实验指导书结构，在自爬取硬件数据集上训练（224px）',
        'built_in': True,
        'enabled': True,
    },
    {
        'key': 'student_ce_mnv3',
        'name': 'MobileNetV3 · 无蒸馏对照',
        'label': 'CE-MobileNetV3',
        'family': 'distill',
        'arch': 'mobilenet_v3_small',
        'img_size': 224,
        'path': 'models/student_ce_mnv3.pth',
        'note': '无蒸馏对照组（224px）',
        'built_in': True,
        'enabled': True,
    },
    {
        'key': 'teacher_resnet18',
        'name': '教师模型 · ResNet18',
        'label': 'TEACHER · ResNet18',
        'family': 'teacher',
        'arch': 'resnet18',
        'img_size': 224,
        'path': 'models/teacher_resnet18.pth',
        'note': '知识蒸馏教师模型（224px）',
        'built_in': True,
        'enabled': True,
    },
    {
        'key': 'student_ce128',
        'name': '原架构 CNN · 128px 对照',
        'label': 'CE-HardwareCNN · 128px',
        'family': 'basic_cnn',
        'arch': 'hardware_cnn',
        'img_size': 128,
        'path': 'models/student_ce128.pth',
        'note': '原架构无蒸馏对照（128px）',
        'built_in': True,
        'enabled': True,
    },
    {
        'key': 'resnet50_hardware',
        'name': 'ResNet50 · 迁移学习',
        'label': 'RESNET50 · HW-CLASSIFIER',
        'family': 'resnet',
        'arch': 'resnet50',
        'img_size': 224,
        'path': 'models/resnet50_hardware.pth',
        'note': '参考《基于Resnet50的cifar100图片分类》，ImageNet 预训练迁移到硬件 5 类（224px）',
        'built_in': True,
        'enabled': True,
    },
]

_LOCK = threading.RLock()
_CACHE: Optional[dict] = None


# ------------------------------------------------------------------ 文件读写
def registry_path() -> Path:
    return config.MODELS_DIR / 'model_registry.json'


def _default_payload() -> dict:
    return {
        'version': 1,
        'deployed_key': DEFAULT_DEPLOYED,
        'updated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'models': [dict(item) for item in DEFAULT_MODELS],
    }


def _atomic_write(data: dict) -> None:
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.json.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _merge_defaults(data: dict) -> bool:
    """把新增的内置模型补进旧注册表（升级不丢用户数据）"""
    changed = False
    models = data.setdefault('models', [])
    known = {row.get('key') for row in models}
    for item in DEFAULT_MODELS:
        if item['key'] not in known:
            models.append(dict(item))
            changed = True
    if data.get('deployed_key') not in {row.get('key') for row in models}:
        data['deployed_key'] = DEFAULT_DEPLOYED
        changed = True
    return changed


def _read() -> dict:
    path = registry_path()
    if not path.exists():
        data = _default_payload()
        _atomic_write(data)
        return data
    try:
        with open(path, 'r', encoding='utf-8-sig') as fh:
            data = json.load(fh)
    except Exception:
        data = _default_payload()
        _atomic_write(data)
        return data
    if not isinstance(data, dict):
        data = _default_payload()
        _atomic_write(data)
        return data
    if _merge_defaults(data):
        _atomic_write(data)
    return data


def load(force: bool = False) -> dict:
    global _CACHE
    with _LOCK:
        if force or _CACHE is None:
            _CACHE = _read()
        return _CACHE


def _save(data: dict) -> None:
    global _CACHE
    with _LOCK:
        data['updated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        _atomic_write(data)
        _CACHE = data


# ------------------------------------------------------------------ 基础查询
def resolve_path(entry: dict) -> Path:
    path = Path(entry.get('path', ''))
    if not path.is_absolute():
        path = config.ROOT_DIR / path
    return path


def normalize_key(key: str) -> str:
    key = (key or '').strip()
    if not KEY_RE.match(key):
        raise ValueError('模型 key 需为 2-48 位字母、数字、下划线、点或短横线')
    return key


def arch_label(arch: str) -> str:
    for item in ARCH_CHOICES:
        if item['value'] == arch:
            return item['label']
    return arch or '—'


def _metrics() -> Dict[str, dict]:
    """合并评估报告（含追加的 ResNet50），key -> 指标行"""
    out: Dict[str, dict] = {}
    for path in (config.METRICS_PATH, config.THREE_MODEL_METRICS_PATH,
                 config.RESNET50_METRICS_PATH):
        try:
            with open(path, 'r', encoding='utf-8-sig') as fh:
                data = json.load(fh)
        except Exception:
            continue
        for row in data.get('results', []):
            key = row.get('key')
            if key:
                out[key] = row
    return out


def _file_info(entry: dict) -> dict:
    path = resolve_path(entry)
    exists = path.exists()
    size = path.stat().st_size if exists else 0
    return {'path': path, 'exists': exists, 'size_bytes': size,
            'size_human': _human_size(size)}


def _human_size(size: int) -> str:
    if not size:
        return '—'
    if size < 1024:
        return f'{size} B'
    if size < 1024 * 1024:
        return f'{size / 1024:.1f} KB'
    return f'{size / (1024 * 1024):.2f} MB'


def _public(entry: dict, metrics: Dict[str, dict], deployed_key: str) -> dict:
    info = _file_info(entry)
    metric = metrics.get(entry['key'], {})
    return {
        'key': entry['key'],
        'name': entry.get('name') or entry['key'],
        'label': entry.get('label') or entry['key'],
        'family': entry.get('family') or 'custom',
        'arch': entry.get('arch') or 'hardware_cnn',
        'arch_label': arch_label(entry.get('arch', '')),
        'img_size': int(entry.get('img_size') or 128),
        'note': entry.get('note') or '',
        'built_in': bool(entry.get('built_in')),
        'source': 'builtin' if entry.get('built_in') else 'upload',
        'enabled': bool(entry.get('enabled', True)),
        'deployed': entry['key'] == deployed_key,
        'exists': info['exists'],
        'file': str(info['path'].relative_to(config.ROOT_DIR)).replace('\\', '/'),
        'size_bytes': info['size_bytes'],
        'size_human': info['size_human'],
        'uploaded_at': entry.get('uploaded_at'),
        'created_at': entry.get('created_at'),
        # 扁平指标：识别页沿用原有字段名读取（管理页仍使用下面的 metrics）
        'accuracy': metric.get('accuracy'),
        'macro_f1': metric.get('macro_f1'),
        'ece': metric.get('ece'),
        'latency_ms': metric.get('latency_ms'),
        'params': metric.get('params'),
        'params_human': (f"{metric['params'] / 1e6:.2f}M"
                         if metric.get('params') else None),
        'metrics': {
            'accuracy': metric.get('accuracy'),
            'macro_f1': metric.get('macro_f1'),
            'ece': metric.get('ece'),
            'latency_ms': metric.get('latency_ms'),
            'params': metric.get('params'),
            'img_size': metric.get('img_size'),
            'test_size': metric.get('test_size'),
        },
    }


def deployed_key() -> str:
    data = load()
    key = data.get('deployed_key') or DEFAULT_DEPLOYED
    return key


def get_entry(key: str) -> dict:
    data = load()
    for entry in data.get('models', []):
        if entry.get('key') == key:
            return entry
    raise KeyError(f'未知模型：{key}')


def get_spec(key: str) -> dict:
    """vision.ModelRegistry 使用的加载规格（含绝对路径）"""
    entry = get_entry(key)
    return {
        'key': entry['key'],
        'label': entry.get('label') or entry['key'],
        'name': entry.get('name') or entry['key'],
        'family': entry.get('family') or 'custom',
        'arch': entry.get('arch') or 'hardware_cnn',
        'img_size': int(entry.get('img_size') or 128),
        'path': resolve_path(entry),
        'note': entry.get('note') or '',
        'built_in': bool(entry.get('built_in')),
        'enabled': bool(entry.get('enabled', True)),
    }


def specs(enabled_only: bool = False) -> List[dict]:
    data = load()
    out = []
    for entry in data.get('models', []):
        if enabled_only and not entry.get('enabled', True):
            continue
        out.append(get_spec(entry['key']))
    return out


def public_list(enabled_only: bool = False) -> List[dict]:
    data = load()
    deployment = data.get('deployed_key') or DEFAULT_DEPLOYED
    metrics = _metrics()
    rows = []
    for entry in data.get('models', []):
        if enabled_only and not entry.get('enabled', True):
            continue
        rows.append(_public(entry, metrics, deployment))
    return rows


def summary() -> dict:
    data = load()
    deployment = data.get('deployed_key') or DEFAULT_DEPLOYED
    metrics = _metrics()
    rows = [_public(entry, metrics, deployment) for entry in data.get('models', [])]
    enabled = [row for row in rows if row['enabled']]
    active = next((row for row in rows if row['deployed']), None)
    return {
        'total': len(rows),
        'enabled': len(enabled),
        'deployed_key': deployment,
        'deployed': active,
        'arch_choices': ARCH_CHOICES,
        'models': rows,
    }


# ------------------------------------------------------------------ 管理操作
def deploy(key: str) -> dict:
    with _LOCK:
        data = load()
        entry = next((row for row in data['models'] if row.get('key') == key), None)
        if entry is None:
            raise KeyError(f'未知模型：{key}')
        if not entry.get('enabled', True):
            raise ValueError('模型已停用，请先启用再部署')
        if not resolve_path(entry).exists():
            raise FileNotFoundError(f'模型文件不存在：{entry.get("path")}')
        data['deployed_key'] = key
        _save(data)
    return get_spec(key)


def set_enabled(key: str, enabled: bool) -> dict:
    with _LOCK:
        data = load()
        entry = next((row for row in data['models'] if row.get('key') == key), None)
        if entry is None:
            raise KeyError(f'未知模型：{key}')
        if not enabled and data.get('deployed_key') == key:
            raise ValueError('当前部署中的模型不能停用，请先部署其他模型')
        entry['enabled'] = bool(enabled)
        _save(data)
    return _public(get_entry(key), _metrics(), deployed_key())


def update_meta(key: str, name: Optional[str] = None,
                note: Optional[str] = None) -> dict:
    with _LOCK:
        data = load()
        entry = next((row for row in data['models'] if row.get('key') == key), None)
        if entry is None:
            raise KeyError(f'未知模型：{key}')
        if name is not None and name.strip():
            entry['name'] = name.strip()[:48]
        if note is not None:
            entry['note'] = note.strip()[:200]
        _save(data)
    return _public(get_entry(key), _metrics(), deployed_key())


def _validate_state_dict(state: dict, arch: str, img_size: int,
                         class_names: List[str]) -> dict:
    """按 arch 构建模型并严格加载，确认 checkpoint 可用。"""
    import hw_common as hw  # 延迟导入，避免 Web 启动时强依赖 torch 训练库

    if arch == 'resnet18':
        model = hw.build_teacher(len(class_names), pretrained=False)
    else:
        model = hw.build_student_by_arch(arch, len(class_names), img_size,
                                         pretrained=False)
    model.load_state_dict(state, strict=True)
    n_params = sum(p.numel() for p in model.parameters())
    return {'params': int(n_params), 'arch': arch, 'img_size': int(img_size),
            'class_names': class_names}


def register_upload(raw: bytes, filename: str, key: str, name: str,
                    arch: str, img_size: int, note: str = '') -> dict:
    key = normalize_key(key)
    if len(raw) == 0:
        raise ValueError('空文件：请选择一个 .pth / .pt 模型文件')
    if len(raw) > MAX_MODEL_BYTES:
        raise ValueError(f'模型文件过大（{_human_size(len(raw))}），上限 256 MB')
    if arch not in {item['value'] for item in ARCH_CHOICES}:
        raise ValueError(f'不支持的架构：{arch}')
    if img_size < 64 or img_size > 512:
        raise ValueError('输入尺寸需在 64-512 之间')
    if not filename.lower().endswith(('.pth', '.pt')):
        raise ValueError('只支持 .pth / .pt checkpoint')

    with _LOCK:
        data = load()
        if any(row.get('key') == key for row in data['models']):
            raise ValueError(f'模型 key 已存在：{key}')

        upload_dir = config.MODELS_DIR / 'uploaded'
        upload_dir.mkdir(parents=True, exist_ok=True)
        target = upload_dir / f'{key}.pth'
        with open(target, 'wb') as fh:
            fh.write(raw)

        try:
            ckpt = torch.load(str(target), map_location='cpu', weights_only=False)
            if not isinstance(ckpt, dict) or 'model_state_dict' not in ckpt:
                raise ValueError('checkpoint 缺少 model_state_dict 字段')
            class_names = list(ckpt.get('class_names') or config.CLASS_NAMES)
            if class_names != config.CLASS_NAMES:
                raise ValueError('checkpoint 类别与系统不一致：'
                                 f'{class_names} != {config.CLASS_NAMES}')
            ckpt_arch = ckpt.get('arch')
            if ckpt_arch and ckpt_arch not in ('HardwareCNN', arch):
                raise ValueError(f'checkpoint 声明架构 {ckpt_arch} 与所选 {arch} 不一致')
            ckpt_img = int(ckpt.get('img_size') or img_size)
            info = _validate_state_dict(ckpt['model_state_dict'], arch,
                                        ckpt_img, class_names)
        except Exception:
            try:
                target.unlink()
            except OSError:
                pass
            raise

        entry = {
            'key': key,
            'name': name.strip() or key,
            'label': (name.strip() or key).upper(),
            'family': 'custom',
            'arch': arch,
            'img_size': int(ckpt_img or img_size),
            'path': str(target.relative_to(config.ROOT_DIR)).replace('\\', '/'),
            'note': note.strip() or '管理员上传的模型',
            'built_in': False,
            'enabled': True,
            'source': 'upload',
            'uploaded_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'n_params': info['params'],
        }
        data['models'].append(entry)
        _save(data)
    return _public(entry, _metrics(), deployed_key())


def delete(key: str) -> dict:
    with _LOCK:
        data = load()
        entry = next((row for row in data['models'] if row.get('key') == key), None)
        if entry is None:
            raise KeyError(f'未知模型：{key}')
        if entry.get('built_in'):
            raise ValueError('内置模型不允许删除，可将其停用')
        if data.get('deployed_key') == key:
            raise ValueError('部署中的模型不能删除，请先部署其他模型')
        path = resolve_path(entry)
        try:
            if path.exists() and path.is_file():
                path.unlink()
        except OSError:
            pass
        data['models'] = [row for row in data['models'] if row.get('key') != key]
        _save(data)
    return {'deleted': key}


def detail(key: str) -> dict:
    entry = get_entry(key)
    spec = _public(entry, _metrics(), deployed_key())
    report = _metrics().get(key, {})
    detail_out = {'spec': spec, 'metrics': report or None, 'checkpoint': None}
    path = resolve_path(entry)
    if path.exists():
        try:
            ckpt = torch.load(str(path), map_location='cpu', weights_only=False)
            detail_out['checkpoint'] = {
                'arch': ckpt.get('arch'),
                'img_size': ckpt.get('img_size'),
                'class_names': ckpt.get('class_names'),
                'preprocess': ckpt.get('preprocess'),
                'saved_at': ckpt.get('saved_at'),
                'best_epoch': ckpt.get('best_epoch'),
                'epochs': ckpt.get('epochs'),
                'metrics': ckpt.get('test_metrics') or ckpt.get('metrics'),
            }
        except Exception as exc:
            detail_out['checkpoint'] = {'error': str(exc)}
    return detail_out


def reload() -> None:
    with _LOCK:
        load(force=True)