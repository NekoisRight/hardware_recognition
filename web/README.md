# OPTIC-ARCHIVE // 视觉识别评测终端

基于现有「电脑硬件图像识别系统」的**前后端分离 Web 应用**：

- **后端**：FastAPI + SQLite + PyTorch（复用 `hw_common.py` 与 `models/hardware_classification_model.pth`）
- **前端**：Vue 3 + Vite + Vue Router + Tailwind CSS
- **视觉**：古典测绘档案 × 硬朗终端粗野主义（Classical Archival & Technical Terminal Brutalism）
- **内容**：图像检测（上传 / 摄像头）、OCR 候选区与轮廓分割、全模型对比、硬件知识库、硬件辨识段位测试、用户端与管理端分权、模型管理

> 对应的任务计划、规范与偏差说明见项目根目录 [`web_goal.md`](../web_goal.md)、[`web_plan.md`](../web_plan.md)。

---

## 1. 页面预览

> 根目录 [`README.md`](../README.md) 的「Web 页面展示」已合并全部 19 张页面截图；本节保留精简预览，详细文档继续见下文。

| 登录 / 角色分流 | 用户端 · 图像检测 |
|---|---|
| ![登录页](screenshots/01-login.png) | ![图像检测](screenshots/07-user-detect.png) |

| 管理端 · 数据概览 | 管理端 · 用户管理 |
|---|---|
| ![后台概览](screenshots/02-admin-overview.png) | ![用户管理](screenshots/03-admin-users.png) |

| 段位测试 | 成绩单 |
|---|---|
| ![测试介绍](screenshots/09-quiz-intro.png) | ![成绩单](screenshots/10-quiz-result.png) |

| 硬件知识库 | 暗房模式 |
|---|---|
| ![知识库](screenshots/12-knowledge.png) | ![暗房模式](screenshots/13-dark-detect.png) |

| 移动端 · 登录 | 移动端 · 识别 |
|---|---|
| ![移动端登录](screenshots/14-mobile-login.png) | ![移动端识别](screenshots/15-mobile-detect.png) |

---

## 2. 功能清单

### 用户端

- **登录与角色分流**：同一个登录页，普通账号进入 `/detect`，管理员账号进入 `/admin/overview`；未登录访问受限路由会被重定向到登录页。
- **图像检测**
  - 拖拽 / 点击上传本地图片（JPEG / PNG / WEBP / BMP，≤16 MB，最长边自动限制到 4096 px）；
  - 3 个预设样本（CPU / 显卡 / 水冷），点击即加载并真实推理；
  - 识别框：真实分类 + OpenCV 梯度形态学区域提议，框内类别与置信度来自对裁剪区域的重新推理；
  - 坐标标尺：鼠标移动显示 X/Y，默认显示主识别框中心；显示分辨率与推理耗时；
  - 置信度滑块实时过滤识别框和表格（0.05–0.99，默认 0.75）；
  - 结果表：类别 / 置信度 / bbox `[x1,y1,x2,y2]` / 耗时 / PASS-MATCH 与 REVIEW；
  - Top-5 类别概率条、RAW JSON 折叠框与一键复制；
  - **浏览器摄像头**实时抽帧识别（约 1 FPS），并可切换到**服务端摄像头**（OpenCV，无设备时返回可读错误）。
- **OCR / 轮廓分割**：诚实标注“OCR 引擎未部署”，OCR 模式只输出文本行候选区域；轮廓分割输出多边形与面积占比。
- **模型对比**：对「模型管理」中启用的全部 checkpoint（默认 7 个：部署 KD-MobileNetV3、基础 CNN、蒸馏 MobileNetV3、AlexNet、CE-MobileNetV3、教师 ResNet18、CE-原架构）在同一张图上真实推理，展示 Top-1、置信度、准确率、延迟和共识票数。
- **硬件知识科普**：置信率下方直接引用当前硬件摘要；独立知识库包含 5 类 × 4 条 = 20 条 wiki，支持类别切换与关键词检索。
- **段位测试**：随机抽取 5 张图片（每类一张）四选一，交卷后显示分数、S/A/B/C/D 等级、随机极客评价、等级阶梯和逐题复盘；成绩写入个人记录。
- **我的记录**：历史成绩、最佳段位、平均分、逐题明细。

### 管理端

- **醒目后台标识**：黑/朱砂斜纹警示条 + `RESTRICTED ACCESS · 后台界面` + 大号「后台管理控制台 / ADMIN CONSOLE」标题。
- **数据概览**：用户数、启用数、管理员数、测试次数、平均分、通过率、最高分、识别调用量、今日调用量、等级分布、识别类别/模式分布、近 7 天活动、最近成绩、平均分榜、部署模型卡片。
- **用户管理**：搜索、角色/状态筛选、分页；新建、编辑（显示名 / 角色 / 状态 / 重置密码）、删除；禁止删除自己、禁止移除最后一个启用管理员、用户名唯一（不区分大小写）。
- **成绩管理**：全部用户成绩列表、按用户/等级/关键词过滤、单条明细、删除单条、清空某用户全部成绩。

### 视觉规范落实

- 零圆角（全局 `border-radius: 0`）、`1px` 实线精密网格、`box-shadow: 4px 4px 0` 硬边缘偏移、hover `translate(2px,2px)` 机械按压、链接黑白反色；
- 亮色 `#F4F1EA` / `#EAE5D9` / `#18181B` / `#57534E`，暗色 `#111215` / `#1A1C20` / `#F4F1EA` / `#3F3F46`；
- 朱砂红 `#C2410C` / `#B91C1C` 与示波器绿 `#15803D`；
- Playfair Display + Noto Serif SC 标题、Inter 正文、JetBrains Mono 数据；
- Hero 区 `3px double` 双细线；上传框虚线 + `+` 十字准星 + 四角取景器折线；沙色纸纹与 34px 蓝图网格。

---

## 3. 架构与目录

```
web/
├── backend/                        # FastAPI 后端
│   ├── app/
│   │   ├── main.py                 # 应用入口 / CORS / 媒体静态目录 / lifespan
│   │   ├── config.py               # 路径、模型、可对比模型、认证常量
│   │   ├── db.py                   # SQLite schema、种子账号、识别日志
│   │   ├── security.py             # PBKDF2 密码 + HMAC-SHA256 签名令牌
│   │   ├── deps.py                 # Bearer 鉴权 / 管理员依赖
│   │   ├── schemas.py              # Pydantic 请求模型
│   │   ├── vision.py               # 模型注册表、推理、区域提议、OCR/分割/对比
│   │   ├── camera.py               # 服务端 OpenCV 摄像头（DSHOW/MSMF）
│   │   ├── knowledge.py            # 知识库加载与检索
│   │   ├── knowledge.json          # 5 类 × 4 条 wiki
│   │   ├── quiz.py                 # 出题、签名、判分、等级与评价
│   │   ├── samples.py              # 预设样本 / 类别缩略图
│   │   ├── routers/                # auth / predict / knowledge / quiz / camera / admin
│   │   └── utils.py
│   ├── data/                       # 运行时数据（SQLite、密钥、媒体，可删除重建）
│   ├── prepare_assets.py           # 生成样本图 / 类别缩略图 / samples.json
│   ├── smoke_test.py               # 后端端到端冒烟测试（45 项）
│   ├── requirements.txt
│   └── run.py                      # python web/backend/run.py
├── frontend/                       # Vue 3 前端
│   ├── src/
│   │   ├── views/                  # Login / UserLayout / Detection / Knowledge / Quiz / History
│   │   ├── views/admin/            # AdminLayout / Overview / Users / Scores
│   │   ├── components/             # Header/OverlayBoxes/ResultTable/RawJson/Modal…
│   │   ├── lib/                    # api / auth / theme / toast / format
│   │   ├── router.js / App.vue / main.js / style.css
│   ├── index.html                  # Google Fonts + 入口
│   ├── vite.config.js / tailwind.config.js / postcss.config.js
│   └── package.json
├── screenshots/                    # UI 验证截图 + report.json
├── start_all.py                    # 一键启动后端 + 前端静态服务器
├── ui_check.py                     # Chrome DevTools Protocol 端到端 UI 验证（38 项）
└── measure_ui.py                   # 布局宽度诊断脚本（开发辅助）
```

### 前后端约定

- 前端默认访问 `http://127.0.0.1:8000/api`，媒体资源走 `http://127.0.0.1:8000/media/...`；
- 可用构建期环境变量 `VITE_API_BASE` 覆盖（`web/frontend/.env`）；
- 前后端通过 CORS 允许 `localhost / 127.0.0.1` 任意端口；
- 认证使用 `Authorization: Bearer <token>`，HMAC-SHA256 签名，默认 12 小时有效；密码 PBKDF2-HMAC-SHA256（12 万轮）。

---

## 4. 快速开始

### 环境

- Windows（本机实测）+ Python 3.8 / 3.12（项目原有环境）
- Node.js 16+（实测 16.17.0 + npm 8.15.0）
- PyTorch CPU（项目根目录已安装/已有 `models/` 权重）

```powershell
cd C:\hardware_recognition

# 1) 后端依赖（FastAPI / Uvicorn / multipart）
python -m pip install -r web\backend\requirements.txt

# 2) 前端依赖 + 构建
cd web\frontend
npm install
npm run build
cd ..\..

# 3) 一键启动（后端 :8000 + 前端静态 :5173）
python web\start_all.py --open
```

打开 `http://127.0.0.1:5173/#/login`。

**演示账号**

| 账号 | 密码 | 角色 | 登录后 |
|---|---|---|---|
| `admin` | `admin123` | 管理员 | `/admin/overview` 后台 |
| `user` | `user123` | 普通用户 | `/detect` 用户端 |
| `guest` | `guest123` | 普通用户 | `/detect` 用户端 |

首次启动会自动建库并写入以上账号（可在后台修改密码/角色/状态）。

### 手动分别启动（开发）

```powershell
# 终端 A：后端（：8000，Swagger /docs）
python web\backend\run.py --reload

# 终端 B：前端热更新（：5173）
cd web\frontend
npm run dev
```

### 生成 / 修复样本图

```powershell
python web\backend\prepare_assets.py
```

会从 `hardware_images_split_v2/test/` 中用部署模型挑选置信度最高的图片，生成：

- `web/backend/data/media/samples/A_CPU.jpg`、`B_GPU.jpg`、`C_AIO.jpg`
- `web/backend/data/media/class/{CPU,GPU,RAM,AIO,AIR}.jpg`
- `web/backend/data/samples.json`

### 重置运行时数据

```powershell
Remove-Item -Recurse -Force web\backend\data
python web\backend\prepare_assets.py
```

重启后端后会自动重建 SQLite 与三个种子账号。

---

## 5. 接口一览

前缀 `/api`，除 `health` / `login` / `quiz/meta` 外均需 Bearer Token。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查 |
| POST | `/auth/login` | 登录，返回 token、用户、角色跳转地址 |
| GET | `/auth/me` | 当前用户 + 统计 |
| POST | `/auth/password` | 修改自己的密码 |
| GET | `/model/info` | 部署模型、模型清单、类别、数据集与限制 |
| GET | `/models` / `/models/{key}` | 模型清单 / 模型详情（登录用户） |
| GET | `/samples` | 3 个预设样本 |
| GET | `/knowledge` / `/knowledge/{class}` | 知识库概览 / 分类详情 |
| GET | `/knowledge/search?q=` | 关键词检索 |
| POST | `/predict` | multipart 上传识别（`mode=detect/ocr/segment/compare`） |
| POST | `/predict/frame` | 原始 JPEG 帧识别（摄像头） |
| POST | `/predict/sample` | 预设样本识别 |
| POST | `/predict/compare` | 上传图片做全模型对比 |
| POST | `/admin/models/{key}/deploy` | 切换部署模型（管理员） |
| PATCH | `/admin/models/{key}` | 启用/停用、修改名称/备注（管理员） |
| POST | `/admin/models/upload` | 上传 checkpoint 并校验登记（管理员） |
| DELETE | `/admin/models/{key}` | 删除上传模型（管理员；内置/部署中不可删） |
| POST | `/admin/models/reload` | 重载注册表与推理缓存（管理员） |
| GET | `/camera/status` / `/camera/frame` | 服务端摄像头状态 / JPEG 帧 |
| POST | `/camera/open` / `/camera/close` | 开关服务端摄像头 |
| GET | `/quiz/meta` | 等级阶梯与规则 |
| GET | `/quiz/start` | 生成 5 题（签名 token，1 小时有效） |
| POST | `/quiz/submit` | 判分、评级、极客评价、落库 |
| GET | `/quiz/history` / `/quiz/stats` | 个人成绩 / 统计 |
| GET | `/quiz/attempt/{id}` | 成绩明细（本人或管理员） |
| GET | `/admin/overview` | 后台概览 |
| GET/POST | `/admin/users` | 用户列表 / 新建 |
| PUT/DELETE | `/admin/users/{id}` | 编辑 / 删除用户 |
| GET | `/admin/attempts` | 所有成绩（可按用户/等级/关键词过滤） |
| DELETE | `/admin/attempts/{id}` | 删除单条成绩 |
| DELETE | `/admin/users/{id}/attempts` | 清空某用户全部成绩 |

交互式文档：`http://127.0.0.1:8000/docs`。

### 数据表

- `users(id, username UNIQUE, password_hash, salt, display_name, role, status, created_at, last_login_at)`
- `quiz_attempts(id, user_id FK CASCADE, score, total, level_code, level_title, verdict, duration_ms, detail_json, created_at)`
- `detection_logs(id, user_id, mode, source, top1, confidence, latency_ms, created_at)`

---

## 6. 模型口径与“诚实标注”

- 部署模型：**KD-MobileNetV3-Small**，1.52M 参数，输入 224 px，CPU 单张约 4.3 ms；
- 清洗后无泄漏测试集 144 张：**87.50%**（126/144），Macro F1 0.876；
- 界面显示的是**分类器真实 softmax 置信度**；ECE≈0.139，置信度整体偏乐观（平均高估约 14 个百分点），不要直接拿它做低置信拒识；
- 识别框 = 分类器 + OpenCV 启发式区域提议，**不是训练过的检测头**；框内标签/置信度是对框内裁剪重新推理的真实结果；
- OCR 模式**没有部署 OCR 引擎**，页面明确提示，只输出文本行候选区域；接入 tesseract / easyocr 后可扩展转录；
- 模型对比的准确率来自 `reports/metrics_comparison.json` 与 `reports/metrics_three_models.json`，同一 144 张测试集口径。

---

## 7. 验证与自测

```powershell
# 后端：登录、识别、知识库、测试、管理 CRUD、权限隔离、摄像头降级（47 项）
python web\backend\smoke_test.py

# 模型管理：清单、三模型推理、对比、权限、部署切换、启停、上传校验、删除、重载（27 项）
python web\backend\model_smoke_test.py

# 前端：真实 Chrome（headless）走完登录 → 后台 → 识别 → 对比 → OCR → 分割
#       → 滑块 → 测试全流程 → 记录 → 知识库检索 → 暗房主题 → 未登录守卫 → 移动端（38 项）
python web\ui_check.py

# 上传链路：真实浏览器注入本地文件，验证预览 / 推理 / 文件名 / 识别框 / 表格 / RAW JSON
python web\upload_check.py

# 模型管理 / 模型选择：后台注册表页、上传弹窗、识别页下拉切换（22 项）
python web\model_ui_check.py
```

最近一次结果：

- `smoke_test.py`：**47 通过 / 0 失败**
- `model_smoke_test.py`：**27 通过 / 0 失败**
- `ui_check.py`：**38 通过 / 0 失败 / 0 控制台错误**
- `model_ui_check.py`：**22 通过 / 0 失败 / 0 控制台错误**
- `upload_check.py`：**PASS**（`内存条_107.jpg` → 内存条 64.9%，识别框与表格在阈值下调后正常出现）
- 截图与明细：`web/screenshots/`（含 `16-upload-check.png`），报告：`web/screenshots/report.json`

> UI 验证依赖本机 Chrome（`C:\Program Files (x86)\Google\Chrome\Application\chrome.exe`），使用 CDP 真实渲染，不是 jsdom。

---

## 8. 已知限制

1. **OCR 未部署引擎**：只做文本行候选定位，不输出文字内容；
2. **识别框是启发式的**：主体被背景纹理干扰时，框可能偏大或选到背景；
3. **摄像头实时识别的流畅度取决于浏览器权限、设备与后端 CPU**；无摄像头时接口返回 503，页面会给出可读提示；
4. 本应用为**本地演示**：token 存于 `localStorage`、无 HTTPS、无速率限制、无 CSRF 防护，**不要直接暴露到公网**；
5. SQLite + 单进程 Uvicorn 适合单机演示；多用户并发场景请换 PostgreSQL 与正式部署方案；
6. 题库固定 5 类各一张，暂不支持按难度筛题或断点续答；
7. 修改密码后旧 token 仍会在有效期内可用（签名令牌无服务端会话表）。

---

## 9. 资源与致谢

- 后端：[FastAPI](https://fastapi.tiangolo.com/)、[Uvicorn](https://www.uvicorn.org/)、[PyTorch](https://pytorch.org/) / [torchvision](https://pytorch.org/vision/)
- 前端：[Vue 3](https://vuejs.org/)、[Vite](https://vitejs.dev/)、[Vue Router](https://router.vuejs.org/)、[Tailwind CSS](https://tailwindcss.com/)
- 字体：[Google Fonts](https://fonts.google.com/) · Playfair Display / Noto Serif SC / Inter / JetBrains Mono
- 图标：项目内自绘 SVG（棱镜 / 取景框），无第三方图标库
- 图片：全部来自项目原有 `hardware_images_split_v2/test/` 数据集，未新增外部素材
- 视觉参考：古典测绘图纸、光学仪器分度盘、终端界面排版；未使用任何受版权保护的模板
