# -*- coding: utf-8 -*-
"""密码哈希与 HMAC 签名令牌（仅用标准库，避免额外依赖）。"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional

from . import config


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def _b64d(text: str) -> bytes:
    pad = '=' * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _secret() -> bytes:
    config.ensure_dirs()
    if not config.SECRET_PATH.exists():
        config.SECRET_PATH.write_text(secrets.token_hex(48), encoding='utf-8')
    return config.SECRET_PATH.read_text(encoding='utf-8').strip().encode('utf-8')


def hash_password(password: str, salt: Optional[str] = None) -> tuple:
    """PBKDF2-HMAC-SHA256，返回 (hex hash, hex salt)。"""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        'sha256', password.encode('utf-8'), bytes.fromhex(salt),
        config.PASSWORD_ITERATIONS,
    )
    return digest.hex(), salt


def verify_password(password: str, password_hash: str, salt: str) -> bool:
    try:
        candidate, _ = hash_password(password, salt)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, password_hash)


def sign_payload(payload: dict) -> str:
    body = _b64e(json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode('utf-8'))
    sig = hmac.new(_secret(), body.encode('ascii'), hashlib.sha256).digest()
    return f'{body}.{_b64e(sig)}'


def verify_signed(token: str) -> Optional[dict]:
    """校验签名与 exp，返回 payload；失败返回 None。"""
    if not token or '.' not in token:
        return None
    body, _, sig = token.partition('.')
    expected = hmac.new(_secret(), body.encode('ascii'), hashlib.sha256).digest()
    try:
        given = _b64d(sig)
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(given, expected):
        return None
    try:
        payload = json.loads(_b64d(body).decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if int(payload.get('exp', 0)) < int(time.time()):
        return None
    return payload


def create_access_token(user_id: int, role: str, username: str) -> str:
    now = int(time.time())
    return sign_payload({
        'typ': 'access',
        'sub': int(user_id),
        'role': role,
        'usr': username,
        'iat': now,
        'exp': now + config.TOKEN_TTL_SECONDS,
    })


def create_quiz_token(payload: dict) -> str:
    now = int(time.time())
    body = dict(payload)
    body.update({'typ': 'quiz', 'iat': now, 'exp': now + config.QUIZ_TOKEN_TTL_SECONDS})
    return sign_payload(body)
