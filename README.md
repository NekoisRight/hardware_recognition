# 电脑硬件图像识别系统

以百度图片采集数据，训练一个 5 类图像分类器，并用 Tkinter 图形界面完成本地图片 / 摄像头识别。

当前部署模型：**MobileNetV3-Small + 知识蒸馏**，清洗后无泄漏测试集 **87.50%**，1.52M 参数，CPU 单张约 4.3 ms。

## Web 版（前后端分离）

在原有 Tkinter 桌面版之外，新增了 FastAPI + Vue 3 的 Web 版本，视觉为「古典测绘档案 × 硬朗终端粗野主义」：

- 用户端：图片上传 / 摄像头实时识别、置信度与识别框、OCR 候选区域、轮廓分割、四模型对比、硬件知识库、硬件辨识段位测试与个人成绩；
- 管理端：醒目的后台界面、数据概览、用户增删改查、全部测试成绩查看与删除；
- 同一登录页按角色分流：`admin / admin123` → 后台，`user / user123` → 用户端。

```powershell
python -m pip install -r web\backend\requirements.txt
cd web\frontend; npm install; npm run build; cd ..\..
python web\start_all.py --open      # 后端 :8000 + 前端 :5173
```

详见 [`web/README.md`](web/README.md)，设计规范与任务计划见 [`web_plan.md`](web_plan.md)。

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
├── hw_common.py            # 共享工具：数据 / 模型 / 预处理 / 指标 / 绘图
├── requirements.txt
├── hardware_images/                # 原始 930 张（按类别分文件夹）
├── hardware_images_split/          # 旧 8:2 划分（186 张测试集，仅用于复现旧口径）
├── hardware_images_split_v2/       # ★ 清洗后 730 张：train 516 / val 70 / test 144
├── data_clean_overrides.json       # 172 条人工清洗决策（可编辑、可重跑）
├── models/
│   ├── hardware_classification_model.pth   # ★ 界面默认读取（当前 = KD·MobileNetV3）
│   ├── student_kd_mnv3.pth                 # 部署模型的副本（87.50%）
│   ├── student_ce_mnv3.pth                 # 无蒸馏对照（86.11%）
│   ├── teacher_resnet18.pth                # 教师 ResNet18（85.42%）
│   ├── student_ce128.pth / student_kd128.pth  # 原架构 CE/KD 对照（60.42% / 56.25%）
│   ├── legacy_baseline.pth                 # 旧模型备份（旧口径 64.52%）
│   └── pretrained/                         # ImageNet 预训练权重（离线可用，无需联网）
└── reports/                        # 审计、评估、图表、日志
    ├── metrics_comparison.json     # 全模型统一评估结果（唯一权威口径）
    ├── comparison_table.md         # 上面结果的 Markdown 表格
    ├── audit.json / clean_manifest.json
    └── figures/                    # 混淆矩阵、训练曲线、准确率-延迟散点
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
