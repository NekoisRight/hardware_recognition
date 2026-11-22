# -*- coding: utf-8 -*-
"""服务端摄像头接口。"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from .. import camera
from ..deps import get_current_user

router = APIRouter(tags=['camera'])


@router.get('/camera/status')
def status(user=Depends(get_current_user)):
    return camera.camera_service.status()


@router.post('/camera/open')
def open_camera(index: int = 0, user=Depends(get_current_user)):
    try:
        return camera.camera_service.open(index)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post('/camera/close')
def close_camera(user=Depends(get_current_user)):
    return camera.camera_service.close()


@router.get('/camera/frame')
def frame(user=Depends(get_current_user)):
    try:
        data = camera.camera_service.read_jpeg()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return Response(content=data, media_type='image/jpeg',
                    headers={'Cache-Control': 'no-store, max-age=0'})
