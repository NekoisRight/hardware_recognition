# -*- coding: utf-8 -*-
"""硬件科普知识库：加载 knowledge.json 并提供检索。"""

import json
import threading
from typing import List, Optional

from . import config

_lock = threading.Lock()
_cache = {'mtime': None, 'data': None}


def _load() -> dict:
    mtime = config.KNOWLEDGE_PATH.stat().st_mtime if config.KNOWLEDGE_PATH.exists() else 0
    with _lock:
        if _cache['data'] is not None and _cache['mtime'] == mtime:
            return _cache['data']
        with open(config.KNOWLEDGE_PATH, 'r', encoding='utf-8-sig') as fh:
            data = json.load(fh)
        _cache['data'] = data
        _cache['mtime'] = mtime
        return data


def overview() -> dict:
    data = _load()
    classes = []
    for cls in data.get('classes', []):
        classes.append({
            'name': cls['name'],
            'label': cls['label'],
            'tagline': cls['tagline'],
            'thumb': cls['thumb'],
            'accent': cls.get('accent'),
            'stats': cls.get('stats', {}),
            'entry_count': len(cls.get('entries', [])),
        })
    return {
        'version': data.get('version'),
        'updated_at': data.get('updated_at'),
        'disclaimer': data.get('disclaimer'),
        'classes': classes,
        'total_entries': sum(c['entry_count'] for c in classes),
    }


def class_detail(name: str) -> Optional[dict]:
    for cls in _load().get('classes', []):
        if cls['name'] == name:
            return cls
    return None


def class_brief(name: str) -> Optional[dict]:
    detail = class_detail(name)
    if not detail:
        return None
    first = (detail.get('entries') or [{}])[0]
    return {
        'name': detail['name'],
        'label': detail['label'],
        'tagline': detail['tagline'],
        'thumb': detail['thumb'],
        'accent': detail.get('accent'),
        'stats': detail.get('stats', {}),
        'entry_count': len(detail.get('entries', [])),
        'headline': first.get('title'),
        'summary': first.get('summary'),
        'source': first.get('source'),
    }


def search(query: str, limit: int = 20) -> List[dict]:
    query = (query or '').strip().lower()
    if not query:
        return []
    hits = []
    for cls in _load().get('classes', []):
        for entry in cls.get('entries', []):
            haystack = ' '.join([
                cls['name'], cls['label'], entry.get('title', ''),
                entry.get('subtitle', ''), entry.get('summary', ''),
                ' '.join(entry.get('tags', [])),
                ' '.join(entry.get('body', [])),
            ]).lower()
            if query in haystack:
                hits.append({
                    'class': cls['name'],
                    'class_label': cls['label'],
                    'id': entry.get('id'),
                    'title': entry.get('title'),
                    'subtitle': entry.get('subtitle'),
                    'summary': entry.get('summary'),
                    'tags': entry.get('tags', []),
                })
                if len(hits) >= limit:
                    return hits
    return hits
