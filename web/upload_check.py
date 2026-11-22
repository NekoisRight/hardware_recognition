# -*- coding: utf-8 -*-
"""验证“用户上传本地图片 -> 识别”完整链路（真实 Chrome + CDP 文件注入）。

用法（需后端 :8000 与前端 :5173 已启动）：
    python web/upload_check.py
"""

import asyncio
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websockets

FRONT = 'http://127.0.0.1:5173'
API = 'http://127.0.0.1:8000/api'
DEBUG_PORT = 9335
CHROME = r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe'
SHOT_DIR = Path(__file__).resolve().parent / 'screenshots'
IMAGE = Path(__file__).resolve().parent.parent / 'hardware_images_split_v2' / 'test' / '内存条' / '内存条_107.jpg'


def api_login(username, password):
    payload = json.dumps({'username': username, 'password': password}).encode('utf-8')
    request = urllib.request.Request(f'{API}/auth/login', data=payload,
                                     headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.next_id = 0
        self.pending = {}

    async def pump(self):
        async for raw in self.ws:
            message = json.loads(raw)
            if 'id' in message:
                future = self.pending.pop(message['id'], None)
                if future and not future.done():
                    future.set_result(message)

    async def send(self, method, params=None):
        self.next_id += 1
        future = asyncio.get_event_loop().create_future()
        self.pending[self.next_id] = future
        await self.ws.send(json.dumps({'id': self.next_id, 'method': method, 'params': params or {}}))
        result = await asyncio.wait_for(future, 45)
        if 'error' in result:
            raise RuntimeError(f'{method}: {result["error"]}')
        return result.get('result', {})

    async def eval(self, expression):
        result = await self.send('Runtime.evaluate', {
            'expression': expression, 'returnByValue': True,
        })
        return result.get('result', {}).get('value')


async def wait_for(cdp, expression, timeout=40, interval=0.3):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if await cdp.eval(expression):
                return True
        except Exception:
            pass
        await asyncio.sleep(interval)
    return False


async def main():
    if not IMAGE.exists():
        print(f'测试图片不存在：{IMAGE}')
        return 1
    session = api_login('user', 'user123')
    profile = Path(os.environ.get('TEMP', 'C:\\Windows\\Temp')) / f'optic_upload_{int(time.time())}'
    process = subprocess.Popen([
        CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars',
        '--remote-allow-origins=*', f'--remote-debugging-port={DEBUG_PORT}',
        f'--user-data-dir={profile}', '--window-size=1440,1200', 'about:blank',
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        info = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{DEBUG_PORT}/json/list', timeout=2) as resp:
                    targets = json.load(resp)
                pages = [t for t in targets if t.get('type') == 'page']
                if pages:
                    info = pages[0]
                    break
            except Exception:
                time.sleep(0.25)
        async with websockets.connect(info['webSocketDebuggerUrl'], max_size=2 ** 25) as ws:
            cdp = CDP(ws)
            pump = asyncio.create_task(cdp.pump())
            await cdp.send('Page.enable')
            await cdp.send('Runtime.enable')
            await cdp.send('DOM.enable')
            await cdp.send('Emulation.setDeviceMetricsOverride', {
                'width': 1440, 'height': 1400, 'deviceScaleFactor': 1, 'mobile': False,
            })
            await cdp.send('Page.navigate', {'url': f'{FRONT}/#/detect'})
            await asyncio.sleep(1.0)
            await cdp.eval(
                'localStorage.setItem("optic_token", %s); localStorage.setItem("optic_user", %s)'
                % (json.dumps(session['token']), json.dumps(json.dumps(session['user'])))
            )
            await cdp.send('Page.reload')
            await asyncio.sleep(1.0)
            ready = await wait_for(cdp, 'document.querySelector(".primary__class") !== null', timeout=45)
            print('[1] 页面与样本识别就绪:', ready)
            if not ready:
                return 1

            document = await cdp.send('DOM.getDocument', {'depth': 1})
            node = await cdp.send('DOM.querySelector', {
                'nodeId': document['root']['nodeId'],
                'selector': 'input[type="file"]',
            })
            print('[2] 文件输入控件 nodeId:', node.get('nodeId'))
            if not node.get('nodeId'):
                return 1
            await cdp.send('DOM.setFileInputFiles', {
                'nodeId': node['nodeId'],
                'files': [str(IMAGE)],
            })
            print('[3] 已注入文件:', IMAGE.name)

            uploaded = await wait_for(
                cdp,
                'document.querySelector(".raw pre")?.textContent.includes(%s)' % json.dumps(IMAGE.name),
                timeout=60,
            )
            print('[4] 推理完成且 RAW 含上传文件名:', uploaded)
            primary = await cdp.eval('document.querySelector(".primary__class")?.innerText')
            confidence = await cdp.eval('document.querySelector(".primary__conf")?.innerText')
            boxes_default = await cdp.eval('document.querySelectorAll(".bbox").length')
            source = await cdp.eval(
                '[...document.querySelectorAll(".frame-meta__row")].find((el) => el.innerText.includes("SOURCE"))?.innerText'
            )
            preview = await cdp.eval('document.querySelector(".viewport__media img")?.src || ""')
            raw = await cdp.eval('document.querySelector(".raw pre")?.textContent || ""')
            print('[5] 识别结果:', primary, '| 置信度:', (confidence or '').replace('\n', ' '))
            print('    默认阈值 0.75 下识别框数量:', boxes_default, '| 来源:', source)
            print('    预览为本地 Blob:', str(preview).startswith('blob:'))
            print('    RAW 含文件名:', IMAGE.name in (raw or ''))

            # 主判定低于默认阈值时，下调阈值验证识别框与表格行会出现
            await cdp.eval(
                '''(() => { const s=document.querySelector('input.slider'); if(!s) return false;
                const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
                setter.call(s,'0.40'); s.dispatchEvent(new Event('input',{bubbles:true})); return true })()'''
            )
            await asyncio.sleep(0.6)
            boxes_low = await cdp.eval('document.querySelectorAll(".bbox").length')
            rows_low = await cdp.eval('document.querySelectorAll(".data-table tbody tr").length')
            print('    阈值 0.40 下识别框数量:', boxes_low, '| 表格行数:', rows_low)

            SHOT_DIR.mkdir(parents=True, exist_ok=True)
            await cdp.eval('[...document.querySelectorAll(".toast")].forEach((el) => el.click())')
            await asyncio.sleep(0.8)
            shot = await cdp.send('Page.captureScreenshot', {'format': 'png'})
            path = SHOT_DIR / '16-upload-check.png'
            path.write_bytes(base64.b64decode(shot['data']))
            print('[6] 截图:', path.relative_to(Path(__file__).resolve().parent.parent))

            ok = (
                bool(primary)
                and (boxes_low or 0) > 0
                and uploaded
                and str(preview).startswith('blob:')
                and IMAGE.name in (raw or '')
            )
            print('\n结论:', 'PASS — 用户上传图片识别链路可用' if ok else 'FAIL — 上传链路存在问题')
            pump.cancel()
            return 0 if ok else 1
    finally:
        try:
            process.terminate()
            process.wait(timeout=8)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
