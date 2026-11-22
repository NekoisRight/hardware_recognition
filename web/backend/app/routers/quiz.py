# -*- coding: utf-8 -*-
"""硬件辨识小游戏接口。"""

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import quiz
from ..deps import get_current_user
from ..schemas import QuizSubmit

router = APIRouter(tags=['quiz'])


@router.get('/quiz/meta')
def meta():
    data = quiz.public_levels()
    data['question_count'] = quiz.QUESTION_COUNT
    data['levels'] = data.pop('ladder')
    return data


@router.get('/quiz/start')
def start(user=Depends(get_current_user)):
    try:
        return quiz.build_quiz(int(user['id']))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post('/quiz/submit')
def submit(body: QuizSubmit, user=Depends(get_current_user)):
    try:
        return quiz.submit_quiz(int(user['id']), body.token,
                                [a.model_dump() for a in body.answers], body.duration_ms)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get('/quiz/history')
def history(limit: int = Query(30, ge=1, le=100),
            offset: int = Query(0, ge=0),
            user=Depends(get_current_user)):
    rows = quiz.user_history(int(user['id']), limit=limit, offset=offset)
    return {'attempts': rows, 'total': len(rows)}


@router.get('/quiz/stats')
def stats(user=Depends(get_current_user)):
    return quiz.user_stats(int(user['id']))


@router.get('/quiz/attempt/{attempt_id}')
def attempt(attempt_id: int, user=Depends(get_current_user)):
    data = quiz.get_attempt(attempt_id, int(user['id']), is_admin=user['role'] == 'admin')
    if data is None:
        raise HTTPException(status_code=404, detail='成绩不存在或无权查看')
    return data
