# -*- coding: utf-8 -*-
"""Web 端全局配置：路径、模型、认证与业务常量。"""

from pathlib import Path

# 目录：web/backend/app/config.py -> 项目根
APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
WEB_DIR = BACKEND_DIR.parent
ROOT_DIR = WEB_DIR.parent

DATA_DIR = BACKEND_DIR / 'data'
MEDIA_DIR = DATA_DIR / 'media'
SAMPLE_DIR = MEDIA_DIR / 'samples'
CLASS_THUMB_DIR = MEDIA_DIR / 'class'
QUIZ_IMAGE_DIR = MEDIA_DIR / 'quiz'
UPLOAD_DIR = MEDIA_DIR / 'uploads'
DB_PATH = DATA_DIR / 'app.db'
SECRET_PATH = DATA_DIR / 'secret.key'

# 模型与数据
MODEL_PATH = ROOT_DIR / 'models' / 'hardware_classification_model.pth'
MODELS_DIR = ROOT_DIR / 'models'
TEST_SPLIT_DIR = ROOT_DIR / 'hardware_images_split_v2' / 'test'
REPORTS_DIR = ROOT_DIR / 'reports'
METRICS_PATH = ROOT_DIR / 'reports' / 'metrics_comparison.json'
THREE_MODEL_METRICS_PATH = ROOT_DIR / 'reports' / 'metrics_three_models.json'
# 追加的 ResNet50 指标（独立训练产物复制到原项目 reports/ 下）
RESNET50_METRICS_PATH = ROOT_DIR / 'reports' / 'metrics_resnet50.json'
MODEL_REGISTRY_PATH = MODELS_DIR / 'model_registry.json'
KNOWLEDGE_PATH = APP_DIR / 'knowledge.json'
SAMPLES_MANIFEST = DATA_DIR / 'samples.json'

CLASS_NAMES = ['CPU', 'GPU', '内存条', '水冷', '风冷']
CLASS_LABELS = {
    'CPU': '中央处理器',
    'GPU': '图形处理器 / 显卡',
    '内存条': '内存条 / DRAM',
    '水冷': '一体式水冷散热',
    '风冷': '风冷散热器',
}
CLASS_ACCENTS = {
    'CPU': '#C2410C',
    'GPU': '#B91C1C',
    '内存条': '#15803D',
    '水冷': '#0F766E',
    '风冷': '#57534E',
}
# 静态资源文件名用的 ASCII 代号（避免中文 URL 在不同静态服务器上出问题）
CLASS_SLUGS = {
    'CPU': 'CPU',
    'GPU': 'GPU',
    '内存条': 'RAM',
    '水冷': 'AIO',
    '风冷': 'AIR',
}

# 可对比模型（key = checkpoint 文件名去掉后缀）
COMPARE_MODELS = [
    {
        'key': 'student_kd_mnv3',
        'label': 'DEPLOYED · KD-MobileNetV3',
        'path': MODELS_DIR / 'hardware_classification_model.pth',
        'note': '当前部署：知识蒸馏 MobileNetV3-Small',
    },
    {
        'key': 'student_ce_mnv3',
        'label': 'CE-MobileNetV3',
        'path': MODELS_DIR / 'student_ce_mnv3.pth',
        'note': '无蒸馏对照',
    },
    {
        'key': 'teacher_resnet18',
        'label': 'TEACHER · ResNet18',
        'path': MODELS_DIR / 'teacher_resnet18.pth',
        'note': '教师模型 224px',
    },
    {
        'key': 'student_ce128',
        'label': 'CE-HardwareCNN · 128px',
        'path': MODELS_DIR / 'student_ce128.pth',
        'note': '原架构对照',
    },
]

# 认证
TOKEN_TTL_SECONDS = 12 * 3600
QUIZ_TOKEN_TTL_SECONDS = 3600
PASSWORD_ITERATIONS = 120_000
MIN_PASSWORD_LENGTH = 6

# 上传限制
MAX_UPLOAD_BYTES = 16 * 1024 * 1024
MAX_IMAGE_SIDE = 4096
ALLOWED_CONTENT_TYPES = {'image/jpeg', 'image/png', 'image/webp', 'image/bmp'}

# 默认账号（首次启动写入；管理员可在后台修改）
SEED_USERS = [
    {'username': 'admin', 'password': 'admin123', 'display_name': '档案管理员', 'role': 'admin'},
    {'username': 'user', 'password': 'user123', 'display_name': '见习观测员', 'role': 'user'},
    {'username': 'guest', 'password': 'guest123', 'display_name': '访客终端', 'role': 'user'},
]

# 服务
API_PREFIX = '/api'
MEDIA_PREFIX = '/media'
FRONTEND_ORIGINS = [
    'http://127.0.0.1:5173',
    'http://localhost:5173',
    'http://127.0.0.1:4173',
    'http://localhost:4173',
    'http://127.0.0.1:8000',
    'http://localhost:8000',
]

APP_TITLE = 'OPTIC-ARCHIVE // 硬件视觉识别评测终端 API'
APP_VERSION = '2.4.0'


def ensure_dirs() -> None:
    for p in (DATA_DIR, MEDIA_DIR, SAMPLE_DIR, CLASS_THUMB_DIR,
              QUIZ_IMAGE_DIR, UPLOAD_DIR):
        p.mkdir(parents=True, exist_ok=True)
