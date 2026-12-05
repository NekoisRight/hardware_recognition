# 电脑硬件图像识别系统

面向 CPU、GPU、内存条、水冷、风冷 5 类电脑硬件的图像分类项目，包含 **Tkinter 桌面识别界面** 和 **FastAPI + Vue 3 前后端分离 Web 端**。

当前部署模型：**MobileNetV3-Small + 知识蒸馏**，无泄漏测试集准确率 **87.50%**，参数量 1.52M，CPU 单张约 4.3 ms。

系统现有 **8 个可切换模型、5 种架构**，识别页可选择模型，对比页会对同一张图运行全部已启用模型。

---

## 功能概览

- **桌面端**：选择本地图片或打开摄像头，输出硬件类别与置信度。
- **Web 用户端**：图片上传 / 摄像头识别、识别框、置信度过滤、Top-5 分布、硬件知识库、5 题硬件辨识测试、个人记录。
- **Web 管理端**：数据概览、用户管理、成绩管理、模型管理（部署切换 / 启停 / 上传 / 删除 / 重载）。
- **模型对比**：对全部启用模型在同一样本上真实推理，展示 Top-1、置信度、测试准确率、延迟与投票共识。
- **模型管理**：注册表持久化在 `models/model_registry.json`，默认部署仍为 `student_kd_mnv3`。

## 模型与指标

统一测试集：`hardware_images_split_v2/test`，144 张，5 类，按重复簇做无泄漏划分。

| 模型 | 架构 | 输入 | 准确率 | Macro F1 | ECE | 参数量 | CPU 延迟 |
|---|---|---|---|---|---|---|---|
| **KD·MobileNetV3（部署）** | MobileNetV3-Small | 224px | **87.50%** | 87.64% | 0.139 | 1.52M | 4.3 ms |
| 蒸馏模型 | MobileNetV3-Small | 224px | 87.50% | 87.64% | 0.139 | 1.52M | 6.1 ms |
| ResNet50（迁移学习） | ResNet50 | 224px | **86.81%** | 87.01% | 0.075 | 23.52M | 22.4 ms |
| CE·MobileNetV3 | MobileNetV3-Small | 224px | 86.11% | 86.56% | 0.092 | 1.52M | 4.3 ms |
| 教师模型 | ResNet18 | 224px | 85.42% | 86.06% | 0.094 | 11.18M | 7.2 ms |
| 原架构 CE | HardwareCNN | 128px | 60.42% | 60.85% | 0.102 | 2.34M | 1.3 ms |
| AlexNet | AlexNet | 224px | 59.03% | 59.37% | 0.106 | 58.30M | 7.0 ms |
| 基础卷积神经网络 | HardwareCNN | 128px | 57.64% | 57.40% | 0.104 | 2.34M | 1.5 ms |

- 5 种架构：`HardwareCNN`、`MobileNetV3-Small`、`AlexNet`、`ResNet18`、`ResNet50`。
- ResNet50 参考 `../基于Resnet50的cifar100图片分类.pdf`，使用 ImageNet 预训练权重在硬件 5 类数据上微调 15 epochs。
- ResNet50 的独立训练脚本、训练曲线和混淆矩阵见 [`../resnet50_supplement/`](../resnet50_supplement/)。
- 完整指标：`reports/metrics_comparison.json`、`reports/metrics_three_models.json`、`reports/metrics_resnet50.json`。

> 测试集仅 144 张，单类 25–32 张，准确率存在约 ±3–4 个百分点波动；表中同档模型不宜过度比较名次。

## 快速开始

### 环境

- Windows 10/11
- Python 3.10+（实测 3.12）
- Node.js 18+ / npm
- PyTorch CPU 即可运行，有 NVIDIA GPU 时可安装 CUDA 版自动加速

### 安装依赖

```powershell
cd hardware_recognition

# Python：训练 / 推理 / 后端
python -m pip install -r requirements.txt
python -m pip install -r web\backend\requirements.txt

# 前端：安装依赖并构建
cd web\frontend
npm install
npm run build
cd ..\..
```

### 启动 Web 端

```powershell
python web\start_all.py --open
```

- 前端：`http://127.0.0.1:5173/#/login`
- 后端：`http://127.0.0.1:8000`
- Swagger：`http://127.0.0.1:8000/docs`

首次启动会自动创建 SQLite 数据库和演示账号；账号定义见 `web/backend/app/config.py` 的 `SEED_USERS`。登录后请及时修改密码。

### 启动桌面端

```powershell
python 4.classifier_ui.py
```

模型已随项目提供，界面可直接使用；控制台会打印当前模型、输入尺寸与预处理方式。

### 分别启动前后端（开发）

```powershell
# 终端 A
python web\backend\run.py --reload

# 终端 B
cd web\frontend
npm run dev
```

## 数据集

| 数据目录 | 说明 |
|---|---|
| `hardware_images/` | 原始爬取图片，约 930 张，5 类 |
| `hardware_images_split_v2/` | 清洗后无泄漏划分：train 516 / val 70 / test 144 |
| `hardware_images_split/` | 旧版 8:2 随机划分，仅用于复现历史口径，不作为新模型评估依据 |

类别顺序固定为：`CPU`、`GPU`、`内存条`、`水冷`、`风冷`。

## 项目结构

```text
hardware_recognition/
├── 1.download_data.py              # 图片采集
├── 2.split_data.py                 # 旧版随机划分（历史口径）
├── 3.train_cnn.py                  # 旧版轻量 CNN 训练
├── 4.classifier_ui.py              # Tkinter 识别界面
├── 5.audit_data.py                 # 数据审计
├── 6.clean_data.py                 # 清洗与无泄漏划分
├── 7.train_teacher.py              # ResNet18 教师模型
├── 8.distill_student.py            # CE / 知识蒸馏学生训练
├── 9.evaluate.py                   # 统一评估
├── 10.train_alexnet.py             # AlexNet 实验
├── 11.evaluate_three_models.py     # 新增三模型统一评估
├── hw_common.py                    # 数据、模型、评估、绘图共享工具
├── data_clean_overrides.json       # 人工清洗决策
├── models/                         # 8 个 checkpoint + 预训练权重
├── reports/                        # 指标、混淆矩阵、训练曲线
├── hardware_images*/               # 原始数据与划分
└── web/
    ├── backend/                    # FastAPI + SQLite + 模型注册表
    ├── frontend/                   # Vue 3 + Vite + Tailwind
    ├── screenshots/                # 页面截图
    ├── start_all.py                # 一键启动
    ├── ui_check.py                 # 浏览器 UI 验证
    └── README.md                   # Web 详细技术文档
```

前端 `node_modules/` 与 `dist/` 属于可再生成的依赖/构建产物，不随项目源码保留；按上方安装命令重建即可。

## 模型管理与接口

管理端入口：`/admin/models`。

- 模型清单、部署切换、启用/停用、上传 `.pth/.pt`、删除上传模型、重载注册表。
- 内置模型不可删除；部署中的模型不可停用或删除。
- 上传时会校验架构、输入尺寸、类别顺序和 state_dict。
- 识别接口支持 `model_key`；未指定时使用部署模型。
- 对比接口自动纳入所有已启用模型，当前为 8 个。

常用接口（前缀 `/api`）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/model/info` | 部署模型、模型清单、类别、数据集信息 |
| POST | `/predict` | 上传图片识别；`mode=detect/ocr/segment/compare` |
| POST | `/predict/sample` | 预设样本识别，可指定 `model_key` |
| POST | `/predict/compare` | 上传图片做全部模型对比 |
| GET | `/models` | 模型注册表清单 |
| POST | `/admin/models/{key}/deploy` | 切换部署模型（管理员） |
| PATCH | `/admin/models/{key}` | 启用/停用、修改名称/备注（管理员） |
| POST | `/admin/models/upload` | 上传并登记 checkpoint（管理员） |
| DELETE | `/admin/models/{key}` | 删除上传模型（管理员） |
| POST | `/admin/models/reload` | 重载注册表与推理缓存（管理员） |

完整接口、数据库结构与前端说明见 [`web/README.md`](web/README.md)。

## 验证

```powershell
# 后端端到端
python web\backend\smoke_test.py

# 模型管理 / 识别 / 对比
python web\backend\model_smoke_test.py

# 浏览器 UI 验证（需要本机 Chrome/Edge）
python web\ui_check.py
python web\model_ui_check.py
python web\upload_check.py
```

最近一次验证结果：

- 后端冒烟：47 项通过
- 模型管理冒烟：27 项通过
- UI 检查：38 项通过，0 控制台错误
- 模型选择 / 模型管理 UI：22 项通过，0 控制台错误
- 模型选择器与对比页已确认包含 ResNet50；对比页返回 8 个模型

## 已知限制

- 数据集规模较小，测试集仅 144 张，指标存在统计波动。
- 部署模型 ECE≈0.139，置信度偏乐观，不建议直接用于低置信拒识。
- 识别框来自分类器 + OpenCV 启发式区域提议，不属于训练过的检测头。
- OCR 模式未部署 OCR 引擎，只输出文本候选区域。
- 项目定位为本地演示：无 HTTPS、无速率限制、无 CSRF 防护，不应直接暴露到公网。
- SQLite + 单进程 Uvicorn 适合单机演示，多用户部署建议更换数据库与正式服务方案。

## 页面预览

> 截图为功能演示版本，模型数量与列表以当前注册表和实际页面为准。

| 登录 / 角色分流 | 用户端 · 图像检测 |
|---|---|
| ![登录](web/screenshots/01-login.png) | ![图像检测](web/screenshots/07-user-detect.png) |

| 模型对比 | 模型管理 |
|---|---|
| ![模型对比](web/screenshots/08-user-compare.png) | ![模型管理](web/screenshots/17-admin-models.png) |

## 说明

- 训练、评估、推理共用同一套预处理定义，避免训练/推理不一致。
- `models/pretrained/` 提供离线预训练权重；缺失时 torchvision 会尝试联网下载。
- Windows 下 DataLoader 的 `num_workers` 固定为 0。
- 重新训练部署模型前请备份 `models/hardware_classification_model.pth`。
- 数据爬虫接口可能变化，失效时按浏览器 Network 面板重新抓包并更新请求参数。
- 文档不记录本机绝对路径、演示账号密码或访问令牌；运行期数据库与签名密钥位于 `web/backend/data/`，请勿公开或提交到代码仓库。