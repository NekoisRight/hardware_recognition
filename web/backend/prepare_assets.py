# -*- coding: utf-8 -*-
"""准备 Web 端静态资源：预设样本图、类别缩略图、样本清单。

用法（项目根目录或任意目录均可）：
    python web/backend/prepare_assets.py
"""

import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parents[1]
sys.path.insert(0, str(BACKEND_DIR))
os.chdir(ROOT_DIR)

from app import config, samples as samples_service, vision  # noqa: E402
from app.utils import utcnow_iso  # noqa: E402


def best_images(per_class: int = 1, candidates: int = 18):
    """用部署模型在候选图里挑置信度最高的图，作为知识库 / 样本图。"""
    model = vision.registry.deployed()
    chosen = {}
    for class_name in config.CLASS_NAMES:
        folder = config.TEST_SPLIT_DIR / class_name
        if not folder.is_dir():
            print(f'  [跳过] 缺少目录 {folder}')
            continue
        files = sorted(p for p in folder.iterdir()
                       if p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg', '.png', '.bmp'))
        files = files[:max(1, candidates)]
        scored = []
        for path in files:
            try:
                payload = vision.open_image_path(path)
                rows, _ = vision.registry.classify(model, payload.image)
                top = rows[0]
                score = top['prob'] if top['class'] == class_name else 0.0
                scored.append((score, top, path))
            except Exception as exc:
                print(f'  [警告] {path.name} 推理失败：{exc}')
        scored.sort(key=lambda item: item[0], reverse=True)
        if scored:
            chosen[class_name] = scored[:per_class]
            print(f'  {class_name}: 选中 {chosen[class_name][0][2].name} '
                  f'({chosen[class_name][0][0] * 100:.1f}%)')
    return chosen


def main() -> int:
    config.ensure_dirs()
    print('=' * 70)
    print('准备静态资源：样本图 / 类别缩略图 / samples.json')
    print('=' * 70)
    chosen = best_images()

    # 1) 类别缩略图
    for class_name, rows in chosen.items():
        src = rows[0][2]
        dst = config.CLASS_THUMB_DIR / f'{config.CLASS_SLUGS.get(class_name, "X")}.jpg'
        samples_service.copy_as_jpeg(src, dst, quality=90)
        print(f'  缩略图 {dst.relative_to(config.ROOT_DIR)}')

    # 2) 三个预设样本
    sample_defs = [
        ('A', 'CPU', 'CPU 特写 · 金属顶盖与防呆缺口'),
        ('B', 'GPU', '显卡 · 风扇、背板与 PCIe 金手指'),
        ('C', '水冷', '水冷 · 冷头、编织水管与冷排'),
    ]
    rows = []
    for sid, class_name, title in sample_defs:
        picked = chosen.get(class_name)
        src = picked[0][2] if picked else samples_service._pick_file(class_name)
        if src is None:
            print(f'  [跳过] 样本 {sid}：没有 {class_name} 图片')
            continue
        filename = f'samples/{sid}_{config.CLASS_SLUGS.get(class_name, "X")}.jpg'
        dst = config.MEDIA_DIR / filename
        dst.parent.mkdir(parents=True, exist_ok=True)
        samples_service.copy_as_jpeg(src, dst)
        confidence = picked[0][1]['prob'] if picked else None
        rows.append({
            'id': sid,
            'label': f'样本 {sid}',
            'title': title,
            'class': class_name,
            'file': filename,
            'url': f'{config.MEDIA_PREFIX}/{filename}',
            'source_file': src.name,
            'model_confidence': round(confidence, 4) if confidence is not None else None,
        })
        print(f'  样本 {sid}: {src.name} -> {filename}')

    payload = {'generated_at': utcnow_iso(), 'samples': rows}
    with open(config.SAMPLES_MANIFEST, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(f'  清单写入 {config.SAMPLES_MANIFEST.relative_to(config.ROOT_DIR)}')
    print('完成。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
