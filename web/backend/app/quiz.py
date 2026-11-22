# -*- coding: utf-8 -*-
"""硬件辨识小游戏：出题、签名、判分、等级与极客评价。"""

import json
import random
import threading
import time
import uuid
from pathlib import Path
from typing import List, Optional

from . import config, db, knowledge, samples, security
from .utils import utcnow_iso

QUESTION_COUNT = 5

# 服务端题目会话：签名令牌里只放 session id，答案不出现在客户端可解码的 payload 中。
_SESSIONS = {}
_SESSION_LOCK = threading.Lock()


def _prune_sessions() -> None:
    now = time.time()
    with _SESSION_LOCK:
        for sid, session in list(_SESSIONS.items()):
            if session.get('exp', 0) < now:
                _SESSIONS.pop(sid, None)

LEVELS = [
    {
        'code': 'S', 'title': '硅基先知', 'en': 'SILICON ORACLE',
        'min_score': 5, 'max_score': 5, 'rank': 1, 'tone': 'accent',
        'summary': '五类硬件一眼定形，误差归零。',
    },
    {
        'code': 'A', 'title': '硬件鉴赏家', 'en': 'HARDWARE CONNOISSEUR',
        'min_score': 4, 'max_score': 4, 'rank': 2, 'tone': 'green',
        'summary': '只差一片硅的距离，已经能靠肉眼读规格书。',
    },
    {
        'code': 'B', 'title': '装机学徒', 'en': 'RIG APPRENTICE',
        'min_score': 3, 'max_score': 3, 'rank': 3, 'tone': 'ink',
        'summary': '基础扎实，偶尔会把冷排认成塔体。',
    },
    {
        'code': 'C', 'title': '规格书翻页员', 'en': 'SPEC SHEET SKIMMER',
        'min_score': 2, 'max_score': 2, 'rank': 4, 'tone': 'muted',
        'summary': '翻得很快，记住的不多，但还有救。',
    },
    {
        'code': 'D', 'title': '静电手环未接地', 'en': 'UNGROUNDED',
        'min_score': 0, 'max_score': 1, 'rank': 5, 'tone': 'danger',
        'summary': '知识缺口已报警，请返回知识库补课。',
    },
]

VERDICTS = {
    'S': [
        '你的肉眼分辨率已经超过多数工业相机。建议直接去封装厂面试。',
        '散热器厂商应该给你寄样品——你一眼就能分出冷排和塔体。',
        'PCIe 通道在你眼里是透明的。这个分数，连静电都绕着你走。',
        '五题全中。硅片在你面前没有秘密，只有散热曲线。',
    ],
    'A': [
        '你离硬件原教旨主义者只差一次拆机。继续保持，别在 BIOS 里迷路。',
        '规格书界的嗅觉猎犬：给你一张图，你能闻出 DDR5 的 PMIC 味。',
        '4/5。那一道错题，可能是硅片在提醒你：谦逊也是一种散热。',
        '只错一题，说明你的视觉特征提取已经接近部署模型。',
    ],
    'B': [
        '装机学徒毕业答辩及格。你已经能分清冷排和塔体，接下来该分清热管和铜柱了。',
        '3/5。你的硬件知识像一根 6mm 热管：方向对了，但还需要更多接触面积。',
        '可以开始逛二手市场了，记得先摸摸金手指再谈价格。',
        '中位数的守护者。再多刷两条 wiki，你就能突破散热瓶颈。',
    ],
    'C': [
        '2/5。你对硬件的了解还停留在“能开机”阶段，但至少没把内存条当显卡。',
        '规格书翻页员：翻得很快，记得住的很少。建议从 CPU 的四角缺口开始复习。',
        '别慌，硅基世界的门槛本来就不低。先把 8pin 和 24pin 分清楚。',
        '你的准确率让我想起了未蒸馏的原架构模型——有潜力，但还需要训练。',
    ],
    'D': [
        '0–1/5。静电手环没接地，知识也没接地。建议先从“这五个东西都叫什么”开始。',
        '你把水冷看成了风冷，把内存条看成了尺子——这不是测试，这是行为艺术。',
        '检测到知识缺口。请返回知识库，把五类硬件各刷三遍再回来。',
        '别急着装机，先确认一下显示器电源线插好了没有。',
    ],
}


def level_for(score: int) -> dict:
    for level in LEVELS:
        if level['min_score'] <= score <= level['max_score']:
            return dict(level)
    return dict(LEVELS[-1])


def ladder() -> List[dict]:
    return [dict(level) for level in LEVELS]


def cleanup_quiz_images(max_age_hours: int = 12) -> int:
    """删除过期的题目图片，避免 data 目录无限增长。"""
    _prune_sessions()
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    try:
        for path in config.QUIZ_IMAGE_DIR.glob('*'):
            if path.is_file() and path.stat().st_mtime < cutoff:
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
    except OSError:
        pass
    return removed


def _images_by_class() -> dict:
    out = {}
    for class_name in config.CLASS_NAMES:
        folder = config.TEST_SPLIT_DIR / class_name
        if not folder.is_dir():
            continue
        files = [p for p in folder.iterdir()
                 if p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg', '.png', '.bmp')]
        if files:
            out[class_name] = sorted(files)
    return out


def _publish(src: Path) -> str:
    config.ensure_dirs()
    name = f'{uuid.uuid4().hex[:14]}.jpg'
    samples.copy_as_jpeg(src, config.QUIZ_IMAGE_DIR / name)
    return f'{config.MEDIA_PREFIX}/quiz/{name}'


def build_quiz(user_id: int) -> dict:
    pool = _images_by_class()
    if len(pool) < 2:
        raise RuntimeError('测试集缺失，无法生成题目；请确认 hardware_images_split_v2/test 存在')

    classes = list(pool.keys())
    random.shuffle(classes)
    # 优先每类一张，保证 5 题覆盖 5 类；类别不足时再随机补足
    picks = []
    for class_name in classes:
        picks.append(class_name)
        if len(picks) >= QUESTION_COUNT:
            break
    while len(picks) < QUESTION_COUNT:
        picks.append(random.choice(classes))

    items = []
    questions = []
    for idx, answer_class in enumerate(picks):
        src = random.choice(pool[answer_class])
        qid = uuid.uuid4().hex[:10]
        distractors = [c for c in classes if c != answer_class]
        random.shuffle(distractors)
        options = [answer_class] + distractors[:3]
        random.shuffle(options)
        image_url = _publish(src)
        items.append({
            'qid': qid,
            'answer': answer_class,
            'image_url': image_url,
            'options': options,
            'source_file': src.name,
        })
        questions.append({
            'id': qid,
            'index': idx + 1,
            'image_url': image_url,
            'options': [option_payload(opt) for opt in options],
        })

    sid = uuid.uuid4().hex
    _prune_sessions()
    with _SESSION_LOCK:
        _SESSIONS[sid] = {
            'sub': int(user_id),
            'items': items,
            'exp': time.time() + config.QUIZ_TOKEN_TTL_SECONDS,
        }
    token = security.create_quiz_token({'sub': int(user_id), 'sid': sid})
    return {
        'token': token,
        'total': QUESTION_COUNT,
        'expires_in': config.QUIZ_TOKEN_TTL_SECONDS,
        'questions': questions,
        'ladder': ladder(),
        'rules': [
            '共 5 题，题目从清洗后测试集中随机抽取，覆盖全部 5 类硬件。',
            '每题四选一，提交后不可修改；单题限时未启用，但总用时会被记录。',
            '成绩写入个人记录，管理员可在后台查看与删除。',
        ],
    }


def option_payload(class_name: str) -> dict:
    return {
        'value': class_name,
        'label': config.CLASS_LABELS.get(class_name, class_name),
    }


def submit_quiz(user_id: int, token: str, answers: List[dict], duration_ms: int) -> dict:
    payload = security.verify_signed(token)
    if not payload or payload.get('typ') != 'quiz':
        raise ValueError('题目令牌无效或已过期，请重新开始测试')
    if int(payload.get('sub', -1)) != int(user_id):
        raise ValueError('题目令牌与当前用户不匹配')

    sid = payload.get('sid')
    _prune_sessions()
    with _SESSION_LOCK:
        session = _SESSIONS.pop(sid, None)
    if session is None or session.get('sub') != int(user_id):
        raise ValueError('题目会话已过期或已交卷，请重新开始测试')
    items = session.get('items') or []
    answer_map = {}
    for row in answers:
        if isinstance(row, dict):
            answer_map[str(row.get('id'))] = row.get('choice')
    review = []
    correct_count = 0
    for idx, item in enumerate(items, start=1):
        choice = answer_map.get(item['qid'])
        is_correct = choice == item['answer']
        correct_count += 1 if is_correct else 0
        review.append({
            'index': idx,
            'id': item['qid'],
            'image_url': item['image_url'],
            'options': [option_payload(opt) for opt in item.get('options', [])],
            'your_choice': choice,
            'your_choice_label': config.CLASS_LABELS.get(choice, choice) if choice else '未作答',
            'correct_class': item['answer'],
            'correct_label': config.CLASS_LABELS.get(item['answer'], item['answer']),
            'correct': is_correct,
            'source_file': item.get('source_file'),
        })

    total = len(items) or QUESTION_COUNT
    level = level_for(correct_count)
    verdict = random.choice(VERDICTS.get(level['code'], VERDICTS['D']))
    detail = {'questions': review, 'ladder': ladder(), 'duration_ms': duration_ms}
    created_at = utcnow_iso()

    with db.get_conn() as conn:
        cursor = conn.execute(
            'INSERT INTO quiz_attempts (user_id, score, total, level_code, level_title, '
            'verdict, duration_ms, detail_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (int(user_id), int(correct_count), int(total), level['code'], level['title'],
             verdict, int(duration_ms or 0),
             json.dumps(detail, ensure_ascii=False), created_at),
        )
        attempt_id = int(cursor.lastrowid)

    return {
        'attempt_id': attempt_id,
        'score': correct_count,
        'total': total,
        'percent': round(correct_count / float(total) * 100, 1),
        'level': level,
        'verdict': verdict,
        'review': review,
        'duration_ms': int(duration_ms or 0),
        'created_at': created_at,
        'ladder': ladder(),
    }


def _attempt_row_to_dict(row, include_detail: bool = False) -> dict:
    out = {
        'id': row['id'],
        'user_id': row['user_id'],
        'score': row['score'],
        'total': row['total'],
        'percent': round(row['score'] / float(row['total'] or 1) * 100, 1),
        'level_code': row['level_code'],
        'level_title': row['level_title'],
        'verdict': row['verdict'],
        'duration_ms': row['duration_ms'],
        'created_at': row['created_at'],
    }
    if 'username' in row.keys():
        out['username'] = row['username']
        out['display_name'] = row['display_name']
    if include_detail:
        try:
            out['detail'] = json.loads(row['detail_json'])
        except (ValueError, TypeError):
            out['detail'] = {}
    return out


def user_history(user_id: int, limit: int = 30, offset: int = 0) -> List[dict]:
    with db.get_conn() as conn:
        rows = conn.execute(
            'SELECT * FROM quiz_attempts WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?',
            (int(user_id), int(limit), int(offset)),
        ).fetchall()
    return [_attempt_row_to_dict(r) for r in rows]


def user_stats(user_id: int) -> dict:
    with db.get_conn() as conn:
        row = conn.execute(
            'SELECT COUNT(*) AS attempts, COALESCE(MAX(score), 0) AS best, '
            'COALESCE(AVG(score), 0) AS avg, COALESCE(SUM(total), 0) AS total_questions '
            'FROM quiz_attempts WHERE user_id = ?', (int(user_id),)
        ).fetchone()
        best_row = conn.execute(
            'SELECT * FROM quiz_attempts WHERE user_id = ? ORDER BY score DESC, id ASC LIMIT 1',
            (int(user_id),)
        ).fetchone()
    attempts = int(row['attempts'] or 0)
    return {
        'attempts': attempts,
        'best_score': int(row['best'] or 0),
        'best_attempt': _attempt_row_to_dict(best_row) if best_row else None,
        'avg_score': round(float(row['avg'] or 0), 2),
        'total_questions': int(row['total_questions'] or 0),
        'best_level': level_for(int(row['best'] or 0))['code'] if attempts else None,
        'history': user_history(user_id, limit=10),
    }


def get_attempt(attempt_id: int, user_id: Optional[int] = None,
                is_admin: bool = False) -> Optional[dict]:
    with db.get_conn() as conn:
        row = conn.execute(
            'SELECT a.*, u.username, u.display_name FROM quiz_attempts a '
            'JOIN users u ON u.id = a.user_id WHERE a.id = ?', (int(attempt_id),)
        ).fetchone()
    if row is None:
        return None
    if not is_admin and int(row['user_id']) != int(user_id):
        return None
    return _attempt_row_to_dict(row, include_detail=True)


def delete_attempt(attempt_id: int) -> bool:
    with db.get_conn() as conn:
        cursor = conn.execute('DELETE FROM quiz_attempts WHERE id = ?', (int(attempt_id),))
    return cursor.rowcount > 0


def clear_user_attempts(user_id: int) -> int:
    with db.get_conn() as conn:
        cursor = conn.execute('DELETE FROM quiz_attempts WHERE user_id = ?', (int(user_id),))
    return int(cursor.rowcount or 0)


def public_levels() -> dict:
    return {
        'ladder': ladder(),
        'rules': [
            '共 5 题，题目从清洗后测试集中随机抽取，覆盖全部 5 类硬件。',
            '每题四选一，提交后不可修改；总用时会被记录。',
            '成绩写入个人记录，管理员可在后台查看与删除。',
        ],
    }


def class_hint(class_name: str) -> Optional[dict]:
    """给答题结果 / 识别结果复用知识库摘要。"""
    return knowledge.class_brief(class_name)
