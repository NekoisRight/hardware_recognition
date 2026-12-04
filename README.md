# 电脑硬件图像识别系统

以百度图片采集数据，训练一个 5 类图像分类器，并用 Tkinter 图形界面完成本地图片 / 摄像头识别。

当前部署模型：**MobileNetV3-Small + 知识蒸馏**，清洗后无泄漏测试集 **87.50%**，1.52M 参数，CPU 单张约 4.3 ms。

## 三模型与模型管理（本次新增）

在原有系统之上新增三个可训练、可评估、可切换的模型，并加入 Web 端「模型管理」：

| 模型 | 架构 | 输入 | 训练脚本 | 产物 |
|---|---|---|---|---|
| 基础卷积神经网络 | HardwareCNN（4 卷积 + 2 全连接） | 128px | `8.distill_student.py --mode ce --arch hardware_cnn` | `models/student_basic_cnn.pth` |
| 蒸馏模型 | ResNet18 教师 → MobileNetV3-Small 学生（KD） | 224px | `8.distill_student.py --mode kd --arch mobilenet_v3_small` | `models/student_distill_mnv3.pth` |
| AlexNet | 5 卷积 + 3 全连接（按实验指导书结构，PyTorch 实现） | 224px | `10.train_alexnet.py` | `models/alexnet_hardware.pth` |

> AlexNet 实验参考 `基于AlexNet的cifar100图片分类实验.docx`：Conv1 96@11×11/s4 + ReLU + BN + MaxPool、Conv2 256@5×5 + ReLU + BN + MaxPool、Conv3/4 384@3×3 + ReLU、Conv5 256@3×3 + ReLU + MaxPool、FC6/FC7 4096 + Dropout、FC8=类别数；模型训练在**自爬取硬件数据集**（`hardware_images/` → 清洗划分 `hardware_images_split_v2/`）上完成。

### 训练与评估

```powershell
# 基础 CNN（128px，CE 对照模式，40 epochs）
python 8.distill_student.py --mode ce --arch hardware_cnn --img-size 128 --epochs 40 --tag basic_cnn

# 蒸馏模型（ResNet18 教师 -> MobileNetV3-Small 学生）
python 8.distill_student.py --mode kd --arch mobilenet_v3_small --img-size 224 --epochs 30 --tag distill_mnv3

# AlexNet（自爬取数据集，40 epochs；可用 --predict 图片路径做 Top-5 识别演示）
python 10.train_alexnet.py --epochs 40
python 10.train_alexnet.py --predict test/example.jpg

# 三模型统一评估（同一清洗测试集 144 张）
python 11.evaluate_three_models.py
```

本次实测结果（清洗后无泄漏测试集 144 张，CPU）：

| 模型 | 准确率 | Macro F1 | ECE | 参数量 | 单张延迟 | 输入 |
|---|---|---|---|---|---|---|
| 基础卷积神经网络 | 57.64% | 57.40% | 0.104 | 2.34M | 1.6 ms | 128px |
| 蒸馏模型（KD MobileNetV3） | 87.50% | 87.64% | 0.139 | 1.52M | 6.3 ms | 224px |
| AlexNet（自爬取数据集） | 59.03% | 59.37% | 0.106 | 58.30M | 7.0 ms | 224px |
| 教师 ResNet18（参照） | 85.42% | 86.06% | — | 11.18M | 11.3 ms | 224px |

> 数据集仅 516 张训练图，AlexNet（58.3M 参数）从零训练容易过拟合，测试精度明显低于蒸馏模型属于小样本下的正常现象；蒸馏模型在相同数据上达到 87.50%，体现了教师知识迁移的效果。完整指标见 `reports/metrics_three_models.json`。

### 模型管理（Web 后台）

- 页面：后台管理控制台 → `[ 模型管理 ]`（`/admin/models`）
- 能力：模型清单、部署切换、启用/停用、上传 `.pth/.pt`（自动校验架构与 5 类 class_names）、删除上传模型、重载注册表
- 持久化：`models/model_registry.json`（首次启动自动生成；原部署模型仍为 `student_kd_mnv3`，默认行为不变）
- 识别页新增模型下拉选择，请求携带 `model_key`；缺省使用当前部署模型
- 模型对比模式自动纳入全部已启用模型（含新增三模型）

接口（前缀 `/api`）：

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/models` | 登录用户 | 模型清单 + 部署指针 + 架构选项 |
| GET | `/models/{key}` | 登录用户 | 模型详情（每类指标 / 混淆矩阵 / checkpoint 元信息） |
| POST | `/admin/models/{key}/deploy` | 管理员 | 切换部署模型 |
| PATCH | `/admin/models/{key}` | 管理员 | 启用/停用、修改名称/备注 |
| POST | `/admin/models/upload` | 管理员 | 上传 checkpoint 并校验登记 |
| DELETE | `/admin/models/{key}` | 管理员 | 删除上传模型（内置/部署中不可删） |
| POST | `/admin/models/reload` | 管理员 | 重载注册表与推理缓存 |

验证：`python web/backend/model_smoke_test.py`（模型管理 27 项）与
`python web/model_ui_check.py`（模型管理 / 模型选择 UI 22 项，需先启动后端与前端静态服务）。

## Web 版（前后端分离）

- **系统名**：`OPTIC-ARCHIVE // 视觉识别评测终端`
- **用户端**：`视觉识别评测终端`（`/detect`）——图像检测、硬件知识、段位测试、我的记录
- **管理端**：`后台管理控制台 // ADMIN CONSOLE`（`/admin/overview`）——数据概览、用户管理、成绩记录
- **技术栈**：FastAPI + SQLite + PyTorch（复用 `hw_common.py` 与 `models/hardware_classification_model.pth`） / Vue 3 + Vite + Vue Router + Tailwind CSS
- **视觉**：古典测绘档案 × 硬朗终端粗野主义；亮色羊皮纸 / 暗色暗房双主题
- **功能**：图片上传 / 摄像头实时识别、置信度与识别框、OCR 候选区域、轮廓分割、四模型对比、硬件 Wiki、5 题段位测试、按角色登录分流、后台用户与成绩管理

### 快速启动

```powershell
python -m pip install -r web\backend\requirements.txt
cd web\frontend; npm install; npm run build; cd ..\..
python web\start_all.py --open      # 后端 :8000 + 前端 :5173
```

| 账号 | 密码 | 角色 | 登录后进入 |
|---|---|---|---|
| `admin` | `admin123` | 管理员 | 后台管理控制台 |
| `user` | `user123` | 普通用户 | 用户端图像检测 |
| `guest` | `guest123` | 普通用户 | 用户端图像检测 |

### Web 页面展示

> 截图由真实 Chrome（headless + CDP）在本地运行的页面上生成：`web/ui_check.py`（38 项）、`web/upload_check.py`（上传链路）与 `web/model_ui_check.py`（模型管理 / 模型选择 22 项），全部 0 失败、0 控制台错误。

| 登录与角色分流 | 用户端 · 图像检测 |
|---|---|
| ![登录与角色分流](web/screenshots/01-login.png) | ![用户端图像检测](web/screenshots/07-user-detect.png) |

| 用户上传识别实测（内存条 64.9%） | 模型对比（四 checkpoint 真实推理） |
|---|---|
| ![上传识别实测](web/screenshots/16-upload-check.png) | ![模型对比](web/screenshots/08-user-compare.png) |

| OCR 文本候选区域 | 轮廓分割 |
|---|---|
| ![OCR 候选区域](web/screenshots/08b-user-ocr.png) | ![轮廓分割](web/screenshots/08c-user-segment.png) |

| 硬件知识档案 | 知识库关键词检索 |
|---|---|
| ![硬件知识档案](web/screenshots/12-knowledge.png) | ![知识库检索](web/screenshots/12b-knowledge-search.png) |

| 段位测试说明 | 成绩单 · 段位评定 |
|---|---|
| ![段位测试说明](web/screenshots/09-quiz-intro.png) | ![成绩单](web/screenshots/10-quiz-result.png) |

| 我的测试记录 | 暗房模式（暗色主题） |
|---|---|
| ![我的测试记录](web/screenshots/11-history.png) | ![暗房模式](web/screenshots/13-dark-detect.png) |

| 管理端 · 数据概览 | 管理端 · 用户管理 |
|---|---|
| ![后台数据概览](web/screenshots/02-admin-overview.png) | ![用户管理](web/screenshots/03-admin-users.png) |

| 模型管理 · 注册表 | 识别页 · 模型切换 |
|---|---|
| ![模型管理](web/screenshots/17-admin-models.png) | ![模型选择](web/screenshots/18-user-model-select.png) |

| 新建用户弹窗 | 管理端 · 成绩记录 |
|---|---|
| ![新建用户弹窗](web/screenshots/04-admin-user-modal.png) | ![成绩记录](web/screenshots/05-admin-scores.png) |

| 成绩明细弹窗 | 移动端 · 登录 |
|---|---|
| ![成绩明细弹窗](web/screenshots/06-admin-score-detail.png) | ![移动端登录](web/screenshots/14-mobile-login.png) |

| 移动端 · 图像检测 | |
|---|---|
| ![移动端图像检测](web/screenshots/15-mobile-detect.png) | |

### 项目功能需求分析

| 需求（`web_goal.md`） | 落地实现 |
|---|---|
| 核心图形识别 | 复用 5 类 KD-MobileNetV3 分类器；上传 / 3 个预设样本 / 摄像头抽帧识别，展示类别、置信度、识别框、bbox、耗时与 Top-5 分布 |
| 硬件知识科普 | 置信率下方展示当前硬件摘要；独立知识库 5 类 × 4 条 = 20 条 wiki，支持分类切换与关键词检索 |
| 测试小游戏 | 随机 5 题（每类一张）四选一；交卷显示分数、S/A/B/C/D 等级、等级阶梯、随机极客评价与逐题复盘，成绩落库 |
| 用户 / 管理员双端 | 同一登录页按角色分流；普通用户仅用识别与测试，管理员可增删改查用户、查看/删除/清空全部成绩；未授权接口返回 403 |
| 前后端分离 | FastAPI REST API + Vue 3 SPA，独立端口启动，Bearer Token 鉴权，SQLite 持久化 |
| 视觉规范 | 零圆角、1px 精密网格、`4px 4px 0` 硬阴影、机械按压、十字准星与取景器角标、零蓝紫渐变 / 零毛玻璃 |
| 诚实标注 | OCR 未部署引擎，仅输出文本候选区域；识别框为“分类器 + 启发式区域提议”，非检测头 |

> 完整技术文档、接口表、数据表、限制与测试说明见 [`web/README.md`](web/README.md)；设计规范与任务计划见 [`web_plan.md`](web_plan.md)、[`web_goal.md`](web_goal.md)。

## 类别

`CPU`、`GPU`、`内存条`、`水冷`、`风冷`

## 目录结构

```
hardware_recognition/
├── 1.download_data.py      # ① 百度图片采集（依赖 requests，接口失效需重新抓包）
├── 2.split_data.py         # ② 旧版按 8:2 随机划分（已弃用，仅用于复现旧口径）
├── 3.train_cnn.py          # ③ 旧版轻量 CNN 训练（已弃用，仅用于复现旧口径）
├── 4.classifier_ui.py      # ④ Tkinter 识别界面（选图 / 摄像头）
├── 5.audit_data.py         # ⑤ 数据审计：重复 / 近重复 / 质量 / 标签噪声候选
├── 6.clean_data.py         # ⑥ 应用人工清洗决策 + 按重复簇做无泄漏划分
├── 7.train_teacher.py      # ⑦ 教师 ResNet18 训练 / K 折 OOF 标签筛查
├── 8.distill_student.py    # ⑧ 学生训练：CE 对照 或 知识蒸馏（--mode ce|kd）
├── 9.evaluate.py           # ⑨ 统一评估：同一测试集重测全部模型 + 对比图
├── 10.train_alexnet.py     # ⑩ AlexNet 实验：构建 / 训练 / Top-5 识别（参考 docx）
├── 11.evaluate_three_models.py  # ⑪ 新增三模型统一评估（写入 metrics_three_models.json）
├── hw_common.py            # 共享工具：数据 / 模型（含 AlexNet）/ 预处理 / 指标 / 绘图
├── requirements.txt
├── hardware_images/                # 原始 930 张（按类别分文件夹）
├── hardware_images_split/          # 旧 8:2 划分（186 张测试集，仅用于复现旧口径）
├── hardware_images_split_v2/       # ★ 清洗后 730 张：train 516 / val 70 / test 144
├── data_clean_overrides.json       # 172 条人工清洗决策（可编辑、可重跑）
├── models/
│   ├── hardware_classification_model.pth   # ★ 界面默认读取（当前 = KD·MobileNetV3）
│   ├── student_kd_mnv3.pth                 # 部署模型的副本（87.50%）
│   ├── student_basic_cnn.pth               # ★ 新增：基础 CNN（128px，57.64%）
│   ├── student_distill_mnv3.pth            # ★ 新增：蒸馏 MobileNetV3（224px，87.50%）
│   ├── alexnet_hardware.pth                # ★ 新增：AlexNet（224px，59.03%）
│   ├── student_ce_mnv3.pth                 # 无蒸馏对照（86.11%）
│   ├── teacher_resnet18.pth                # 教师 ResNet18（85.42%）
│   ├── student_ce128.pth / student_kd128.pth  # 原架构 CE/KD 对照（60.42% / 56.25%）
│   ├── legacy_baseline.pth                 # 旧模型备份（旧口径 64.52%）
│   └── pretrained/                         # ImageNet 预训练权重（离线可用，无需联网）
└── reports/                        # 审计、评估、图表、日志
    ├── metrics_comparison.json     # 全模型统一评估结果（唯一权威口径）
    ├── metrics_three_models.json   # ★ 新增三模型统一评估（含每类指标 / 混淆矩阵）
    ├── comparison_table.md         # 上面结果的 Markdown 表格
    ├── comparison_three_models.md  # ★ 新增三模型对比表
    ├── model_comparison_three.png  # ★ 新增三模型准确率对比图
    ├── audit.json / clean_manifest.json
    └── figures/                    # 混淆矩阵、训练曲线、准确率-延迟散点

web/                              # ★ 前后端分离 Web 版（FastAPI + Vue 3）
├── backend/
│   ├── app/                        # 路由 / 模型服务 / 模型注册表 / 知识库 / 测试 / 管理
│   ├── data/                       # SQLite / 密钥 / 样本与题目图片（可删除重建）
│   ├── prepare_assets.py           # 样本图 / 类别缩略图
│   ├── smoke_test.py               # 后端端到端测试（47 项）
│   ├── model_smoke_test.py         # ★ 模型管理 / 三模型识别测试（27 项）
│   └── run.py                      # 单独启动 API（:8000）
├── frontend/                       # Vue 3 + Vite + Vue Router + Tailwind
│   └── src/                        # views / components / lib / style.css
├── screenshots/                    # Web 页面截图 + report.json
├── start_all.py                    # 一键启动前后端（:8000 + :5173）
├── ui_check.py                     # 无头 Chrome UI 验证（38 项）
├── upload_check.py                 # 上传识别链路验证
├── model_ui_check.py               # ★ 模型管理 / 模型选择 UI 验证（22 项）
└── README.md                       # Web 版完整技术文档

web_plan.md                       # Web 任务计划书与执行结果
```

## 环境准备

```powershell
cd D:\hardware_recognition
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

- 本机实测环境：Windows + **Python 3.12** + PyTorch 2.15 **CPU**（无 CUDA）。代码不依赖 GPU，有 NVIDIA 显卡时按 https://pytorch.org 装 CUDA 版即可自动使用。
- **预训练权重已放在 `models/pretrained/`**，脚本优先读本地文件。若该目录缺失，`torchvision` 会自动联网下载，本机曾出现 SSL 证书链失败导致下载不通，所以务必保留这两个文件。
- `1.download_data.py` 需要 `requests`，其余脚本都不需要。

## 快速开始（只想用界面）

```powershell
cd D:\hardware_recognition
python 4.classifier_ui.py
```

模型文件已就位，界面可直接使用。控制台会打印模型结构、输入尺寸和预处理方式。

## 完整训练流程

所有命令都必须在 `hardware_recognition/` 目录下执行（脚本使用相对路径）。

```powershell
# ⑤ 数据审计（可选，清洗后复查用）
python 5.audit_data.py

# ⑥ 应用人工复核决策 + 按重复簇做无泄漏划分（重建 hardware_images_split_v2/）
python 6.clean_data.py --from-tsv reports/review_decisions.tsv

# ⑦ 教师 ResNet18（224px，约 21 分钟）
python 7.train_teacher.py --mode train --epochs 35

# ⑧ 学生：无蒸馏对照（约 4 分钟）
python 8.distill_student.py --mode ce --arch mobilenet_v3_small --img-size 224 --epochs 30 --tag ce_mnv3

# ⑧ 学生：知识蒸馏 + 部署（约 5 分钟）
python 8.distill_student.py --mode kd --arch mobilenet_v3_small --img-size 224 --epochs 30 --tag kd_mnv3 --deploy

# ⑨ 统一评估 + 图表
python 9.evaluate.py

# 界面无头验证（不开窗口，检查模型结构 / 预处理 / 抽检）
python reports/logs/verify_ui_headless.py

# ④ 打开界面
python 4.classifier_ui.py
```

`--deploy` 会把训练结果同时写成 `models/hardware_classification_model.pth`，界面立刻生效。

原架构的两组对照（`--arch hardware_cnn --img-size 128 --tag ce128` / `--tag kd128`）用于验证"从零训练的小网络做到头也只有 60%"，产物仍在 `models/` 下，`9.evaluate.py` 会自动纳入对比表，日常部署不需要重跑。

## 界面用法

- **选择图片**：选一张本地图片，显示在预览区；
- **打开摄像头**：实时预览摄像头画面（DSHOW 后端优先，自动预热取帧）；
- **开始识别**：对当前图片或摄像头画面做分类，显示**物品名称 + 置信度**；
- **关闭摄像头**：释放摄像头设备。直接关窗口也会自动释放。

## 实测结果

数据：清洗后 730 张（train 516 / val 70 / test 144）。

**统一口径：清洗后测试集 144 张（无泄漏）**，由 `python 9.evaluate.py` 生成，详见 `reports/metrics_comparison.json`：

| 模型 | 测试准确率 | Macro F1 | 参数量 | CPU 延迟 | 输入 |
|---|---|---|---|---|---|
| **学生 KD·MobileNetV3（当前部署）** | **87.50%**（126/144） | 0.876 | 1.52M | 4.3 ms | 224px |
| 学生 CE·MobileNetV3（无蒸馏） | 86.11%（124/144） | 0.866 | 1.52M | 4.3 ms | 224px |
| 教师 ResNet18 | 85.42%（123/144） | 0.861 | 11.18M | 7.2 ms | 224px |
| 学生 CE·原架构（无蒸馏） | 60.42%（87/144） | 0.609 | 2.34M | 1.3 ms | 128px |
| 学生 KD·原架构（有蒸馏） | 56.25%（81/144） | 0.554 | 2.34M | 1.3 ms | 128px |

部署模型的每类表现：

| 类别 | Precision | Recall | F1 |
|---|---|---|---|
| CPU | 0.920 | 0.920 | 0.920 |
| GPU | 0.812 | 0.839 | 0.825 |
| 内存条 | 0.906 | 0.935 | 0.921 |
| 水冷 | 0.920 | 0.719 | 0.807 |
| 风冷 | 0.833 | 1.000 | 0.909 |

## 新旧口径必须区分

| 口径 | 测试集 | 旧模型成绩 | 能不能横向比较 |
|---|---|---|---|
| **旧口径** | `hardware_images_split/test`（186 张，8:2 随机划分） | **64.52%**（120/186） | 只能和自己的历史比 |
| **新口径** | `hardware_images_split_v2/test`（144 张，清洗 + 按重复簇划分） | 88.89%（**不可引用**） | 所有 v2 模型用这个 |

两点必须注意：

1. **旧口径偏乐观**：旧测试集本身含约 19% 错标，且 186 张里有 12 张（6.5%）在训练集中存在同源副本。
2. **旧模型不能在新口径上评估**：v2 测试集与旧训练集来自同一批 930 张图，约 80% 的测试图旧模型训练时见过。它在 v2 上的 88.89% 是**记忆**，不是泛化。

`9.evaluate.py` 会同时复现旧口径（并校验与 checkpoint 记录的 `final_accuracy` 是否一致）和跑新口径，但旧模型那一行只在旧口径下有意义。

## 模型元信息机制

checkpoint 里自带 `arch`、`img_size`、`preprocess`（`center_crop` + `crop_pct=0.875`）等字段，界面和评估脚本都按它构建模型与预处理：

- **新模型**：按 `center_crop` 预处理（保持宽高比，短边缩放到 `img_size/0.875` 再中心裁剪）；
- **旧模型**（没有这些字段）：自动回退到 `Resize((128,128))` 挤压 + `HardwareCNN`，**旧模型文件仍可直接加载**。

推理预处理与训练/评估共用 `hw_common.py` 里的同一份定义（`build_eval_transform`），避免"训练用裁剪、界面用拉伸"这种隐性掉点。类别名也来自 checkpoint 的 `class_names`，界面无需硬编码。

## 已知限制

- 测试集只有 144 张，单类 25~32 张，准确率统计波动约 ±3~4 个百分点；87.50% / 86.11% / 85.42% 只能算同一档；
- 部署模型 ECE 0.139 偏高，界面显示的置信度偏乐观（平均高估约 14 个百分点），不要直接拿它做"低置信拒识"；
- 水冷召回 0.719 是最弱项，主要错法是把水冷显卡（水冷头 + 显卡）判成 GPU；
- 数据量偏小（730 张），继续扩数据仍是最有效的提升手段。

## 踩过的坑

1. **训练时不要运行 `6.clean_data.py`**：它会先删除 `hardware_images_split_v2/` 再重建，正在读数据集的训练进程会因文件消失而崩溃。只改决策文件时加 `--convert-only`，或先停下训练。
2. **PowerShell 5.1 写文件带 BOM**：`hw_common.load_json` 用 `utf-8-sig` 读，JSON 带 BOM 不会报错。自己解析 `reports/*.json` 时也要注意。
3. **tqdm 在非 TTY 下会刷爆日志**：统一用 `disable=None`（只在 TTY 下显示）。
4. **预训练权重必须本地化**：见上文"环境准备"。
5. **蒸馏时师生输入要对齐**：学生输入小于教师时，把学生那批增广图双线性上采样给教师，保证师生看到同一幅画面。
6. **`9.evaluate.py` 的旧口径校验比较精度**：`evaluate_model` 把 accuracy 四舍五入到 4 位，与 checkpoint 里的全精度 `final_accuracy` 比较时容差要用 1e-4，否则会出现"数字其实一致却报不一致"的假阴性。

## 说明

- 训练/推理的预处理必须一致：新模型是 `center_crop`，旧模型是 `Resize((128,128))`，由 checkpoint 元信息自动决定；
- Windows 下 DataLoader 的 `num_workers` 固定为 0；
- 重新训练并加 `--deploy` 会覆盖 `models/hardware_classification_model.pth`，需要保留旧模型请先备份（`legacy_baseline.pth` 就是这么来的）；
- 爬虫接口参数可能失效，失效时按 F12 → Network → Fetch/XHR 重新抓包，只改 `1.download_data.py` 里的 `self.url`；
- 实测新版接口还要求携带 `BAIDUID` Cookie，脚本已用同一个 `requests.Session` 先访问一次搜索页完成预热，若仍返回 `Forbid spider access`，可加大请求间隔或稍后再试。

## 进一步提升

详细分析与建议见《数据优化与模型蒸馏报告.md》第七节，优先级最高的四条：

1. **补"水冷显卡 / 分体式水冷冷头"样本**（30~50 张），直接针对水冷召回 0.719 这个唯一成规模的错误；
2. **置信度校准**：在 val 上做温度缩放，把 ECE 压到 0.05 以内，界面百分比才有意义；
3. **扩数据**：每类 400+ 张，优先补清洗后最少的 CPU（126）、风冷（129）；
4. **量化与导出**：INT8 动态量化或 ONNX，CPU 推理还能再快 1.5~2 倍，便于长期开摄像头。
