# -*- coding: utf-8 -*-
"""FastAPI 应用入口：OPTIC-ARCHIVE 硬件视觉识别评测终端。"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, db, model_registry as mr, quiz as quiz_service, samples
from .routers import admin, auth, camera, knowledge, models as models_router, predict, quiz as quiz_router

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s | %(levelname)-7s | %(name)s | %(message)s')
logger = logging.getLogger('optic-archive')

config.ensure_dirs()


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    db.init_db()
    removed = quiz_service.cleanup_quiz_images()
    try:
        sample_rows = samples.ensure_samples()
        samples.ensure_class_thumbs()
    except Exception as exc:  # 样本生成失败不应阻塞 API
        sample_rows = []
        logger.warning('样本图准备失败：%s', exc)
    logger.info('数据库就绪：%s', config.DB_PATH)
    logger.info('部署模型：%s', config.MODEL_PATH)
    logger.info('预设样本：%s', len(sample_rows))
    if removed:
        logger.info('清理过期题目图片：%s 个', removed)
    logger.info('种子账号：admin / admin123 · user / user123 · guest / guest123')
    yield


app = FastAPI(
    title=config.APP_TITLE,
    version=config.APP_VERSION,
    description='电脑硬件图像识别系统的 Web 后端：登录、识别、科普、段位测试与后台管理。',
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_origin_regex=r'http://(localhost|127\.0\.0\.1)(:\d+)?',
    allow_credentials=False,
    allow_methods=['*'],
    allow_headers=['*'],
    expose_headers=['*'],
)

app.mount(config.MEDIA_PREFIX, StaticFiles(directory=str(config.MEDIA_DIR)),
          name='media')

for router in (auth.router, predict.router, models_router.router, knowledge.router,
               quiz_router.router, camera.router, admin.router):
    app.include_router(router, prefix=config.API_PREFIX)


@app.get('/')
def index():
    return {
        'name': config.APP_TITLE,
        'version': config.APP_VERSION,
        'api_prefix': config.API_PREFIX,
        'docs': '/docs',
        'frontend': 'http://127.0.0.1:5173/#/login',
        'media': config.MEDIA_PREFIX,
        'accounts': [{'username': u['username'], 'role': u['role']} for u in config.SEED_USERS],
    }


@app.get(f'{config.API_PREFIX}/health')
def health():
    return {
        'status': 'ok',
        'engine': f'ENGINE v{config.APP_VERSION}',
        'model_file': config.MODEL_PATH.name,
        'model_exists': config.MODEL_PATH.exists(),
        'deployed_key': mr.deployed_key(),
        'models_total': len(mr.public_list()),
        'test_split': str(config.TEST_SPLIT_DIR.relative_to(config.ROOT_DIR)),
        'accounts': [{'username': u['username'], 'role': u['role']} for u in config.SEED_USERS],
    }


@app.exception_handler(Exception)
async def unhandled_exception_handler(request, exc):  # pragma: no cover
    logger.exception('未处理异常：%s %s', request.method, request.url.path)
    return JSONResponse(status_code=500,
                        content={'detail': f'服务器内部错误：{exc}'})
