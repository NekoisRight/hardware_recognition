# -*- coding: utf-8 -*-
"""端到端 UI 验证：用 Chrome DevTools Protocol 驱动真实页面并截图。

前置：
    1. 后端已运行在 http://127.0.0.1:8000
    2. 前端 dist 已构建，并由静态服务器托管在 http://127.0.0.1:5173
        （python -m http.server 5173 --directory web/frontend/dist）

用法：
    python web/ui_check.py

输出：
    web/screenshots/*.png
    web/screenshots/report.json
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

ROOT = Path(__file__).resolve().parent.parent
SHOT_DIR = Path(__file__).resolve().parent / 'screenshots'
FRONT = 'http://127.0.0.1:5173'
DEBUG_PORT = 9333
CHROME_CANDIDATES = [
    r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
]

CONSOLE_ERRORS = []
CHECK_RESULTS = []


def check(name, ok, detail=''):
    CHECK_RESULTS.append({'name': name, 'ok': bool(ok), 'detail': str(detail)[:500]})
    print(('  [PASS] ' if ok else '  [FAIL] ') + name + (f' :: {detail}' if not ok else ''))


def find_chrome():
    for path in CHROME_CANDIDATES:
        if os.path.exists(path):
            return path
    raise SystemExit('未找到 Chrome / Edge，可手动修改 CHROME_CANDIDATES')


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.next_id = 0
        self.pending = {}
        self.events = []

    async def pump(self):
        async for raw in self.ws:
            message = json.loads(raw)
            if 'id' in message:
                future = self.pending.pop(message['id'], None)
                if future and not future.done():
                    future.set_result(message)
            else:
                self.events.append(message)
                method = message.get('method')
                if method == 'Runtime.exceptionThrown':
                    detail = message['params'].get('exceptionDetails', {})
                    CONSOLE_ERRORS.append(
                        f"exception: {detail.get('text')} {detail.get('exception', {}).get('description', '')}"
                    )
                elif method == 'Runtime.consoleAPICalled' and message['params'].get('type') == 'error':
                    args = message['params'].get('args', [])
                    CONSOLE_ERRORS.append(
                        'console.error: ' + ' '.join(str(a.get('value', a.get('description', ''))) for a in args)
                    )
                elif method == 'Log.entryAdded':
                    entry = message['params'].get('entry', {})
                    if entry.get('level') == 'error':
                        CONSOLE_ERRORS.append(f"log: {entry.get('text')} {entry.get('url', '')}")

    async def send(self, method, params=None):
        self.next_id += 1
        message_id = self.next_id
        future = asyncio.get_event_loop().create_future()
        self.pending[message_id] = future
        await self.ws.send(json.dumps({'id': message_id, 'method': method, 'params': params or {}}))
        response = await asyncio.wait_for(future, timeout=40)
        if 'error' in response:
            raise RuntimeError(f"{method} 失败：{response['error']}")
        return response.get('result', {})

    async def eval(self, expression, await_promise=False):
        result = await self.send('Runtime.evaluate', {
            'expression': expression,
            'returnByValue': True,
            'awaitPromise': await_promise,
        })
        return result.get('result', {}).get('value')


async def wait_for(cdp, expression, timeout=25, interval=0.25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if await cdp.eval(expression):
                return True
        except Exception:
            pass
        await asyncio.sleep(interval)
    return False


async def goto(cdp, url):
    await cdp.send('Page.navigate', {'url': url})
    await asyncio.sleep(0.6)
    await wait_for(cdp, 'document.readyState === "complete"', timeout=20)


async def screenshot(cdp, name, width=1440, height=1200, mobile=False):
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    await cdp.send('Emulation.setDeviceMetricsOverride', {
        'width': width, 'height': height, 'deviceScaleFactor': 1, 'mobile': mobile,
    })
    await cdp.eval('[...document.querySelectorAll(".toast")].forEach((el) => el.click())')
    await asyncio.sleep(0.9)
    result = await cdp.send('Page.captureScreenshot', {
        'format': 'png', 'captureBeyondViewport': False,
    })
    path = SHOT_DIR / name
    path.write_bytes(base64.b64decode(result['data']))
    print(f'  截图：{path.relative_to(ROOT)} ({width}x{height})')
    return path


async def login_ui(cdp, username, password):
    ready = await wait_for(cdp, 'document.querySelector("#login-username") !== null', timeout=20)
    if not ready:
        return False
    script = """
    (() => {
      const setValue = (selector, value) => {
        const el = document.querySelector(selector);
        if (!el) return false;
        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
        setter.call(el, value);
        el.dispatchEvent(new Event('input', { bubbles: true }));
        return true;
      };
      setValue('#login-username', %s);
      setValue('#login-password', %s);
      const button = document.querySelector('button[type="submit"]');
      if (button) { button.click(); return true; }
      return false;
    })()
    """ % (json.dumps(username), json.dumps(password))
    return bool(await cdp.eval(script))


async def click_text(cdp, text, selector='button, a'):
    script = """
    (() => {
      const target = %s;
      const nodes = [...document.querySelectorAll(%s)];
      const el = nodes.find((node) => (node.textContent || '').replace(/\\s+/g, ' ').includes(target));
      if (!el) return false;
      el.click();
      return true;
    })()
    """ % (json.dumps(text), json.dumps(selector))
    return bool(await cdp.eval(script))


async def main():
    chrome = find_chrome()
    profile = Path(os.environ.get('TEMP', 'C:\\Windows\\Temp')) / f'optic_archive_chrome_{int(time.time())}'
    profile.mkdir(parents=True, exist_ok=True)
    args = [
        chrome,
        '--headless=new',
        '--disable-gpu',
        '--no-first-run',
        '--no-default-browser-check',
        '--disable-extensions',
        '--hide-scrollbars',
        '--force-device-scale-factor=1',
        f'--remote-debugging-port={DEBUG_PORT}',
        '--remote-allow-origins=*',
        f'--user-data-dir={profile}',
        '--window-size=1440,1200',
        'about:blank',
    ]
    log_path = SHOT_DIR / 'chrome.log'
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, 'w', encoding='utf-8', errors='replace')
    process = subprocess.Popen(args, stdout=log_file, stderr=subprocess.STDOUT)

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
        if info is None:
            raise SystemExit('Chrome 调试端口未就绪')

        async with websockets.connect(info['webSocketDebuggerUrl'], max_size=32 * 1024 * 1024) as ws:
            cdp = CDP(ws)
            pump = asyncio.create_task(cdp.pump())
            await cdp.send('Page.enable')
            await cdp.send('Runtime.enable')
            await cdp.send('Log.enable')
            await cdp.send('Emulation.setDeviceMetricsOverride', {
                'width': 1440, 'height': 1200, 'deviceScaleFactor': 1, 'mobile': False,
            })

            print('== 1. 登录页 ==')
            await goto(cdp, f'{FRONT}/#/login')
            ok = await wait_for(cdp, 'document.querySelector(".login-card__title") !== null')
            check('登录页渲染', ok)
            check('登录页字体/主题', await cdp.eval('document.documentElement.dataset.theme') == 'light',
                  await cdp.eval('document.documentElement.dataset.theme'))
            await screenshot(cdp, '01-login.png', 1440, 1100)

            print('== 2. 管理员登录 -> 后台概览 ==')
            check('登录表单填入并提交', await login_ui(cdp, 'admin', 'admin123'))
            ok = await wait_for(cdp, 'location.hash.startsWith("#/admin")', timeout=30)
            check('管理员路由跳转 /admin', ok, await cdp.eval('location.hash'))
            ok = await wait_for(cdp, 'document.querySelector(".kpi__value") !== null', timeout=30)
            check('后台概览 KPI 渲染', ok)
            await asyncio.sleep(1.8)
            await screenshot(cdp, '02-admin-overview.png', 1440, 1500)
            check('可见后台标识', await cdp.eval(
                'document.body.innerText.includes("后台管理控制台") || document.body.innerText.includes("RESTRICTED ACCESS")'
            ))

            print('== 3. 用户管理 ==')
            await click_text(cdp, '用户管理')
            await asyncio.sleep(1.2)
            ok = await wait_for(cdp, 'document.querySelectorAll(".data-table tbody tr").length > 0', timeout=20)
            check('用户表格渲染', ok, await cdp.eval('document.querySelectorAll(".data-table tbody tr").length'))
            await screenshot(cdp, '03-admin-users.png', 1440, 1100)
            await click_text(cdp, '新建用户')
            await asyncio.sleep(0.5)
            check('新建用户弹窗', await cdp.eval('document.querySelector(".modal") !== null'))
            await screenshot(cdp, '04-admin-user-modal.png', 1440, 1100)
            await cdp.eval('document.querySelector(".modal__head .icon-btn")?.click()')
            await asyncio.sleep(0.3)

            print('== 4. 成绩记录 ==')
            await click_text(cdp, '成绩记录')
            await asyncio.sleep(1.2)
            ok = await wait_for(cdp, 'document.querySelectorAll(".data-table tbody tr").length > 0', timeout=20)
            check('成绩表格渲染', ok)
            await screenshot(cdp, '05-admin-scores.png', 1440, 1050)
            if ok:
                clicked = await cdp.eval(
                    '(() => { const b=[...document.querySelectorAll("button")].find(x=>x.textContent.includes("明细")); if(b){b.click();return true} return false })()'
                )
                if clicked:
                    await asyncio.sleep(0.8)
                    check('成绩明细弹窗', await cdp.eval('document.querySelector(".modal") !== null'))
                    await screenshot(cdp, '06-admin-score-detail.png', 1440, 1100)
                    await cdp.eval('document.querySelector(".modal__head .icon-btn")?.click()')

            print('== 5. 退出并以普通用户登录 ==')
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".nav__action")].find(x=>x.textContent.includes("退出")); if(b){b.click();return true} return false })()'
            )
            await asyncio.sleep(1.2)
            check('退出后回到登录页', await wait_for(cdp, 'location.hash.startsWith("#/login")', timeout=15),
                  await cdp.eval('location.hash'))
            check('普通用户登录提交', await login_ui(cdp, 'user', 'user123'))
            ok = await wait_for(cdp, 'location.hash.startsWith("#/detect")', timeout=30)
            check('普通用户跳转 /detect', ok, await cdp.eval('location.hash'))
            ok = await wait_for(cdp, 'document.querySelector(".primary__class") !== null', timeout=40)
            check('识别样本自动推理', ok)
            await asyncio.sleep(1.2)
            primary_class = await cdp.eval('document.querySelector(".primary__class")?.innerText')
            check('识别结果类别', bool(primary_class), primary_class)
            check('识别表格有行', await cdp.eval('document.querySelectorAll(".data-table tbody tr").length > 0'))
            check('识别框已绘制', await cdp.eval('document.querySelectorAll(".bbox").length > 0'),
                  await cdp.eval('document.querySelectorAll(".bbox").length'))
            await screenshot(cdp, '07-user-detect.png', 1440, 1500)

            print('== 6. 模型对比模式 ==')
            clicked = await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".mode-btn")][3]; if(b){b.click();return true} return false })()'
            )
            await asyncio.sleep(0.4)
            ok = await wait_for(cdp, 'document.querySelectorAll(".data-table tbody tr").length >= 4', timeout=40)
            check('模型对比切换', clicked and ok)
            await screenshot(cdp, '08-user-compare.png', 1440, 1200)

            print('== 6b. OCR / 轮廓分割 ==')
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".mode-btn")][1]; if(b) b.click(); return true })()'
            )
            await asyncio.sleep(2.0)
            check('OCR 模式提示与候选区域', await cdp.eval(
                'document.querySelector(".notice") !== null && document.querySelectorAll(".data-table tbody tr").length > 0'
            ))
            await screenshot(cdp, '08b-user-ocr.png', 1440, 1200)
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".mode-btn")][2]; if(b) b.click(); return true })()'
            )
            await asyncio.sleep(2.0)
            polygons = await cdp.eval('document.querySelectorAll(".seg-polygon").length')
            check('轮廓分割多边形绘制', (polygons or 0) > 0, polygons)
            await screenshot(cdp, '08c-user-segment.png', 1440, 1200)
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".mode-btn")][0]; if(b) b.click(); return true })()'
            )
            await wait_for(cdp, 'document.querySelector(".primary__class") !== null', timeout=30)

            print('== 7. 阈值滑块 ==')
            bbox_before = await cdp.eval('document.querySelectorAll(".bbox").length')
            await cdp.eval(
                '''(() => { const s=document.querySelector('input.slider'); if(!s) return false;
                const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
                setter.call(s,'0.95'); s.dispatchEvent(new Event('input',{bubbles:true})); return true })()'''
            )
            await asyncio.sleep(0.6)
            bbox_after = await cdp.eval('document.querySelectorAll(".bbox").length')
            check('阈值滑块过滤',
                  await cdp.eval('document.querySelector(".threshold-value")?.innerText.includes("0.95")')
                  and (bbox_after or 0) < (bbox_before or 0),
                  f'bbox {bbox_before} -> {bbox_after}')

            print('== 8. 段位测试全流程 ==')
            await click_text(cdp, '段位测试')
            await asyncio.sleep(1.0)
            ok = await wait_for(cdp, 'document.querySelector(".quiz-bigtitle") !== null', timeout=20)
            check('测试介绍页', ok)
            await screenshot(cdp, '09-quiz-intro.png', 1440, 1200)
            await click_text(cdp, '开始测试')
            ok = await wait_for(cdp, 'document.querySelector(".quiz-body") !== null', timeout=30)
            check('出题成功', ok)
            for index in range(5):
                clicked = await cdp.eval(
                    '(() => { const b=document.querySelector(".option-btn"); if(b){b.click();return true} return false })()'
                )
                await asyncio.sleep(0.3)
                if not clicked:
                    break
                await cdp.eval(
                    '(() => { const b=document.querySelector(".quiz-footer .btn--accent"); if(b){b.click();return true} return false })()'
                )
                await asyncio.sleep(0.6)
            ok = await wait_for(cdp, 'document.querySelector(".result-score__value") !== null', timeout=30)
            check('交卷并显示成绩', ok)
            await asyncio.sleep(1.2)
            score = await cdp.eval('document.querySelector(".result-score__value")?.innerText')
            level = await cdp.eval('document.querySelector(".result-level__code")?.innerText')
            verdict = await cdp.eval('document.querySelector(".result-verdict blockquote")?.innerText')
            check('成绩单要素完整', bool(score) and bool(level) and bool(verdict),
                  f'{score} / {level}')
            await screenshot(cdp, '10-quiz-result.png', 1440, 1500)

            print('== 9. 我的记录 ==')
            await click_text(cdp, '我的记录')
            await asyncio.sleep(1.4)
            ok = await wait_for(cdp, 'document.querySelector(".stat-tile") !== null', timeout=20)
            check('历史记录页', ok)
            await screenshot(cdp, '11-history.png', 1440, 1000)

            print('== 10. 知识库 ==')
            await click_text(cdp, '硬件知识')
            await asyncio.sleep(1.4)
            ok = await wait_for(cdp, 'document.querySelector(".knowledge-main__title") !== null', timeout=20)
            check('知识库渲染', ok)
            entries = await cdp.eval('document.querySelectorAll(".entry-card").length')
            check('知识条目 >= 3', (entries or 0) >= 3, entries)
            await screenshot(cdp, '12-knowledge.png', 1440, 1600)

            print('== 10b. 知识库检索 ==')
            await cdp.eval(
                '''(() => { const el=document.querySelector('input[type="search"]'); if(!el) return false;
                const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
                setter.call(el,'热管'); el.dispatchEvent(new Event('input',{bubbles:true})); return true })()'''
            )
            await click_text(cdp, '检索')
            hits = await wait_for(cdp, 'document.querySelector(".search-hit") !== null', timeout=20)
            check('知识检索命中', hits)
            await screenshot(cdp, '12b-knowledge-search.png', 1440, 1200)
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll("button")].find(x=>x.textContent.includes("清除")); if(b){b.click();return true} return false })()'
            )

            print('== 11. 暗房模式 ==')
            await click_text(cdp, '图像检测')
            await asyncio.sleep(1.2)
            clicked = await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".nav__action")].find(x=>x.textContent.includes("暗房模式")); if(b){b.click();return true} return false })()'
            )
            await asyncio.sleep(0.8)
            check('暗色主题切换', clicked and await cdp.eval('document.documentElement.dataset.theme') == 'dark',
                  await cdp.eval('document.documentElement.dataset.theme'))
            await screenshot(cdp, '13-dark-detect.png', 1440, 1500)

            await cdp.send('Page.reload')
            await asyncio.sleep(3.0)
            check('暗色主题持久化', await cdp.eval('document.documentElement.dataset.theme') == 'dark',
                  await cdp.eval('document.documentElement.dataset.theme'))

            # 恢复亮色，避免影响后续人工查看
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".nav__action")].find(x=>x.textContent.includes("档案模式")); if(b){b.click();return true} return false })()'
            )
            await asyncio.sleep(0.3)

            print('== 12. 未登录守卫 ==')
            await cdp.eval(
                '(() => { const b=[...document.querySelectorAll(".nav__action")].find(x=>x.textContent.includes("退出")); if(b){b.click();return true} return false })()'
            )
            await asyncio.sleep(1.0)
            check('退出登录回到登录页', await wait_for(cdp, 'location.hash === "#/login"', timeout=20),
                  await cdp.eval('location.hash'))
            await goto(cdp, f'{FRONT}/#/admin/users')
            ok = await wait_for(cdp, 'location.hash.startsWith("#/login")', timeout=20)
            check('未登录访问后台被拦截', ok, await cdp.eval('location.hash'))

            print('== 13. 移动端布局 ==')
            await cdp.send('Emulation.setDeviceMetricsOverride', {
                'width': 390, 'height': 844, 'deviceScaleFactor': 1, 'mobile': True,
            })
            await goto(cdp, f'{FRONT}/#/login')
            ok = await wait_for(cdp, 'document.querySelector(".login-card__title") !== null', timeout=20)
            check('移动端登录页渲染', ok)
            overflow = await cdp.eval(
                'JSON.stringify({sw: document.documentElement.scrollWidth, iw: innerWidth})'
            )
            check('移动端登录页无横向溢出',
                  (await cdp.eval('document.documentElement.scrollWidth <= innerWidth + 2')), overflow)
            await screenshot(cdp, '14-mobile-login.png', 390, 844, mobile=True)

            check('移动端登录提交', await login_ui(cdp, 'user', 'user123'))
            ok = await wait_for(cdp, 'document.querySelector(".primary__class") !== null', timeout=40)
            check('移动端用户端识别', ok)
            overflow = await cdp.eval(
                'JSON.stringify({sw: document.documentElement.scrollWidth, iw: innerWidth})'
            )
            check('移动端用户端无横向溢出',
                  (await cdp.eval('document.documentElement.scrollWidth <= innerWidth + 2')), overflow)
            await screenshot(cdp, '15-mobile-detect.png', 390, 844, mobile=True)

            pump.cancel()

    finally:
        try:
            process.terminate()
            process.wait(timeout=10)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
        log_file.close()

    report = {
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'frontend': FRONT,
        'checks': CHECK_RESULTS,
        'passed': sum(1 for row in CHECK_RESULTS if row['ok']),
        'failed': sum(1 for row in CHECK_RESULTS if not row['ok']),
        'console_errors': CONSOLE_ERRORS,
    }
    (SHOT_DIR / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    print('\n' + '=' * 70)
    print(f"通过 {report['passed']} 项，失败 {report['failed']} 项，控制台错误 {len(CONSOLE_ERRORS)} 条")
    for row in CHECK_RESULTS:
        if not row['ok']:
            print('  FAIL:', row['name'], row['detail'])
    for error in CONSOLE_ERRORS:
        print('  CONSOLE:', error[:300])
    print('=' * 70)
    return 0 if report['failed'] == 0 and not CONSOLE_ERRORS else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
