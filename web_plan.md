# OPTIC-ARCHIVE // Web 版任务计划书

> 依据 `web_goal.md` 制定。本文是开发前的计划基线：功能范围、视觉规范、接口与数据结构、验收口径。
> 当前会话已获得「按 web_goal.md 完成任务」的授权，开发按本计划执行；如需调整，直接改本文并在最终交付说明中同步。

---

## 0. 总体目标

在现有「电脑硬件图像识别系统」基础上，新增一个**前后端分离**的 Web 应用：

- **后端**：FastAPI，复用 `hw_common.py` + `models/hardware_classification_model.pth`，提供登录、识别、知识库、测试、管理接口；
- **前端**：Vue 3（Vite + Vue Router + Tailwind CSS），实现「古典测绘档案 + 硬朗终端粗野主义」视觉；
- **内容**：用户端首页 = 图像识别（上传/摄像头实时）+ 硬件科普 + 硬件辨识小游戏；管理员端 = 后台管理（用户增删改查、所有测试成绩查看与操作、数据概览）；
- **登录分流**：同一登录页，按账号角色进入 `/` 用户端或 `/admin` 后台。

复用而非重写：模型结构、预处理、类别名都从 `hw_common.py` 与 checkpoint 读取，保证 Web 识别与 Tkinter / 评估脚本同一口径。

---

## 1. 视觉与交互规范（验收清单）

| 项 | 规范 | 落地方式 |
|---|---|---|
| 亮色（默认） | 背景 `#F4F1EA`、面板 `#EAE5D9`、主色 `#18181B`、次文字 `#57534E` | CSS 变量 `:root` |
| 暗色（暗房） | 背景 `#111215`、面板 `#1A1C20`、主文字 `#F4F1EA`、边框 `#3F3F46` | `[data-theme="dark"]`，localStorage 持久化 |
| 强调色 | 朱砂红 `#C2410C` / `#B91C1C`；示波器绿 `#15803D` | 识别框、选中态、PASS/MATCH |
| 圆角 | 全部 `border-radius: 0` | 全局 reset |
| 网格 | 区块 `1px solid` 直接拼接 | 布局用 1px 分隔线 |
| 硬阴影 | `box-shadow: 4px 4px 0 #18181B`，hover `translate(2px,2px)` | 按钮/核心面板 |
| 反色悬停 | 链接悬停黑底白字 | `.link-invert` |
| 字体 | 标题 Playfair Display + Noto Serif SC；正文 Inter；数据 JetBrains Mono | Google Fonts + 本地回退 |
| 装饰 | `+` 十字准星、`┌ ┐ └ ┘` 取景器角标、双细线 `3px double` 分隔 | 组件 `.corner-marks` |
| 禁止项 | 蓝紫渐变、毛玻璃、柔和弥散阴影、大圆角气泡 | 不使用 |

---

## 2. 页面结构

### 2.1 登录页 `/login`
- 左侧档案封面式海报：棱镜/取景框 SVG + 大号衬线标题 + 版本号；
- 右侧登录表单：用户名 / 密码、`[ 进入终端 ]`、主题切换；
- 演示账号提示；错误信息用等宽红字；登录成功按角色跳转 `/` 或 `/admin`。

### 2.2 用户端 `/`（需 user/admin 登录）
1. **Header**：光学取景框图标 + `OPTIC-ARCHIVE // 视觉识别评测终端` + `[ENGINE v2.4]`；导航 `[ 图像检测 ] [ 硬件知识 ] [ 段位测试 ] [ 我的记录 ] [ 暗房模式 ]` + 用户胶囊 + 退出。
2. **Hero**：`border-y: 3px double`；左侧大号衬线标题；右侧等宽技术规格（支持格式 / 最大分辨率 / 推理精度 / 模型）。
3. **工作台双栏**（1px 实线分割）：
   - 左：拖拽上传框（虚线 + 角标）→ 预览画布 + 矢量识别框 `OBJECT_01 [98.4%]` + 坐标标尺 `X/Y/RES`；
     - 3 个预设样本按钮（样本 A CPU / 样本 B 显卡 / 样本 C 水冷）；
     - 摄像头条：`[ 开启浏览器摄像头 ]` `[ 服务端摄像头 ]` 实时识别（约 1 FPS 抽帧送后端），显示 FPS / 抓帧耗时；
   - 右：模式切换 `[ 目标检测 ] [ 文字 OCR ] [ 轮廓分割 ] [ 模型对比 ]`；置信度滑块（0.05–0.99，默认 0.75，实时过滤表格与识别框）；识别结果表（类别 / 置信度 / 边界框 / 耗时，PASS/MATCH 绿色，低置信红色）；Top-5 概率条；`RAW JSON` 折叠框 + `[ COPY RESULT ]`。
4. **硬件科普**（识别结果下方，以及独立知识页）：当前硬件的简要说明 + 同硬件 3~4 条预置 wiki 条目（标题 / 年代 / 标签 / 关键参数 / 正文 / 来源链接）。
5. **段位测试**：随机 5 张（每类一张）图片，四选一；提交后展示分数、等级（S/A/B/C/D）、偏极客风随机评价、逐题复盘；成绩写入数据库。
6. **我的记录**：个人历史成绩表（时间 / 分数 / 等级 / 用时）。

### 2.3 管理端 `/admin`（需 admin 登录）
- **醒目后台横幅**：斜纹警示条 + `后台管理控制台 // ADMIN CONSOLE` + `RESTRICTED ACCESS`；
- 概览：用户总数、测试总次数、平均分、识别调用次数、等级分布、最近 7 天活动、类别调用分布（CSS 条形图）；
- 用户管理：表格 + 新建用户表单 + 编辑（显示名/角色/状态/重置密码）+ 删除（禁止删除自己 / 最后一个管理员）；
- 成绩管理：全部用户测试成绩，可按用户过滤、展开逐题详情、单条删除、按用户清空。

---

## 3. 后端设计

### 3.1 目录

```
web/backend/
├── app/
│   ├── main.py            # FastAPI 入口、CORS、静态媒体、启动初始化
│   ├── config.py          # 路径 / 常量（项目根自动定位）
│   ├── db.py              # sqlite3 + schema + seed
│   ├── security.py        # PBKDF2 密码、HMAC 签名 token
│   ├── schemas.py         # Pydantic 请求/响应模型
│   ├── deps.py            # 当前用户 / 管理员依赖
│   ├── vision.py          # 模型注册表、区域提议、OCR/分割启发式、多模型对比
│   ├── knowledge.py       # 知识库加载与检索
│   ├── quiz.py            # 出题、签名、判分、等级与极客评价
│   └── routers/{auth,predict,quiz,knowledge,admin,camera}.py
├── data/                  # app.db、secret.key、media/{samples,class,quiz}
├── prepare_assets.py      # 从测试集挑选样本图 / 类别缩略图
├── requirements.txt
└── run.py
```

### 3.2 数据表（SQLite）

- `users(id, username UNIQUE, password_hash, salt, display_name, role, status, created_at, last_login_at)`
- `quiz_attempts(id, user_id FK, score, total, level_code, level_title, verdict, duration_ms, detail_json, created_at)`，`ON DELETE CASCADE`
- `detection_logs(id, user_id, mode, source, top1, confidence, latency_ms, created_at)`（用于后台统计）

种子账号：`admin / admin123`（管理员）、`user / user123`、`guest / guest123`（普通用户）。

### 3.3 接口（前缀 `/api`）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/auth/login` | 登录，返回 token + 用户信息 |
| GET | `/auth/me` | 当前用户 |
| POST | `/auth/password` | 修改自己的密码 |
| GET | `/model/info` | 部署模型元信息 + 类别 + 指标 |
| GET | `/samples` | 3 个预设样本 |
| GET | `/knowledge` / `/knowledge/{class}` | 知识库（全部 / 按类） |
| POST | `/predict` | multipart 上传识别（mode=detect/ocr/segment） |
| POST | `/predict/frame` | 原始 JPEG 帧识别（摄像头） |
| POST | `/predict/sample` | 预设样本识别 |
| POST | `/predict/compare` | 4 个模型同图对比 |
| GET/POST | `/camera/status` `/camera/open` `/camera/close` | 服务端摄像头 |
| GET | `/camera/frame` | 服务端摄像头 JPEG 帧 |
| GET | `/quiz/start` | 生成 5 题（签名 token + 图片 URL + 选项） |
| POST | `/quiz/submit` | 判分、等级、评价、落库 |
| GET | `/quiz/history` | 本人成绩 |
| GET | `/quiz/attempt/{id}` | 成绩详情（本人或管理员） |
| GET | `/me/stats` | 本人统计 |
| GET | `/admin/overview` | 后台概览 |
| GET/POST | `/admin/users` | 用户列表 / 新建 |
| PUT/DELETE | `/admin/users/{id}` | 编辑 / 删除 |
| GET | `/admin/attempts` | 所有成绩（可按用户过滤） |
| DELETE | `/admin/attempts/{id}` | 删除单条 |
| DELETE | `/admin/users/{id}/attempts` | 清空某用户成绩 |

认证：`Authorization: Bearer <token>`；token 为 HMAC-SHA256 签名 JSON（`sub/role/exp`），默认 12 小时。

### 3.4 识别逻辑（复用原模型，不伪造精度）

- 主结果：整图进入 checkpoint 对应预处理 → softmax → Top-5；
- 识别框：OpenCV 梯度形态学 + 轮廓提议 1~3 个区域，对每个区域裁剪后再分类，标签 / 置信度来自真实推理；
- `ocr` 模式：文本行候选区域检测（形态学 + 投影），响应中明确 `OCR_ENGINE not deployed`，只输出候选框，不伪造文字；
- `segment` 模式：轮廓分割，返回多边形点集与面积占比；
- `compare` 模式：部署模型 / CE-MobileNetV3 / 教师 ResNet18 / CE-原架构 四模型真实推理 + 延迟；
- 所有响应含：类别分布、bbox、图像尺寸、推理耗时、模型元信息、原始 JSON。

---

## 4. 前端技术实现

- Vite 4 + Vue 3 `<script setup>` + Vue Router（hash 模式，静态托管无需 rewrite）+ Tailwind CSS 3 编译版 + 自定义设计系统 CSS；
- 组件：`AppShell / HeaderBar / HeroPanel / DropZone / DetectionCanvas / ControlPanel / ResultTable / RawJson / KnowledgeCard / QuizRunner / AdminUsers / AdminScores / ThemeToggle / Toast`；
- 状态：`useAuth`（token、用户、角色、路由守卫）、`useTheme`、`useToast`、`useApi`；
- 交互：拖拽 / 点击上传、真实图片预览、样本切换、滑块过滤、暗色切换、摄像头实时抽帧识别、复制 JSON；
- 响应式：≥1180px 双栏，<1180px 单栏堆叠，移动端可用。

---

## 5. 任务里程碑

| # | 任务 | 验收 |
|---|---|---|
| M1 | 计划书 + 目录骨架 + 依赖安装 | 本文档；pip / npm 环境就绪 |
| M2 | 后端基础：配置、DB、安全、种子账号 | `/api/health`、登录可用 |
| M3 | 模型服务：加载、识别、区域提议、对比、摄像头 | 真实图片返回类别/置信度/bbox/耗时 |
| M4 | 业务接口：知识库、测试、管理 CRUD、成绩 | curl 全链路通过 |
| M5 | 前端骨架与设计系统（主题 / 字体 / 网格 / 硬阴影） | 登录页 + 用户端可渲染 |
| M6 | 识别工作台 + 摄像头 + 知识 + 测试 + 记录 | 交互全通 |
| M7 | 管理后台：横幅、概览、用户 CRUD、成绩操作 | 管理全通 |
| M8 | 构建、启动脚本、README、端到端验证与截图 | `start_all.py` 一键启动，无控制台报错 |

---

## 6. 验收口径

1. `python web/backend/run.py` 启动 API，`/docs` 可访问；`npm run build` 前端零错误；
2. `python web/start_all.py` 同时拉起后端 :8000 与前端 :5173，浏览器访问登录页；
3. `admin/admin123` → 后台；`user/user123` → 用户端；未登录访问受限路由跳登录；
4. 上传 `hardware_images_split_v2/test/*` 任一图片，返回真实类别与置信度，表格 / 识别框 / RAW JSON 一致，滑块可过滤；
5. 摄像头：浏览器拒绝授权时可切「服务端摄像头」（无设备时给出明确错误，不崩溃）；
6. 5 题测试：提交后出分、等级、极客评价、复盘，刷新「我的记录」可见，后台可查同一成绩并可删除；
7. 管理员增删改查用户、删除成绩均生效；普通用户调管理接口返回 403；
8. 暗房模式切换全站生效并持久化；亮色/暗色均无圆角、无渐变。

---

## 7. 与原始诉求的偏差说明

- `web_goal.md` 第 5 节「输出完整单文件 HTML」与「多页面 + 登录 + 管理端」冲突，采用 **Vue 3 SFC 工程**（更可维护、可构建、可路由），视觉规范逐条落地；Tailwind 采用编译版而非 CDN，Google Fonts 仍走 CDN 并保留本地字体回退；
- 「OCR 提取」不伪造文字识别结果：本机未部署 OCR 引擎，页面明确提示并只输出文本候选区域；
- 识别框为「真实分类 + 启发式区域提议」，不是训练过的检测头，界面标注为 `DETECTION / HEURISTIC REGION PROPOSAL`，避免误导。

---

## 8. 执行结果（2026-11-22）

> 用户在当前会话中要求「按 web_goal.md 完成任务」，视为对本计划基线的授权；开发完成后计划书、实现与验证结果一并交付。

| 里程碑 | 状态 | 产物 |
|---|---|---|
| M1 计划书 / 骨架 / 依赖 | ✅ | `web_plan.md`、`web/backend`、`web/frontend` |
| M2 后端基础 | ✅ | FastAPI + SQLite + PBKDF2 / HMAC + 种子账号 |
| M3 模型服务 | ✅ | 分类 / 区域提议 / OCR 候选 / 轮廓分割 / 四模型对比 / 服务端摄像头 |
| M4 业务接口 | ✅ | 知识库 20 条、5 题测试、成绩、用户 CRUD、概览 |
| M5 前端设计系统 | ✅ | 亮/暗双主题、零圆角、1px 网格、硬阴影、取景器装饰 |
| M6 用户端 | ✅ | 上传 / 样本 / 摄像头 / 滑块 / 表格 / RAW JSON / 知识 / 测试 / 记录 |
| M7 管理端 | ✅ | 醒目后台横幅、概览、用户 CRUD、全部成绩查看/删除/清空 |
| M8 启动 / 文档 / 验证 | ✅ | `start_all.py`、`web/README.md`、`smoke_test.py`、`ui_check.py`、18 张截图 |

**验证结果**

- `python web/backend/smoke_test.py`：**45 通过 / 0 失败**（含权限隔离、摄像头无设备时 503 降级）；
- `python web/ui_check.py`：**38 通过 / 0 失败 / 0 控制台错误**（真实 Chrome headless + CDP，含移动端 390×844）；
- 前端 `npm run build` 零错误；后端 `python -m compileall` 通过；
- 截图与报告：`web/screenshots/`（`report.json`）。

**运行方式**

```powershell
python web\start_all.py --open
# 前端 http://127.0.0.1:5173/#/login · 后端 http://127.0.0.1:8000/docs
# admin/admin123 · user/user123 · guest/guest123
```

