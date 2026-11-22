# -*- coding: utf-8 -*-
"""布局诊断：检查是否存在横向溢出，并输出关键元素的位置/宽度。"""

import asyncio
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

import websockets

FRONT = 'http://127.0.0.1:5173'
API = 'http://127.0.0.1:8000/api'
DEBUG_PORT = 9334
CHROME = r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe'

DIAG = r"""
(() => {
  const rect = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height),
            padL: cs.paddingLeft, padR: cs.paddingRight, maxW: cs.maxWidth, ml: cs.marginLeft};
  };
  return JSON.stringify({
    innerWidth, innerHeight, scrollX, scrollY,
    docScrollW: document.documentElement.scrollWidth,
    docClientW: document.documentElement.clientWidth,
    bodyScrollW: document.body.scrollWidth,
    visualScale: window.visualViewport ? window.visualViewport.scale : null,
    container: rect('.container'),
    masthead: rect('.masthead'),
    brand: rect('.brand'),
    nav: rect('.nav'),
    hero: rect('.hero-grid'),
    heroTitle: rect('.hero-title'),
    spec: rect('.spec-sheet'),
    workbench: rect('.workbench'),
    banner: rect('.admin-banner__inner'),
    adminTitle: rect('.admin-title'),
    adminNote: rect('.admin-note'),
    headerRect: rect('.site-header'),
  });
})()
"""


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
        return (await asyncio.wait_for(future, 30)).get('result', {})

    async def eval(self, expression):
        result = await self.send('Runtime.evaluate', {
            'expression': expression, 'returnByValue': True,
        })
        return result.get('result', {}).get('value')


def api_login(username, password):
    payload = json.dumps({'username': username, 'password': password}).encode('utf-8')
    request = urllib.request.Request(f'{API}/auth/login', data=payload,
                                     headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


async def main():
    admin = api_login('admin', 'admin123')
    profile = Path(os.environ.get('TEMP', 'C:\\Windows\\Temp')) / 'optic_measure_chrome'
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
            task = asyncio.create_task(cdp.pump())
            await cdp.send('Page.enable')
            await cdp.send('Runtime.enable')
            for width in (1440, 1280):
                await cdp.send('Emulation.setDeviceMetricsOverride', {
                    'width': width, 'height': 1000, 'deviceScaleFactor': 1, 'mobile': False,
                })
                for path in ('/login', '/detect', '/admin/overview'):
                    await cdp.send('Page.navigate', {'url': f'{FRONT}/#/login'})
                    await asyncio.sleep(0.6)
                    await cdp.eval(
                        'localStorage.setItem("optic_token", %s); localStorage.setItem("optic_user", %s)'
                        % (json.dumps(admin['token']), json.dumps(json.dumps(admin['user'])))
                    )
                    await cdp.eval('location.hash = %s' % json.dumps('#' + path))
                    await asyncio.sleep(0.2)
                    await cdp.send('Page.reload')
                    await asyncio.sleep(3.5)
                    raw = await cdp.eval(DIAG)
                    data = json.loads(raw)
                    print(f'--- {path} @ {width}px ---')
                    for key in ('innerWidth', 'docScrollW', 'docClientW', 'bodyScrollW', 'scrollX',
                                'container', 'masthead', 'nav', 'hero', 'heroTitle', 'spec',
                                'workbench', 'banner', 'adminTitle'):
                        print(f'  {key}: {data.get(key)}')
            task.cancel()
    finally:
        process.terminate()
        try:
            process.wait(timeout=8)
        except Exception:
            process.kill()


if __name__ == '__main__':
    asyncio.run(main())
