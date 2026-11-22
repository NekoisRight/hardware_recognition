# -*- coding: utf-8 -*-
"""预设样本图：从测试集挑选并复制到 media/samples，附带清单。"""

import json
import shutil
from pathlib import Path
from typing import List, Optional

from . import config
from .utils import utcnow_iso


def copy_as_jpeg(src: Path, dst: Path, quality: int = 92) -> None:
    """把任意格式图片复制成真正的 JPEG（数据集里存在扩展名与内容不一致的图）。"""
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow 是项目基础依赖
        shutil.copyfile(str(src), str(dst))
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        rgb = img.convert('RGB')
        rgb.save(dst, 'JPEG', quality=quality, optimize=True)

DEFAULT_SAMPLES = [
    ('A', 'CPU', 'CPU 特写 · 金属顶盖与防呆缺口'),
    ('B', 'GPU', '显卡 · 三风扇与 PCIe 金手指'),
    ('C', '水冷', '水冷 · 冷头、编织水管与冷排'),
]


def _pick_file(class_name: str, preferred_name: Optional[str] = None) -> Optional[Path]:
    folder = config.TEST_SPLIT_DIR / class_name
    if not folder.is_dir():
        return None
    if preferred_name:
        candidate = folder / preferred_name
        if candidate.exists():
            return candidate
    files = sorted(p for p in folder.iterdir()
                   if p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg', '.png', '.bmp'))
    return files[0] if files else None


def load_manifest() -> List[dict]:
    if config.SAMPLES_MANIFEST.exists():
        try:
            with open(config.SAMPLES_MANIFEST, 'r', encoding='utf-8-sig') as fh:
                data = json.load(fh)
            if data.get('samples'):
                return data['samples']
        except (ValueError, OSError):
            pass
    return ensure_samples()


def ensure_samples() -> List[dict]:
    """幂等地生成 / 修复样本清单。优先保留已有清单，缺失时从测试集补齐。"""
    config.ensure_dirs()
    existing = []
    if config.SAMPLES_MANIFEST.exists():
        try:
            with open(config.SAMPLES_MANIFEST, 'r', encoding='utf-8-sig') as fh:
                existing = json.load(fh).get('samples', [])
        except (ValueError, OSError):
            existing = []

    by_id = {row.get('id'): row for row in existing}
    samples = []
    for sid, class_name, title in DEFAULT_SAMPLES:
        row = by_id.get(sid)
        if row and (config.MEDIA_DIR / row.get('file', '')).exists():
            samples.append(row)
            continue
        src = _pick_file(class_name)
        if src is None:
            continue
        filename = f'samples/{sid}_{config.CLASS_SLUGS.get(class_name, "X")}.jpg'
        dst = config.MEDIA_DIR / filename
        dst.parent.mkdir(parents=True, exist_ok=True)
        copy_as_jpeg(src, dst)
        samples.append({
            'id': sid,
            'label': f'样本 {sid}',
            'title': title,
            'class': class_name,
            'file': filename,
            'url': f'{config.MEDIA_PREFIX}/{filename}',
            'source_file': src.name,
        })

    payload = {'generated_at': utcnow_iso(), 'samples': samples}
    with open(config.SAMPLES_MANIFEST, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    return samples


def ensure_class_thumbs() -> int:
    """每类一张缩略图，供知识库卡片使用。"""
    count = 0
    for class_name in config.CLASS_NAMES:
        dst = config.CLASS_THUMB_DIR / f'{config.CLASS_SLUGS.get(class_name, "X")}.jpg'
        if dst.exists():
            count += 1
            continue
        src = _pick_file(class_name)
        if src is None:
            continue
        copy_as_jpeg(src, dst, quality=90)
        count += 1
    return count


def get_sample(sample_id: str) -> Optional[dict]:
    for row in load_manifest():
        if row.get('id') == sample_id:
            return row
    return None


def sample_path(row: dict) -> Path:
    return config.MEDIA_DIR / row['file']
