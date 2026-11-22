# -*- coding: utf-8 -*-
"""通用小工具：时间、分页、字典整形。"""

import datetime as _dt
import math
from typing import Optional


def utcnow() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def utcnow_iso() -> str:
    return utcnow().replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def iso_days_ago(days: int) -> str:
    return (utcnow() - _dt.timedelta(days=days)).replace(
        microsecond=0).isoformat().replace('+00:00', 'Z')


def clamp(value, low, high):
    return max(low, min(high, value))


def page_bounds(page: int, page_size: int, total: int) -> dict:
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    pages = max(1, math.ceil(total / page_size)) if total else 1
    return {
        'page': min(page, pages),
        'page_size': page_size,
        'total': total,
        'pages': pages,
        'offset': (min(page, pages) - 1) * page_size,
    }


def public_user(row) -> Optional[dict]:
    if row is None:
        return None
    keys = row.keys()
    return {
        'id': row['id'],
        'username': row['username'],
        'display_name': row['display_name'],
        'role': row['role'],
        'status': row['status'],
        'created_at': row['created_at'],
        'last_login_at': row['last_login_at'] if 'last_login_at' in keys else None,
    }


def format_bytes(size: int) -> str:
    if size < 1024:
        return f'{size} B'
    if size < 1024 * 1024:
        return f'{size / 1024:.1f} KB'
    return f'{size / (1024 * 1024):.2f} MB'
