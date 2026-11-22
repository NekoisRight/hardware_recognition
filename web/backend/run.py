# -*- coding: utf-8 -*-
"""启动 FastAPI 后端。

用法（任意目录均可）：
    python web/backend/run.py
    python web/backend/run.py --port 8000 --reload
"""

import argparse
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parents[1]
sys.path.insert(0, str(BACKEND_DIR))
os.chdir(ROOT_DIR)

import uvicorn  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description='OPTIC-ARCHIVE 后端')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--reload', action='store_true', help='开发模式热重载')
    args = parser.parse_args()

    print('=' * 78)
    print(' OPTIC-ARCHIVE // 视觉识别评测终端 · FastAPI')
    print(f' 项目根目录 : {ROOT_DIR}')
    print(f' 接口地址   : http://{args.host}:{args.port}')
    print(f' 接口文档   : http://{args.host}:{args.port}/docs')
    print(' 登录账号   : admin / admin123（管理员） · user / user123 · guest / guest123')
    print('=' * 78)

    uvicorn.run('app.main:app', host=args.host, port=args.port,
                reload=args.reload, log_level='info')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
