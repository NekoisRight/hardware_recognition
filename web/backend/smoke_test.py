# -*- coding: utf-8 -*-
"""端到端冒烟测试（后端）：登录、识别、知识库、测试、管理 CRUD。

用法：
    python web/backend/smoke_test.py
    python web/backend/smoke_test.py --base http://127.0.0.1:8000

只依赖标准库 + requests（项目根 requirements.txt 已包含 requests）。
测试会创建并删除临时用户 tmp_qa_*，不会修改种子账号密码。
"""

import argparse
import json
import sys
import time
import uuid

import requests

BASE = 'http://127.0.0.1:8000'
API = BASE + '/api'
PASS, FAIL = [], []


def check(name, condition, detail=''):
    if condition:
        PASS.append(name)
        print(f'  [PASS] {name}')
    else:
        FAIL.append(f'{name} :: {detail}')
        print(f'  [FAIL] {name} :: {detail}')


def req(method, path, token=None, **kwargs):
    headers = kwargs.pop('headers', {})
    if token:
        headers['Authorization'] = f'Bearer {token}'
    url = path if path.startswith('http') else API + path
    return requests.request(method, url, headers=headers, timeout=120, **kwargs)


def login(username, password):
    r = req('POST', '/auth/login', json={'username': username, 'password': password})
    if r.status_code != 200:
        raise SystemExit(f'登录失败 {username}: {r.status_code} {r.text}')
    return r.json()


def main():
    global BASE, API
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default=BASE)
    parser.add_argument('--image', default='')
    args = parser.parse_args()
    BASE = args.base.rstrip('/')
    API = BASE + '/api'

    print('=' * 70)
    print(' OPTIC-ARCHIVE 后端冒烟测试')
    print('=' * 70)

    # 1. 健康 + 登录
    r = req('GET', '/health')
    check('health', r.status_code == 200 and r.json().get('status') == 'ok', r.text[:200])
    admin = login('admin', 'admin123')
    user = login('user', 'user123')
    admin_token, user_token = admin['token'], user['token']
    check('admin 角色', admin['user']['role'] == 'admin', str(admin['user']))
    check('普通用户角色', user['user']['role'] == 'user', str(user['user']))
    check('管理员跳转 /admin', admin['redirect'] == '/admin')
    check('用户跳转 /', user['redirect'] == '/')

    r = req('GET', '/auth/me', admin_token)
    check('auth/me', r.status_code == 200 and r.json()['user']['username'] == 'admin', r.text[:200])
    r = req('GET', '/auth/me')
    check('未登录 401', r.status_code == 401, str(r.status_code))

    # 2b. 服务端摄像头（有设备则开关，无设备则应优雅返回 503）
    r = req('POST', '/camera/open', admin_token)
    check('服务端摄像头接口',
          r.status_code in (200, 503),
          f'{r.status_code} {r.text[:160]}')
    if r.status_code == 200:
        r = req('GET', '/camera/frame', admin_token)
        check('摄像头取帧', r.status_code == 200 and r.headers.get('content-type', '').startswith('image/'),
              f'{r.status_code} {r.headers.get("content-type")}')
        r = req('POST', '/camera/close', admin_token)
        check('关闭摄像头', r.status_code == 200 and r.json().get('opened') is False, r.text[:160])
    else:
        print('    无可用摄像头，接口返回 503（预期降级行为）')

    # 3. 模型信息 / 样本
    r = req('GET', '/model/info')
    info = r.json() if r.status_code == 200 else {}
    check('model/info', r.status_code == 200 and info['model']['status'] == 'ready',
          r.text[:200])
    check('类别为 5 类', len(info.get('classes', [])) == 5, str(info.get('classes')))
    r = req('GET', '/samples')
    samples = r.json().get('samples', []) if r.status_code == 200 else []
    check('3 个预设样本', len(samples) == 3, str(samples))
    print('    部署模型:', info.get('model', {}).get('name'),
          '| 类别:', [c['name'] for c in info.get('classes', [])])
    print('    样本:', [s['id'] + ':' + s['class'] for s in samples])

    # 3. 识别（样本 + 上传 + 摄像头帧）
    for mode in ('detect', 'ocr', 'segment', 'compare'):
        r = req('POST', '/predict/sample', user_token,
                json={'sample_id': samples[0]['id'], 'mode': mode})
        ok = r.status_code == 200
        data = r.json() if ok else {}
        if mode == 'detect':
            check('detect 返回主结果', ok and data.get('primary', {}).get('class'),
                  r.text[:300])
            check('detect 返回识别框', ok and len(data.get('detections', [])) > 0,
                  str(data.get('detections'))[:200])
            check('detect 返回知识摘要', ok and bool(data.get('knowledge')),
                  str(data.get('knowledge'))[:200])
        elif mode == 'compare':
            check('compare 返回全部启用模型', ok and len(data.get('models', [])) >= 4,
                  r.text[:300])
            print('    对比:', [(m.get('label'), m.get('top1'), m.get('confidence'))
                              for m in data.get('models', [])])
        else:
            check(f'{mode} 模式可用', ok, r.text[:300])

    image_path = args.image
    if not image_path:
        import os
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        candidates = sorted((root / 'hardware_images_split_v2' / 'test' / 'GPU').glob('*.jpg'))
        image_path = str(candidates[0]) if candidates else ''
    if image_path:
        with open(image_path, 'rb') as fh:
            r = req('POST', '/predict', user_token,
                    files={'file': ('test.jpg', fh, 'image/jpeg')},
                    data={'mode': 'detect'})
        data = r.json() if r.status_code == 200 else {}
        check('上传识别', r.status_code == 200 and data.get('primary'),
              r.text[:300])
        if data.get('primary'):
            print('    上传结果:', data['primary']['class'],
                  f"{data['primary']['confidence_pct']}%",
                  '| bbox:', data['detections'][0]['bbox'])
            check('上传识别耗时', data.get('latency_ms', 0) > 0)
            with open(image_path, 'rb') as fh:
                raw = fh.read()
            r = req('POST', '/predict/frame?mode=detect', user_token,
                    data=raw, headers={'Content-Type': 'image/jpeg'})
            check('摄像头帧识别', r.status_code == 200, r.text[:300])

    # 4. 知识库
    r = req('GET', '/knowledge', user_token)
    knowledge = r.json() if r.status_code == 200 else {}
    check('知识库概览', r.status_code == 200 and len(knowledge.get('classes', [])) == 5,
          r.text[:200])
    total_entries = sum(c['entry_count'] for c in knowledge.get('classes', []))
    check('每类至少 3 条 wiki', all(c['entry_count'] >= 3 for c in knowledge['classes'])
          if knowledge.get('classes') else False, f'total={total_entries}')
    r = req('GET', '/knowledge/CPU', user_token)
    check('CPU 知识详情', r.status_code == 200 and len(r.json().get('entries', [])) >= 3,
          r.text[:200])
    r = req('GET', '/knowledge/search?q=热管', user_token)
    check('知识检索', r.status_code == 200 and len(r.json().get('hits', [])) > 0,
          r.text[:200])

    # 5. 测试流程
    r = req('GET', '/quiz/start', user_token)
    quiz_data = r.json() if r.status_code == 200 else {}
    check('出题 5 题', r.status_code == 200 and len(quiz_data.get('questions', [])) == 5,
          r.text[:300])
    questions = quiz_data.get('questions', [])
    if questions:
        check('每题 4 个选项', all(len(q['options']) == 4 for q in questions))
        answers = []
        for q in questions:
            options = q['options']
            # 测试固定选第一个选项，分数不重要，验证流程与落库
            answers.append({'id': q['id'], 'choice': options[0]['value']})
        r = req('POST', '/quiz/submit', user_token,
                json={'token': quiz_data['token'], 'answers': answers,
                      'duration_ms': 12345})
        result = r.json() if r.status_code == 200 else {}
        check('提交判分', r.status_code == 200 and 'score' in result, r.text[:300])
        if result:
            check('等级与极客评价', bool(result.get('level', {}).get('code'))
                  and bool(result.get('verdict')), str(result)[:300])
            check('逐题复盘', len(result.get('review', [])) == 5)
            attempt_id = result['attempt_id']
            print('    得分:', result['score'], '/', result['total'],
                  '| 等级:', result['level']['code'], result['level']['title'],
                  '| 评价:', result['verdict'][:24], '…')
            r = req('GET', f'/quiz/attempt/{attempt_id}', user_token)
            check('成绩详情', r.status_code == 200)
            r = req('GET', f'/quiz/attempt/{attempt_id}', admin_token)
            check('管理员可查看用户成绩', r.status_code == 200)
            r = req('GET', '/quiz/history', user_token)
            check('个人成绩记录', r.status_code == 200 and len(r.json()['attempts']) > 0)
    else:
        attempt_id = None

    # 6. 权限隔离
    r = req('GET', '/admin/users', user_token)
    check('普通用户访问管理接口 403', r.status_code == 403, str(r.status_code))
    r = req('GET', '/admin/overview', admin_token)
    check('管理员概览', r.status_code == 200 and 'kpi' in r.json(), r.text[:200])

    # 7. 管理员用户 CRUD
    tmp_name = 'tmp_qa_' + uuid.uuid4().hex[:6]
    r = req('POST', '/admin/users', admin_token,
            json={'username': tmp_name, 'password': 'qa123456',
                  'display_name': '冒烟测试', 'role': 'user'})
    check('新建用户', r.status_code == 201, r.text[:300])
    tmp_id = r.json().get('user', {}).get('id') if r.status_code == 201 else None
    if tmp_id:
        r = req('POST', '/admin/users', admin_token,
                json={'username': tmp_name, 'password': 'qa123456'})
        check('重复用户名被拒', r.status_code == 409, str(r.status_code))
        r = req('PUT', f'/admin/users/{tmp_id}', admin_token,
                json={'display_name': '冒烟测试改名', 'role': 'admin'})
        check('编辑用户', r.status_code == 200
              and r.json()['user']['display_name'] == '冒烟测试改名'
              and r.json()['user']['role'] == 'admin', r.text[:300])
        r = req('PUT', f'/admin/users/{tmp_id}', admin_token,
                json={'password': 'newpass123'})
        check('重置密码', r.status_code == 200, r.text[:300])
        login(tmp_name, 'newpass123')
        check('新密码登录', True)
        r = req('GET', f'/admin/users?q={tmp_name}', admin_token)
        check('用户搜索', r.status_code == 200
              and len(r.json().get('items', [])) == 1, r.text[:300])
        r = req('DELETE', f'/admin/users/{tmp_id}', admin_token)
        check('删除用户', r.status_code == 200, r.text[:300])

    # 8. 管理员成绩管理
    if attempt_id:
        r = req('GET', '/admin/attempts', admin_token)
        check('全部成绩列表', r.status_code == 200
              and len(r.json().get('items', [])) > 0, r.text[:300])
        r = req('DELETE', f'/admin/attempts/{attempt_id}', admin_token)
        check('删除成绩', r.status_code == 200, r.text[:300])
        r = req('GET', f'/quiz/attempt/{attempt_id}', admin_token)
        check('删除后不可查', r.status_code == 404, str(r.status_code))

    # 9. 自我保护
    admin_id = admin['user']['id']
    r = req('DELETE', f'/admin/users/{admin_id}', admin_token)
    check('禁止删除自己', r.status_code == 400, str(r.status_code))

    print('\n' + '=' * 70)
    print(f' 通过 {len(PASS)} 项，失败 {len(FAIL)} 项')
    for item in FAIL:
        print('  FAIL:', item)
    print('=' * 70)
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())

