# -*- coding: utf-8 -*-
"""后台管理接口：概览、用户 CRUD、所有测试成绩查看与操作。"""

import datetime
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from .. import config, db, quiz, security, vision
from ..deps import require_admin
from ..schemas import UserCreate, UserUpdate
from ..utils import page_bounds, utcnow, utcnow_iso

router = APIRouter(tags=['admin'])

USERNAME_RE = re.compile(r'^[A-Za-z0-9_.-]{3,24}$')


def _user_row(row) -> dict:
    keys = row.keys()
    data = {
        'id': row['id'],
        'username': row['username'],
        'display_name': row['display_name'],
        'role': row['role'],
        'status': row['status'],
        'created_at': row['created_at'],
        'last_login_at': row['last_login_at'] if 'last_login_at' in keys else None,
    }
    for extra in ('attempts', 'best_score', 'avg_score', 'total_questions'):
        if extra in keys:
            data[extra] = row[extra]
    return data


def _active_admin_count(conn) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM users WHERE role = 'admin' AND status = 'active'"
    ).fetchone()
    return int(row['c'] or 0)


@router.get('/admin/overview')
def overview(admin=Depends(require_admin)):
    with db.get_conn() as conn:
        users = conn.execute('SELECT COUNT(*) c FROM users').fetchone()['c']
        active_users = conn.execute(
            "SELECT COUNT(*) c FROM users WHERE status = 'active'").fetchone()['c']
        admins = conn.execute(
            "SELECT COUNT(*) c FROM users WHERE role = 'admin'").fetchone()['c']
        attempts = conn.execute(
            'SELECT COUNT(*) c FROM quiz_attempts').fetchone()['c']
        avg_score = conn.execute(
            'SELECT COALESCE(AVG(score), 0) v FROM quiz_attempts').fetchone()['v']
        best_score = conn.execute(
            'SELECT COALESCE(MAX(score), 0) v FROM quiz_attempts').fetchone()['v']
        pass_count = conn.execute(
            'SELECT COUNT(*) c FROM quiz_attempts WHERE score >= 3').fetchone()['c']
        detections = conn.execute(
            'SELECT COUNT(*) c FROM detection_logs').fetchone()['c']
        detections_today = conn.execute(
            "SELECT COUNT(*) c FROM detection_logs WHERE substr(created_at,1,10) = ?",
            (utcnow().strftime('%Y-%m-%d'),)).fetchone()['c']

        level_rows = conn.execute(
            'SELECT level_code, COUNT(*) c FROM quiz_attempts GROUP BY level_code'
        ).fetchall()
        mode_rows = conn.execute(
            'SELECT mode, COUNT(*) c FROM detection_logs GROUP BY mode'
        ).fetchall()
        class_rows = conn.execute(
            'SELECT top1, COUNT(*) c FROM detection_logs WHERE top1 IS NOT NULL '
            'GROUP BY top1 ORDER BY c DESC').fetchall()
        recent_rows = conn.execute(
            'SELECT a.*, u.username, u.display_name FROM quiz_attempts a '
            'JOIN users u ON u.id = a.user_id ORDER BY a.id DESC LIMIT 8').fetchall()
        leaders = conn.execute(
            'SELECT u.id, u.username, u.display_name, COUNT(a.id) attempts, '
            'AVG(a.score) avg_score, MAX(a.score) best_score FROM users u '
            'JOIN quiz_attempts a ON a.user_id = u.id GROUP BY u.id '
            'ORDER BY avg_score DESC, attempts DESC LIMIT 5').fetchall()
        day_rows = conn.execute(
            "SELECT substr(created_at,1,10) d, COUNT(*) c FROM quiz_attempts "
            "WHERE created_at >= ? GROUP BY d",
            ((utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
              - datetime.timedelta(days=6)).strftime('%Y-%m-%dT%H:%M:%SZ'),)
        ).fetchall()

    level_counts = {row['level_code']: row['c'] for row in level_rows}
    levels = []
    for level in quiz.LEVELS:
        levels.append({
            'code': level['code'],
            'title': level['title'],
            'en': level['en'],
            'count': int(level_counts.get(level['code'], 0)),
        })

    day_map = {row['d']: row['c'] for row in day_rows}
    days = []
    today = utcnow()
    for offset in range(6, -1, -1):
        d = today - datetime.timedelta(days=offset)
        key = d.strftime('%Y-%m-%d')
        days.append({'date': key, 'label': d.strftime('%m/%d'),
                     'count': int(day_map.get(key, 0))})

    mode_counts = {row['mode']: row['c'] for row in mode_rows}
    return {
        'generated_at': utcnow_iso(),
        'kpi': {
            'users': int(users),
            'active_users': int(active_users),
            'admins': int(admins),
            'attempts': int(attempts),
            'avg_score': round(float(avg_score or 0), 2),
            'best_score': int(best_score or 0),
            'pass_rate': round(pass_count / attempts * 100, 1) if attempts else 0.0,
            'detections': int(detections),
            'detections_today': int(detections_today),
        },
        'levels': levels,
        'modes': [{'mode': key, 'count': int(mode_counts.get(key, 0))}
                  for key in ('detect', 'ocr', 'segment', 'compare')],
        'class_distribution': [
            {'class': row['top1'], 'count': int(row['c'])} for row in class_rows
        ],
        'activity': days,
        'recent_attempts': [quiz._attempt_row_to_dict(r) for r in recent_rows],
        'leaders': [
            {'user_id': row['id'], 'username': row['username'],
             'display_name': row['display_name'], 'attempts': row['attempts'],
             'avg_score': round(float(row['avg_score'] or 0), 2),
             'best_score': row['best_score']}
            for row in leaders
        ],
        'model': vision.registry.deployed_meta(),
        'accounts_hint': [{'username': item['username'], 'role': item['role']}
                          for item in config.SEED_USERS],
    }


@router.get('/admin/users')
def list_users(q: str = Query('', max_length=64),
               role: str = Query('', pattern='^(|user|admin)$'),
               status_filter: str = Query('', alias='status', pattern='^(|active|disabled)$'),
               page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               admin=Depends(require_admin)):
    where, params = [], []
    if q:
        where.append('(u.username LIKE ? OR u.display_name LIKE ?)')
        like = f'%{q}%'
        params.extend([like, like])
    if role:
        where.append('u.role = ?')
        params.append(role)
    if status_filter:
        where.append('u.status = ?')
        params.append(status_filter)
    clause = ('WHERE ' + ' AND '.join(where)) if where else ''

    with db.get_conn() as conn:
        total = conn.execute(
            f'SELECT COUNT(*) c FROM users u {clause}', params).fetchone()['c']
        bounds = page_bounds(page, page_size, int(total))
        rows = conn.execute(
            f'SELECT u.*, COUNT(a.id) attempts, MAX(a.score) best_score, '
            f'AVG(a.score) avg_score FROM users u '
            f'LEFT JOIN quiz_attempts a ON a.user_id = u.id {clause} '
            f'GROUP BY u.id ORDER BY u.id ASC LIMIT ? OFFSET ?',
            params + [bounds['page_size'], bounds['offset']]).fetchall()
        role_rows = conn.execute(
            'SELECT role, COUNT(*) c FROM users GROUP BY role').fetchall()
    return {
        'items': [_user_row(row) for row in rows],
        'bounds': bounds,
        'summary': {row['role']: row['c'] for row in role_rows},
    }


@router.post('/admin/users', status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, admin=Depends(require_admin)):
    username = body.username.strip()
    if not USERNAME_RE.match(username):
        raise HTTPException(status_code=400,
                            detail='用户名需为 3-24 位字母、数字、下划线、点或短横线')
    if len(body.password) < config.MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=400,
                            detail=f'密码至少 {config.MIN_PASSWORD_LENGTH} 位')
    if db.get_user_by_username(username):
        raise HTTPException(status_code=409, detail='用户名已存在（不区分大小写）')
    pwd_hash, salt = security.hash_password(body.password)
    display_name = body.display_name.strip() or username
    with db.get_conn() as conn:
        cursor = conn.execute(
            'INSERT INTO users (username, password_hash, salt, display_name, role, '
            'status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (username, pwd_hash, salt, display_name, body.role, 'active', utcnow_iso()))
        user_id = int(cursor.lastrowid)
        row = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    return {'ok': True, 'user': _user_row(row)}


@router.put('/admin/users/{user_id}')
def update_user(user_id: int, body: UserUpdate, admin=Depends(require_admin)):
    with db.get_conn() as conn:
        row = conn.execute('SELECT * FROM users WHERE id = ?', (int(user_id),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail='用户不存在')
        is_self = int(user_id) == int(admin['id'])
        new_role = body.role if body.role is not None else row['role']
        new_status = body.status if body.status is not None else row['status']

        if is_self and new_role != row['role']:
            raise HTTPException(status_code=400, detail='不能修改自己的角色')
        if is_self and new_status != 'active':
            raise HTTPException(status_code=400, detail='不能停用自己的账号')
        if row['role'] == 'admin' and (new_role != 'admin' or new_status != 'active'):
            if _active_admin_count(conn) <= 1:
                raise HTTPException(status_code=400,
                                    detail='系统至少需要保留一个启用状态的管理员')

        updates, params = [], []
        if body.display_name is not None:
            updates.append('display_name = ?')
            params.append(body.display_name.strip() or row['username'])
        if body.role is not None:
            updates.append('role = ?')
            params.append(body.role)
        if body.status is not None:
            updates.append('status = ?')
            params.append(body.status)
        if body.password:
            pwd_hash, salt = security.hash_password(body.password)
            updates.append('password_hash = ?')
            params.append(pwd_hash)
            updates.append('salt = ?')
            params.append(salt)
        if not updates:
            return {'ok': True, 'user': _user_row(row), 'changed': False}
        params.append(int(user_id))
        conn.execute(f'UPDATE users SET {", ".join(updates)} WHERE id = ?', params)
        updated = conn.execute('SELECT * FROM users WHERE id = ?', (int(user_id),)).fetchone()
    return {'ok': True, 'user': _user_row(updated), 'changed': True}


@router.delete('/admin/users/{user_id}')
def delete_user(user_id: int, admin=Depends(require_admin)):
    if int(user_id) == int(admin['id']):
        raise HTTPException(status_code=400, detail='不能删除当前登录的管理员账号')
    with db.get_conn() as conn:
        row = conn.execute('SELECT * FROM users WHERE id = ?', (int(user_id),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail='用户不存在')
        if row['role'] == 'admin' and row['status'] == 'active' and _active_admin_count(conn) <= 1:
            raise HTTPException(status_code=400, detail='系统至少需要保留一个启用状态的管理员')
        attempts = conn.execute('SELECT COUNT(*) c FROM quiz_attempts WHERE user_id = ?',
                                (int(user_id),)).fetchone()['c']
        conn.execute('DELETE FROM users WHERE id = ?', (int(user_id),))
    return {'ok': True, 'deleted_user': row['username'],
            'deleted_attempts': int(attempts)}


@router.get('/admin/attempts')
def list_attempts(user_id: Optional[int] = Query(None),
                  level: str = Query('', max_length=2),
                  q: str = Query('', max_length=64),
                  page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                  admin=Depends(require_admin)):
    where, params = [], []
    if user_id is not None:
        where.append('a.user_id = ?')
        params.append(int(user_id))
    if level:
        where.append('a.level_code = ?')
        params.append(level.upper())
    if q:
        where.append('(u.username LIKE ? OR u.display_name LIKE ?)')
        like = f'%{q}%'
        params.extend([like, like])
    clause = ('WHERE ' + ' AND '.join(where)) if where else ''

    with db.get_conn() as conn:
        total = conn.execute(
            f'SELECT COUNT(*) c FROM quiz_attempts a JOIN users u ON u.id = a.user_id '
            f'{clause}', params).fetchone()['c']
        bounds = page_bounds(page, page_size, int(total))
        rows = conn.execute(
            f'SELECT a.*, u.username, u.display_name FROM quiz_attempts a '
            f'JOIN users u ON u.id = a.user_id {clause} '
            f'ORDER BY a.id DESC LIMIT ? OFFSET ?',
            params + [bounds['page_size'], bounds['offset']]).fetchall()
        level_rows = conn.execute(
            f'SELECT a.level_code, COUNT(*) c FROM quiz_attempts a '
            f'JOIN users u ON u.id = a.user_id {clause} GROUP BY a.level_code',
            params).fetchall()
    items = [quiz._attempt_row_to_dict(row) for row in rows]
    return {
        'items': items,
        'bounds': bounds,
        'level_summary': {row['level_code']: row['c'] for row in level_rows},
    }


@router.delete('/admin/attempts/{attempt_id}')
def delete_attempt(attempt_id: int, admin=Depends(require_admin)):
    if not quiz.delete_attempt(attempt_id):
        raise HTTPException(status_code=404, detail='成绩不存在')
    return {'ok': True, 'deleted': int(attempt_id)}


@router.delete('/admin/users/{user_id}/attempts')
def clear_attempts(user_id: int, admin=Depends(require_admin)):
    with db.get_conn() as conn:
        exists = conn.execute('SELECT id FROM users WHERE id = ?',
                              (int(user_id),)).fetchone()
    if exists is None:
        raise HTTPException(status_code=404, detail='用户不存在')
    removed = quiz.clear_user_attempts(user_id)
    return {'ok': True, 'removed': removed}
