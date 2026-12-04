# -*- coding: utf-8 -*-
"""模型管理 / 模型选择 专用 UI 验证（真实 Chrome + CDP）。

前置：
    1. 后端已运行在 http://127.0.0.1:8000
    2. 前端 dist 已构建，并由静态服务器托管在 http://127.0.0.1:5173

用法：
    python web/model_ui_check.py

输出：
    web/screenshots/17-admin-models.png
    web/screenshots/18-user-model-select.png
"""

import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websockets

import ui_check
from ui_check import (CDP, CONSOLE_ERRORS, FRONT, ROOT, SHOT_DIR, check,
                      click_text, find_chrome, goto, login_ui,
                      screenshot, wait_for)

DEBUG_PORT = 9336


async def wait_route(cdp, fragment, timeout=25):
    return await wait_for(
        cdp, f'location.hash.startsWith({json.dumps(fragment)})', timeout=timeout)


async def main():
    chrome = find_chrome()
    profile = Path(os.environ.get('TEMP', 'C:\\Windows\\Temp')) / (
        f'optic_archive_models_{int(time.time())}')
    profile.mkdir(parents=True, exist_ok=True)
    args = [
        chrome, '--headless=new', '--disable-gpu', '--no-first-run',
        '--no-default-browser-check', '--disable-extensions', '--hide-scrollbars',
        '--force-device-scale-factor=1',
        f'--remote-debugging-port={DEBUG_PORT}',
        '--remote-allow-origins=*', f'--user-data-dir={profile}',
        '--window-size=1440,1200', 'about:blank',
    ]
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    log_file = open(SHOT_DIR / 'chrome_models.log', 'w', encoding='utf-8',
                    errors='replace')
    process = subprocess.Popen(args, stdout=log_file, stderr=subprocess.STDOUT)

    try:
        info = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(
                        f'http://127.0.0.1:{DEBUG_PORT}/json/list', timeout=2) as resp:
                    targets = json.load(resp)
                pages = [t for t in targets if t.get('type') == 'page']
                if pages:
                    info = pages[0]
                    break
            except Exception:
                time.sleep(0.25)
        if info is None:
            raise SystemExit('Chrome 调试端口未就绪')

        async with websockets.connect(info['webSocketDebuggerUrl'],
                                      max_size=32 * 1024 * 1024) as ws:
            cdp = CDP(ws)
            pump = asyncio.create_task(cdp.pump())
            await cdp.send('Page.enable')
            await cdp.send('Runtime.enable')
            await cdp.send('Log.enable')
            await cdp.send('Emulation.setDeviceMetricsOverride', {
                'width': 1440, 'height': 1200, 'deviceScaleFactor': 1,
                'mobile': False,
            })

            print('== 1. 管理员登录 ==')
            await goto(cdp, f'{FRONT}/#/login')
            check('登录页渲染', await wait_for(
                cdp, 'document.querySelector("#login-username") !== null'))
            check('管理员登录提交', await login_ui(cdp, 'admin', 'admin123'))
            check('进入后台', await wait_route(cdp, '#/admin'))

            print('== 2. 模型管理页 ==')
            clicked = await click_text(cdp, '模型管理')
            check('打开模型管理页', clicked)
            ok = await wait_route(cdp, '#/admin/models')
            check('路由 /admin/models', ok, await cdp.eval('location.hash'))
            ok = await wait_for(
                cdp, 'document.querySelector(".page-title") !== null', timeout=30)
            title = await cdp.eval('document.querySelector(".page-title")?.innerText')
            check('页面标题', ok and '模型' in (title or ''), title)
            kpis = await cdp.eval('document.querySelectorAll(".kpi").length')
            check('KPI 卡片', (kpis or 0) >= 4, kpis)
            rows = await cdp.eval('document.querySelectorAll(".data-table tbody tr").length')
            check('模型表格 >= 7 行', (rows or 0) >= 7, rows)
            body_text = await cdp.eval('document.body.innerText') or ''
            for key in ('student_basic_cnn', 'student_distill_mnv3',
                        'alexnet_hardware'):
                check(f'清单展示 {key}', key in body_text)
            await screenshot(cdp, '17-admin-models.png', 1440, 1300)

            print('== 3. 上传模型弹窗 ==')
            check('打开上传弹窗', await click_text(cdp, '上传模型'))
            ok = await wait_for(cdp, 'document.querySelector(".modal") !== null', timeout=10)
            check('上传弹窗渲染', ok)
            await screenshot(cdp, '17b-admin-upload-modal.png', 1440, 1200)
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".modal button")]'
                '.find((n)=>(n.textContent||"").includes("取消")); if(b){b.click();return true}'
                ' return false })()')
            await asyncio.sleep(0.4)

            print('== 4. 普通用户模型选择器 ==')
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".nav__action")]'
                '.find((x)=>(x.textContent||"").includes("退出")); if(b){b.click();return true}'
                ' return false })()')
            await asyncio.sleep(1.2)
            check('退出后回到登录页',
                  await wait_for(cdp, 'location.hash.startsWith("#/login")', timeout=15),
                  await cdp.eval('location.hash'))
            CONSOLE_ERRORS.clear()
            check('普通用户登录提交', await login_ui(cdp, 'user', 'user123'))
            check('进入识别页', await wait_route(cdp, '#/detect'))
            ok = await wait_for(cdp, 'document.querySelector(".control-block select.select") !== null',
                                timeout=30)
            check('模型选择器存在', ok)
            options = await cdp.eval(
                '[...document.querySelectorAll(".control-block select.select option")]'
                '.map((o)=>o.value)')
            check('选择器包含新增模型',
                  {'alexnet_hardware', 'student_basic_cnn',
                   'student_distill_mnv3'} <= set(options or []),
                  options)
            default_key = await cdp.eval(
                'document.querySelector(".control-block select.select")?.value')
            check('默认选中部署模型', default_key == 'student_kd_mnv3', default_key)

            switched = await cdp.eval(
                '''(() => { const s=document.querySelector('.control-block select.select');
                if(!s) return false;
                const setter=Object.getOwnPropertyDescriptor(
                    window.HTMLSelectElement.prototype,'value').set;
                setter.call(s,'alexnet_hardware');
                s.dispatchEvent(new Event('change',{bubbles:true})); return true })()''')
            check('切换到 AlexNet', switched)
            ok = await wait_for(
                cdp, '(document.querySelector(".control-block .control-title b")'
                     '?.innerText || "").toLowerCase() === "alexnet"',
                timeout=60)
            check('识别页显示 AlexNet 架构', ok,
                  await cdp.eval('document.querySelector(".control-block .control-title b")?.innerText'))
            ok = await wait_for(cdp, 'document.querySelector(".primary__class") !== null',
                                timeout=60)
            check('AlexNet 推理返回结果', ok,
                  await cdp.eval('document.querySelector(".primary__class")?.innerText'))
            await screenshot(cdp, '18-user-model-select.png', 1440, 1500)

            pump.cancel()
    finally:
        try:
            process.terminate()
        except Exception:
            pass
        log_file.close()

    passed = len(ui_check.CHECK_RESULTS) - sum(
        1 for row in ui_check.CHECK_RESULTS if not row['ok'])
    failed = [row for row in ui_check.CHECK_RESULTS if not row['ok']]
    print('\n' + '=' * 70)
    print(f'通过 {len(ui_check.CHECK_RESULTS) - len(failed)} 项，失败 {len(failed)} 项，'
          f'控制台错误 {len(CONSOLE_ERRORS)} 条')
    for row in failed:
        print('  FAIL:', row['name'], '::', row['detail'])
    for err in CONSOLE_ERRORS:
        print('  console:', err[:300])
    print('=' * 70)
    return 0 if not failed and not CONSOLE_ERRORS else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))