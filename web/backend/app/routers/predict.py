# -*- coding: utf-8 -*-
"""识别接口：上传 / 摄像头帧 / 预设样本 / 模型对比。"""

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile

from .. import config, db, knowledge, model_registry as mr, samples as samples_service, vision
from ..deps import get_current_user
from ..schemas import SamplePredictRequest
from ..utils import format_bytes

router = APIRouter(tags=['predict'])

ALLOWED_MODES = {'detect', 'ocr', 'segment', 'compare'}


def _check_mode(mode: str) -> str:
    mode = (mode or 'detect').lower()
    if mode not in ALLOWED_MODES:
        raise HTTPException(status_code=400, detail=f'未知识别模式：{mode}')
    return mode


def _attach_knowledge(payload: dict) -> dict:
    primary = payload.get('primary') or {}
    class_name = primary.get('class')
    if not class_name and payload.get('consensus'):
        class_name = payload['consensus'].get('class')
    if class_name:
        payload['knowledge'] = knowledge.class_brief(class_name)
    return payload


def _log(payload: dict, user_id: int, source: str) -> None:
    primary = payload.get('primary') or {}
    top1 = primary.get('class')
    confidence = primary.get('confidence')
    if payload.get('mode') == 'compare':
        consensus = payload.get('consensus') or {}
        top1 = consensus.get('class') or (payload.get('models') or [{}])[0].get('top1')
        confidence = (payload.get('models') or [{}])[0].get('confidence')
    db.add_detection_log(user_id, payload.get('mode', 'detect'), source,
                         top1, confidence, payload.get('latency_ms'))


async def _read_upload(file: UploadFile) -> bytes:
    raw = await file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(raw) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413,
                            detail=f'文件过大，上限 {format_bytes(config.MAX_UPLOAD_BYTES)}')
    return raw


@router.get('/model/info')
def model_info():
    meta = vision.registry.deployed_meta()
    counts = {}
    for class_name in config.CLASS_NAMES:
        folder = config.TEST_SPLIT_DIR / class_name
        counts[class_name] = len([p for p in folder.iterdir()
                                  if p.is_file()]) if folder.is_dir() else 0
    return {
        'model': meta,
        'deployed_key': vision.registry.deployed_key(),
        'models': mr.public_list(enabled_only=True),
        'architectures': mr.ARCH_CHOICES,
        'classes': [
            {'name': name, 'label': config.CLASS_LABELS.get(name, name),
             'accent': config.CLASS_ACCENTS.get(name, '#18181B')}
            for name in meta.get('class_names', config.CLASS_NAMES)
        ],
        'modes': [
            {'value': key, 'label': label} for key, label in vision.MODE_LABELS.items()
        ],
        'compare_models': vision.registry.available_specs(),
        'dataset': {
            'split': 'hardware_images_split_v2/test',
            'total': sum(counts.values()),
            'per_class': counts,
            'protocol': '清洗后无泄漏测试集（按重复簇划分）',
        },
        'metrics_table': {
            spec['key']: vision.registry.metric_for(spec['key'])
            for spec in mr.specs()
        },
        'limits': {
            'supports': ['JPEG', 'PNG', 'WEBP', 'BMP'],
            'max_upload_mb': round(config.MAX_UPLOAD_BYTES / (1024 * 1024), 1),
            'max_side_px': config.MAX_IMAGE_SIDE,
            'device': 'CPU',
            'precision': 'FP32',
        },
        'engine': f'ENGINE v{config.APP_VERSION}',
    }


@router.get('/samples')
def list_samples():
    rows = samples_service.load_manifest()
    return {'samples': rows, 'total': len(rows)}


@router.post('/predict')
async def predict_upload(file: UploadFile = File(...),
                         mode: str = Form('detect'),
                         model_key: str = Form(''),
                         user=Depends(get_current_user)):
    mode = _check_mode(mode)
    raw = await _read_upload(file)
    try:
        payload = vision.read_image(raw, file.filename or 'upload')
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        result = vision.predict(payload, mode=mode, source='upload',
                                model_key=model_key or None)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'推理失败：{exc}')
    _attach_knowledge(result)
    _log(result, int(user['id']), 'upload')
    return result


@router.post('/predict/frame')
async def predict_frame(request: Request,
                        mode: str = Query('detect'),
                        model_key: str = Query(''),
                        user=Depends(get_current_user)):
    mode = _check_mode(mode)
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=400, detail='空帧：没有收到图像数据')
    if len(raw) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail='帧过大')
    try:
        payload = vision.read_image(raw, 'camera-frame.jpg')
        result = vision.predict(payload, mode=mode, source='camera',
                                model_key=model_key or None)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'推理失败：{exc}')
    _attach_knowledge(result)
    _log(result, int(user['id']), 'camera')
    return result


@router.post('/predict/sample')
def predict_sample(body: SamplePredictRequest, user=Depends(get_current_user)):
    mode = _check_mode(body.mode)
    row = samples_service.get_sample(body.sample_id)
    if row is None:
        raise HTTPException(status_code=404, detail='样本不存在')
    path = samples_service.sample_path(row)
    if not path.exists():
        raise HTTPException(status_code=404, detail='样本文件缺失，请重新生成样本')
    try:
        payload = vision.open_image_path(path)
        result = vision.predict(payload, mode=mode, source='sample',
                                model_key=body.model_key or None)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'推理失败：{exc}')
    result['sample'] = row
    _attach_knowledge(result)
    _log(result, int(user['id']), 'sample')
    return result


@router.post('/predict/compare')
async def predict_compare(file: UploadFile = File(...),
                          user=Depends(get_current_user)):
    raw = await _read_upload(file)
    try:
        payload = vision.read_image(raw, file.filename or 'upload')
        result = vision.predict(payload, mode='compare', source='upload')
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'对比推理失败：{exc}')
    _attach_knowledge(result)
    _log(result, int(user['id']), 'compare')
    return result
