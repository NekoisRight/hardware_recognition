# -*- coding: utf-8 -*-
"""
① 电脑硬件图片采集（百度图片爬虫）

类别：CPU、GPU、内存条、水冷、风冷
保存到：./hardware_images/<类别名>/

运行方式（必须在 hardware_recognition 目录下）：
    python 1.download_data.py
"""

import os
import re
import time
import json
import requests
from urllib.parse import urlparse
from io import BytesIO
from PIL import Image


# 类别名 -> 百度搜索关键词
CLASS_KEYWORDS = {
    'CPU': 'CPU 处理器 实物',
    'GPU': '显卡 GPU 实物',
    '内存条': '内存条 台式机 实物',
    '水冷': '一体式水冷 冷头 冷排',
    '风冷': '塔式风冷散热器 铜管',
}

# 每类最多保留多少张（达到后提前停止）
MAX_PER_CLASS = 180


class BaiduImageSpider:
    def __init__(self, word, save_name):
        # 百度图片异步 JSON 接口（新版参数：ala / nojc / newReq 缺一不可）
        self.url = ('https://image.baidu.com/search/acjson'
                    '?tn=resultjson_com&word={}&pn={}&rn=30'
                    '&ala=0&nojc=0&newReq=1&ie=utf-8&fr=banner')
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                          'AppleWebKit/537.36 (KHTML, like Gecko) '
                          'Chrome/116.0.0.0 Safari/537.36',
            'Accept': 'text/plain, */*; q=0.01',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Referer': 'https://image.baidu.com/search/index?tn=baiduimage&word=',
            'X-Requested-With': 'XMLHttpRequest'
        }
        self.word = word            # 搜索关键词
        self.save_name = save_name  # 类别名（目录名）
        self.directory = f'./hardware_images/{save_name}/'
        os.makedirs(self.directory, exist_ok=True)

        # 新版接口需要 BAIDUID 等 Cookie，先用同一个 Session 访问一次搜索页预热
        self.session = requests.Session()
        self.session.headers.update(self.headers)
        self._cookie_ready = False

        # 续跑：已存在的最大编号 + 1，避免覆盖旧图
        self.i = self._next_index()
        self.seen_urls = set()

    def _warm_up_cookies(self):
        """访问一次图片搜索页，拿到 BAIDUID Cookie；缺少 Cookie 会被返回 Forbid spider access"""
        try:
            warm_url = 'https://image.baidu.com/search/index?tn=baiduimage&word=' \
                       + requests.utils.quote(self.word)
            self.session.get(warm_url, timeout=10)
            print(f"[{self.save_name}] 会话预热完成，Cookie：{list(self.session.cookies.keys())}")
        except Exception as e:
            print(f"[{self.save_name}] 会话预热失败（继续尝试请求）：{e}")
        self._cookie_ready = True

    def _next_index(self):
        """扫描已有文件，返回下一个可用编号"""
        max_idx = 0
        for name in os.listdir(self.directory):
            m = re.match(rf'{re.escape(self.save_name)}_(\d+)\.jpg$', name)
            if m:
                max_idx = max(max_idx, int(m.group(1)))
        return max_idx + 1

    @staticmethod
    def fix_image_url(img_url):
        """修复图片 URL 格式"""
        if not img_url:
            return None
        parsed = urlparse(img_url)
        if not parsed.scheme:
            fixed = f'https://{img_url}'
            p = urlparse(fixed)
            if p.scheme and p.netloc:
                return fixed
            return None
        return img_url.replace('http://', 'https://')

    def get_image_urls(self, page):
        """获取指定页的图片 URL 列表"""
        try:
            if not self._cookie_ready:
                self._warm_up_cookies()

            pn = page * 30
            url = self.url.format(requests.utils.quote(self.word), pn)
            response = self.session.get(url=url, timeout=10)
            data = json.loads(response.text)

            # 触发反爬时返回 {"antiFlag": ..., "message": "Forbid spider access"}
            if 'antiFlag' in data:
                print(f"[{self.save_name}] 第{page + 1}页被反爬拦截：{data.get('message')}")
                return []

            payload = data.get('data') or {}
            # 新版接口：data 是字典，图片列表在 data['images']
            # 旧版接口：data 直接是图片列表
            items = payload.get('images') or [] if isinstance(payload, dict) else payload

            image_urls = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                # 新版字段名小写 thumburl / objurl，旧版为 hoverURL / objURL
                img_url = (item.get('thumburl') or item.get('objurl')
                           or item.get('hoverURL') or item.get('objURL'))
                fixed_url = self.fix_image_url(img_url)
                if fixed_url and fixed_url not in self.seen_urls:
                    self.seen_urls.add(fixed_url)
                    image_urls.append(fixed_url)
            return image_urls
        except Exception as e:
            print(f"[{self.save_name}] 获取URL失败：{e}")
            return []

    def download_image(self, img_url):
        """下载单张图片（校验是否为有效图片）"""
        try:
            # 图片下载不需要 Cookie；只带 UA，避免把百度 Referer 带给第三方图床
            response = requests.get(
                url=img_url,
                headers={
                    'User-Agent': self.headers['User-Agent'],
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                },
                stream=True,
                timeout=10
            )
            if response.status_code != 200:
                return False
            if 'image' not in response.headers.get('Content-Type', ''):
                return False

            content = response.content
            if len(content) < 5000:   # 过滤图标 / 占位图
                return False

            # 用 PIL 实际解码一次，损坏文件直接丢弃
            with Image.open(BytesIO(content)) as img:
                img.verify()
            with Image.open(BytesIO(content)) as img:
                img = img.convert('RGB')
                if min(img.size) < 64:   # 太小的图训练没意义
                    return False

            filename = f"{self.directory}{self.save_name}_{self.i}.jpg"
            with open(filename, 'wb') as f:
                f.write(content)
            self.i += 1
            return True
        except Exception:
            return False

    def run(self, max_pages=5):
        """爬取指定硬件的图片"""
        print(f"开始爬取「{self.save_name}」（关键词：{self.word}）...")
        before = self.i - 1
        for page in range(max_pages):
            if self.i - 1 - before >= MAX_PER_CLASS:
                break
            image_urls = self.get_image_urls(page)
            if not image_urls:
                break
            for img_url in image_urls:
                self.download_image(img_url)
                time.sleep(0.3)          # 控制下载速度，避免被限流
                if self.i - 1 - before >= MAX_PER_CLASS:
                    break
            time.sleep(1.5)              # 翻页间隔，避免触发 antiFlag
        print(f"「{self.save_name}」爬取完成，本次新增 {self.i - 1 - before} 张，"
              f"目录内共 {self.i - 1} 张")


if __name__ == '__main__':
    for cls_name, keyword in CLASS_KEYWORDS.items():
        spider = BaiduImageSpider(keyword, cls_name)
        spider.run(max_pages=8)
    print("\n所有硬件图片爬取完成！图片保存在 ./hardware_images/ 目录下")