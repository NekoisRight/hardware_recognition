# -*- coding: utf-8 -*-
"""一键启动 OPTIC-ARCHIVE Web 应用。

做三件事：
    1. 检查前端 dist 是否存在，不存在则尝试 npm run build；
    2. 启动 FastAPI 后端（默认 127.0.0.1:8000）；
    3. 启动前端静态服务器（默认 127.0.0.1:5173），打印登录地址。

用法：
    python web/start_all.py
    python web/start_all.py --open
    python web/start_all.py --skip-build

Ctrl+C 会同时结束后端与前端进程。
"""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent
ROOT_DIR = WEB_DIR.parent
BACKEND_DIR = WEB_DIR / 'backend'
FRONTEND_DIR = WEB_DIR / 'frontend'
DIST_DIR = FRONTEND_DIR / 'dist'

BACKEND_PORT = 8000
FRONTEND_PORT = 5173


def port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, port)) == 0


def http_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 500
    except (urllib.error.URLError, OSError):
        return False


def wait_until(predicate, timeout=40.0, interval=0.4) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def build_frontend() -> bool:
    npm = shutil.which('npm')
    if not npm:
        print('[错误] 未找到 npm，无法构建前端。请安装 Node.js 18+ 或手动构建 frontend/dist。')
        return False
    print('[构建] npm run build …')
    result = subprocess.run('npm run build', cwd=str(FRONTEND_DIR), shell=True)
    return result.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description='启动 OPTIC-ARCHIVE Web 应用')
    parser.add_argument('--open', action='store_true', help='启动后自动打开浏览器登录页')
    parser.add_argument('--skip-build', action='store_true', help='跳过前端构建检查')
    args = parser.parse_args()

    print('=' * 78)
    print(' OPTIC-ARCHIVE // 视觉识别评测终端 · 一键启动')
    print(f' 项目根目录 : {ROOT_DIR}')
    print('=' * 78)

    if not args.skip_build and not (DIST_DIR / 'index.html').exists():
        if not build_frontend():
            return 1
    if not (DIST_DIR / 'index.html').exists():
        print('[错误] 前端 dist 不存在，请先运行：cd web/frontend && npm install && npm run build')
        return 1

    if port_open('127.0.0.1', BACKEND_PORT):
        print(f'[错误] 端口 {BACKEND_PORT} 已被占用，可能后端已在运行。')
        print('       请先关闭占用进程，或直接访问 http://127.0.0.1:5173/#/login')
        return 1
    if port_open('127.0.0.1', FRONTEND_PORT):
        print(f'[错误] 端口 {FRONTEND_PORT} 已被占用，可能前端静态服务器已在运行。')
        return 1

    env = dict(os.environ)
    env.setdefault('PYTHONIOENCODING', 'utf-8')

    print(f'[后端] python web/backend/run.py --port {BACKEND_PORT}')
    backend = subprocess.Popen(
        [sys.executable, '-u', str(BACKEND_DIR / 'run.py'), '--port', str(BACKEND_PORT)],
        cwd=str(ROOT_DIR), env=env,
    )
    print(f'[前端] python -m http.server {FRONTEND_PORT} --directory dist')
    frontend = subprocess.Popen(
        [sys.executable, '-m', 'http.server', str(FRONTEND_PORT),
         '--bind', '127.0.0.1', '--directory', str(DIST_DIR)],
        cwd=str(FRONTEND_DIR), env=env,
    )

    try:
        backend_ready = wait_until(
            lambda: http_ok(f'http://127.0.0.1:{BACKEND_PORT}/api/health'), timeout=60)
        frontend_ready = wait_until(
            lambda: http_ok(f'http://127.0.0.1:{FRONTEND_PORT}/'), timeout=30)

        if not backend_ready:
            print('[错误] 后端启动失败，请查看上方日志（常见原因：端口占用 / 依赖缺失）')
            return 1
        if not frontend_ready:
            print('[错误] 前端静态服务器启动失败')
            return 1

        login_url = f'http://127.0.0.1:{FRONTEND_PORT}/#/login'
        print('\n' + '=' * 78)
        print(' 启动完成')
        print(f'   前端登录页 : {login_url}')
        print(f'   后端接口   : http://127.0.0.1:{BACKEND_PORT}/api/health')
        print(f'   Swagger    : http://127.0.0.1:{BACKEND_PORT}/docs')
        print('   账号       : admin / admin123（管理员）')
        print('                user  / user123  · guest / guest123（普通用户）')
        print('   停止服务   : Ctrl+C')
        print('=' * 78 + '\n')

        if args.open:
            webbrowser.open(login_url)

        while True:
            if backend.poll() is not None:
                print('[提示] 后端进程已退出，正在停止前端…')
                break
            if frontend.poll() is not None:
                print('[提示] 前端进程已退出，正在停止后端…')
                break
            time.sleep(0.6)
    except KeyboardInterrupt:
        print('\n[停止] 正在关闭服务…')
    finally:
        for process in (frontend, backend):
            if process.poll() is None:
                process.terminate()
        for process in (frontend, backend):
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
