# -*- coding: utf-8 -*-
"""认证依赖：Bearer token -> 当前用户 / 管理员。"""

from typing import Optional

from fastapi import Depends, Header, HTTPException, status

from . import db, security
from .utils import public_user


def _bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != 'bearer':
        return None
    return parts[1].strip()


def get_current_user(authorization: Optional[str] = Header(None)):
    token = _bearer(authorization)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail='未登录或缺少令牌', headers={'WWW-Authenticate': 'Bearer'})
    payload = security.verify_signed(token)
    if not payload or payload.get('typ') != 'access':
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail='登录令牌无效或已过期，请重新登录',
                            headers={'WWW-Authenticate': 'Bearer'})
    user = db.get_user_by_id(int(payload.get('sub', 0)))
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='账号不存在')
    if user['status'] != 'active':
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='账号已被停用')
    return user


def require_admin(user=Depends(get_current_user)):
    if user['role'] != 'admin':
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail='需要管理员权限')
    return user


def current_user_payload(user) -> dict:
    data = public_user(user)
    data['is_admin'] = user['role'] == 'admin'
    return data
