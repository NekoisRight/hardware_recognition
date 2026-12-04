# -*- coding: utf-8 -*-
"""模型管理与三模型识别接口测试。

用法（先启动后端 python web/backend/run.py）：
    python web/backend/model_smoke_test.py

覆盖：
    - GET /api/models 清单与三个新增模型
    - 使用 model_key 调用识别（基础 CNN / 蒸馏 / AlexNet）
    - 模型对比包含新增模型
    - 普通用户无模型管理权限（403）
    - 管理员部署切换、启停、上传校验、删除、重载
测试结束会恢复原部署模型，并删除临时上传的模型。
"""

import argparse
import io
import os
import sys
import uuid
from pathlib import Path

import requests

BASE = 'http://127.0.0.1:8000'
API = BASE + '/api'
PASS, FAIL = [], []
ROOT = Path(__file__).resolve().parents[2]

NEW_KEYS = ['student_basic_cnn', 'student_distill_mnv3', 'alexnet_hardware']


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
    return requests.request(method, url, headers=headers, timeout=180, **kwargs)


def login(username, password):
    r = req('POST', '/auth/login', json={'username': username, 'password': password})
    if r.status_code != 200:
        raise SystemExit(f'登录失败 {username}: {r.status_code} {r.text}')
    return r.json()


def main():
    global BASE, API
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default=BASE)
    args = parser.parse_args()
    BASE = args.base.rstrip('/')
    API = BASE + '/api'

    print('=' * 70)
    print(' 模型管理 / 三模型识别 接口测试')
    print('=' * 70)

    admin = login('admin', 'admin123')
    user = login('user', 'user123')
    admin_token, user_token = admin['token'], user['token']

    r = req('GET', '/models', user_token)
    data = r.json() if r.status_code == 200 else {}
    rows = {row['key']: row for row in data.get('models', [])}
    check('模型清单可读', r.status_code == 200 and len(rows) >= 7, r.text[:300])
    for key in NEW_KEYS:
        check(f'清单包含 {key}', key in rows,
              str(list(rows.keys())))
    original_deployed = data.get('deployed_key')
    check('部署指针存在', bool(original_deployed), str(original_deployed))
    print('    当前部署:', original_deployed,
          '| 模型:', [(k, 'OK' if v.get('exists') else 'MISSING') for k, v in rows.items()])

    # 样本识别：分别指定三个新模型
    r = req('GET', '/samples', user_token)
    samples = r.json().get('samples', []) if r.status_code == 200 else []
    sample_id = samples[0]['id'] if samples else None
    for key in NEW_KEYS:
        if not rows.get(key, {}).get('exists'):
            print(f'    跳过识别测试（模型文件不存在）：{key}')
            continue
        r = req('POST', '/predict/sample', user_token,
                json={'sample_id': sample_id, 'mode': 'detect', 'model_key': key})
        ok = r.status_code == 200
        body = r.json() if ok else {}
        check(f'识别使用 {key}', ok and body.get('model', {}).get('key') == key,
              r.text[:300])
        if ok:
            print(f'    {key}: {body["primary"]["class"]} '
                  f'{body["primary"]["confidence_pct"]}%')

    # 对比包含新增模型
    r = req('POST', '/predict/sample', user_token,
            json={'sample_id': sample_id, 'mode': 'compare'})
    body = r.json() if r.status_code == 200 else {}
    compare_keys = {row.get('key') for row in body.get('models', [])}
    check('模型对比包含新增模型',
          r.status_code == 200 and set(NEW_KEYS) <= compare_keys,
          f'compare={sorted(compare_keys)}')
    if body.get('models'):
        print('    对比:', [(row.get('key'), row.get('top1'), row.get('status'))
                            for row in body['models']])

    # 权限隔离
    r = req('POST', f'/admin/models/{original_deployed}/deploy', user_token)
    check('普通用户不能部署模型（403）', r.status_code == 403, str(r.status_code))
    r = req('PATCH', '/admin/models/student_ce_mnv3', user_token,
            json={'enabled': False})
    check('普通用户不能启停模型（403）', r.status_code == 403, str(r.status_code))
    r = req('POST', '/admin/models/upload', user_token,
            files={'file': ('x.pth', b'not-a-model', 'application/octet-stream')},
            data={'key': 'tmp_probe', 'arch': 'hardware_cnn', 'img_size': '128'})
    check('普通用户不能上传模型（403）', r.status_code == 403, str(r.status_code))

    # 管理员：启停（选一个非部署模型）
    toggle_key = 'student_ce_mnv3' if 'student_ce_mnv3' in rows else None
    if toggle_key:
        r = req('PATCH', f'/admin/models/{toggle_key}', admin_token,
                json={'enabled': False})
        check('管理员停用模型', r.status_code == 200 and r.json()['model']['enabled'] is False,
              r.text[:300])
        r = req('PATCH', f'/admin/models/{toggle_key}', admin_token,
                json={'enabled': True})
        check('管理员重新启用模型', r.status_code == 200 and r.json()['model']['enabled'] is True,
              r.text[:300])
        r = req('PATCH', f'/admin/models/{original_deployed}', admin_token,
                json={'enabled': False})
        check('部署中模型禁止停用', r.status_code == 400, r.text[:200])

    # 管理员：部署切换（有 AlexNet 时）
    switched = False
    if rows.get('alexnet_hardware', {}).get('exists'):
        try:
            r = req('POST', '/admin/models/alexnet_hardware/deploy', admin_token)
            check('部署 AlexNet', r.status_code == 200
                  and r.json().get('deployed_key') == 'alexnet_hardware', r.text[:300])
            switched = r.status_code == 200
            r = req('GET', '/model/info', user_token)
            info = r.json() if r.status_code == 200 else {}
            check('model/info 反映新部署模型',
                  info.get('deployed_key') == 'alexnet_hardware'
                  and info.get('model', {}).get('arch') == 'alexnet',
                  r.text[:300])
            r = req('POST', '/predict/sample', user_token,
                    json={'sample_id': sample_id, 'mode': 'detect'})
            check('缺省识别使用部署模型',
                  r.status_code == 200
                  and r.json().get('model', {}).get('key') == 'alexnet_hardware',
                  r.text[:300])
        finally:
            if switched:
                r = req('POST', f'/admin/models/{original_deployed}/deploy', admin_token)
                check('恢复原部署模型', r.status_code == 200, r.text[:300])

    # 管理员：上传非法 checkpoint 被拒
    r = req('POST', '/admin/models/upload', admin_token,
            files={'file': ('bad.pth', b'not-a-torch-file', 'application/octet-stream')},
            data={'key': 'tmp_bad_' + uuid.uuid4().hex[:4], 'arch': 'hardware_cnn',
                  'img_size': '128'})
    check('非法 checkpoint 被拒', r.status_code == 400, r.text[:300])

    # 管理员：上传合法模型 -> 使用 -> 删除
    upload_src = ROOT / 'models' / 'student_basic_cnn.pth'
    if upload_src.exists():
        tmp_key = 'tmp_upload_' + uuid.uuid4().hex[:6]
        with open(upload_src, 'rb') as fh:
            r = req('POST', '/admin/models/upload', admin_token,
                    files={'file': ('student_basic_cnn.pth', fh.read(),
                                    'application/octet-stream')},
                    data={'key': tmp_key, 'name': '临时上传测试',
                          'arch': 'hardware_cnn', 'img_size': '128',
                          'note': 'smoke test'})
        check('上传合法模型', r.status_code == 200
              and r.json().get('model', {}).get('key') == tmp_key, r.text[:300])
        if r.status_code == 200:
            r = req('POST', '/predict/sample', user_token,
                    json={'sample_id': sample_id, 'mode': 'detect',
                          'model_key': tmp_key})
            check('上传模型可参与识别', r.status_code == 200
                  and r.json().get('model', {}).get('key') == tmp_key, r.text[:300])
            r = req('DELETE', f'/admin/models/{tmp_key}', admin_token)
            check('删除上传模型', r.status_code == 200, r.text[:300])
            r = req('GET', f'/models/{tmp_key}', admin_token)
            check('删除后不可查', r.status_code == 404, str(r.status_code))
    else:
        print('    跳过上传测试（缺少 models/student_basic_cnn.pth）')

    # 内置模型不可删
    r = req('DELETE', '/admin/models/student_basic_cnn', admin_token)
    check('内置模型禁止删除', r.status_code == 400, r.text[:200])

    # 重载
    r = req('POST', '/admin/models/reload', admin_token)
    check('重载注册表', r.status_code == 200 and len(r.json().get('models', [])) >= 7,
          r.text[:300])
    r = req('GET', '/model/info', user_token)
    info = r.json() if r.status_code == 200 else {}
    check('最终部署指针正常', info.get('deployed_key') == original_deployed,
          f"{info.get('deployed_key')} vs {original_deployed}")

    print('\n' + '=' * 70)
    print(f' 通过 {len(PASS)} 项，失败 {len(FAIL)} 项')
    for item in FAIL:
        print('  FAIL:', item)
    print('=' * 70)
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())