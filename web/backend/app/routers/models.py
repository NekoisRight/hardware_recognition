# -*- coding: utf-8 -*-
"""模型管理接口：模型清单、部署切换、启停、上传注册、删除与重载。

权限约定：
    - GET /models、GET /models/{key}：所有已登录用户可读（识别页模型选择器）；
    - /admin/models/*：仅管理员可写。
"""

import time

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from .. import model_registry as mr, vision
from ..deps import get_current_user, require_admin
from ..schemas import ModelUpdate
from ..utils import utcnow_iso

router = APIRouter(tags=['models'])

ALLOWED_EXT = ('.pth', '.pt')


def _detail(key: str) -> dict:
    try:
        return mr.detail(key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get('/models')
def list_models(user=Depends(get_current_user)):
    data = mr.summary()
    data['engine'] = 'MODEL REGISTRY'
    data['generated_at'] = utcnow_iso()
    return data


@router.get('/models/{key}')
def model_detail(key: str, user=Depends(get_current_user)):
    return _detail(key)


@router.post('/admin/models/{key}/deploy')
def deploy_model(key: str, admin=Depends(require_admin)):
    try:
        spec = mr.deploy(key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {'ok': True, 'deployed_key': spec['key'],
            'model': mr.detail(spec['key'])['spec'],
            'message': f'已部署：{spec.get("name") or spec["key"]}'}


@router.patch('/admin/models/{key}')
def update_model(key: str, body: ModelUpdate, admin=Depends(require_admin)):
    try:
        spec = None
        if body.enabled is not None:
            spec = mr.set_enabled(key, body.enabled)
        if body.name is not None or body.note is not None:
            spec = mr.update_meta(key, body.name, body.note)
        if spec is None:
            spec = mr.detail(key)['spec']
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {'ok': True, 'model': spec}


@router.post('/admin/models/upload')
async def upload_model(file: UploadFile = File(...),
                       key: str = Form(...),
                       name: str = Form(''),
                       arch: str = Form('hardware_cnn'),
                       img_size: int = Form(128),
                       note: str = Form(''),
                       admin=Depends(require_admin)):
    filename = file.filename or 'model.pth'
    if not filename.lower().endswith(ALLOWED_EXT):
        raise HTTPException(status_code=400, detail='只支持 .pth / .pt 模型文件')
    raw = await file.read(mr.MAX_MODEL_BYTES + 1)
    if len(raw) > mr.MAX_MODEL_BYTES:
        raise HTTPException(status_code=413, detail='模型文件过大，上限 256 MB')
    try:
        spec = mr.register_upload(raw, filename, key, name, arch, img_size, note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f'模型校验失败：{exc}')
    vision.registry.clear_cache()
    return {'ok': True, 'model': spec,
            'message': f'模型已上传并登记：{spec["key"]}'}


@router.delete('/admin/models/{key}')
def delete_model(key: str, admin=Depends(require_admin)):
    try:
        result = mr.delete(key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    vision.registry.clear_cache()
    return {'ok': True, **result}


@router.post('/admin/models/reload')
def reload_models(admin=Depends(require_admin)):
    mr.reload()
    vision.registry.clear_cache()
    return {'ok': True, 'models': mr.public_list(),
            'deployed_key': mr.deployed_key(),
            'message': '模型注册表与推理缓存已重载'}