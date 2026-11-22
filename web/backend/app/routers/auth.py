# -*- coding: utf-8 -*-
"""登录、当前用户、修改密码。"""

from fastapi import APIRouter, Depends, HTTPException, status

from .. import config, db, knowledge, quiz, security
from ..deps import current_user_payload, get_current_user
from ..schemas import LoginRequest, PasswordChange

router = APIRouter(tags=['auth'])


@router.post('/auth/login')
def login(body: LoginRequest):
    user = db.get_user_by_username(body.username.strip())
    if user is None or not security.verify_password(body.password, user['password_hash'], user['salt']):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail='账号或密码不正确')
    if user['status'] != 'active':
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail='账号已被停用，请联系管理员')
    db.touch_login(int(user['id']))
    user = db.get_user_by_id(int(user['id']))
    token = security.create_access_token(int(user['id']), user['role'], user['username'])
    return {
        'token': token,
        'token_type': 'bearer',
        'expires_in': config.TOKEN_TTL_SECONDS,
        'user': current_user_payload(user),
        'redirect': '/admin' if user['role'] == 'admin' else '/',
    }


@router.get('/auth/me')
def me(user=Depends(get_current_user)):
    return {
        'user': current_user_payload(user),
        'stats': quiz.user_stats(int(user['id'])),
    }


@router.post('/auth/password')
def change_password(body: PasswordChange, user=Depends(get_current_user)):
    if not security.verify_password(body.old_password, user['password_hash'], user['salt']):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail='原密码不正确')
    if body.old_password == body.new_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail='新密码不能与原密码相同')
    pwd_hash, salt = security.hash_password(body.new_password)
    with db.get_conn() as conn:
        conn.execute('UPDATE users SET password_hash = ?, salt = ? WHERE id = ?',
                     (pwd_hash, salt, int(user['id'])))
    return {'ok': True, 'message': '密码已更新，请重新登录'}


@router.get('/me/stats')
def my_stats(user=Depends(get_current_user)):
    stats = quiz.user_stats(int(user['id']))
    stats['knowledge'] = knowledge.overview()
    return stats
