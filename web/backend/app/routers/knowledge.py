# -*- coding: utf-8 -*-
"""硬件科普知识库接口。"""

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import knowledge
from ..deps import get_current_user

router = APIRouter(tags=['knowledge'])


@router.get('/knowledge')
def overview(user=Depends(get_current_user)):
    return knowledge.overview()


@router.get('/knowledge/search')
def search(q: str = Query('', max_length=64), limit: int = Query(20, ge=1, le=50),
           user=Depends(get_current_user)):
    return {'query': q, 'hits': knowledge.search(q, limit)}


@router.get('/knowledge/{class_name}')
def detail(class_name: str, user=Depends(get_current_user)):
    data = knowledge.class_detail(class_name)
    if data is None:
        raise HTTPException(status_code=404, detail=f'没有该硬件的科普条目：{class_name}')
    return data
