# -*- coding: utf-8 -*-
"""服务端摄像头：浏览器无法授权时的兜底方案（与 Tkinter 版相同的 DSHOW/MSMF 策略）。"""

import threading
import time
from typing import Optional

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None


class CameraService:
    def __init__(self) -> None:
        self._cap = None
        self._lock = threading.Lock()
        self._last_error: Optional[str] = None
        self._opened_at: Optional[float] = None
        self._frame_count = 0

    @property
    def available(self) -> bool:
        return cv2 is not None

    def _open_locked(self, index: int = 0, width: int = 640, height: int = 360):
        if cv2 is None:
            raise RuntimeError('未安装 opencv-python，无法使用服务端摄像头')
        last_error = None
        for backend_name, backend in (('DSHOW', cv2.CAP_DSHOW), ('MSMF', cv2.CAP_MSMF),
                                      ('DEFAULT', cv2.CAP_ANY)):
            try:
                cap = cv2.VideoCapture(index, backend)
            except Exception as exc:
                last_error = f'{backend_name}: {exc}'
                continue
            if not cap.isOpened():
                cap.release()
                last_error = f'{backend_name}: 设备未就绪'
                continue
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            for _ in range(6):
                ok, _frame = cap.read()
                if ok:
                    self._cap = cap
                    self._frame_count = 0
                    self._opened_at = time.time()
                    self._last_error = None
                    return {'index': index, 'backend': backend_name,
                            'width': width, 'height': height}
                time.sleep(0.08)
            cap.release()
            last_error = f'{backend_name}: 预热取帧失败'
        raise RuntimeError(f'无法打开摄像头（{last_error or "未知错误"}）')

    def open(self, index: int = 0) -> dict:
        with self._lock:
            if self._cap is not None and self._cap.isOpened():
                return self.status()
            self._close_locked()
            info = self._open_locked(index)
            return self.status(extra=info)

    def close(self) -> dict:
        with self._lock:
            self._close_locked()
            return self.status()

    def _close_locked(self) -> None:
        cap, self._cap = self._cap, None
        self._opened_at = None
        self._frame_count = 0
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass

    def status(self, extra: Optional[dict] = None) -> dict:
        opened = self._cap is not None and self._cap.isOpened()
        return {
            'available': self.available,
            'opened': opened,
            'backend': (extra or {}).get('backend'),
            'index': (extra or {}).get('index', 0),
            'uptime_sec': round(time.time() - self._opened_at, 1) if opened and self._opened_at else 0,
            'frames': self._frame_count,
            'error': self._last_error,
            'note': '服务端摄像头通过 OpenCV 读取本机设备；浏览器摄像头优先。',
        }

    def read_jpeg(self, quality: int = 82) -> bytes:
        with self._lock:
            if not self.available:
                raise RuntimeError('未安装 opencv-python，无法读取摄像头')
            if self._cap is None or not self._cap.isOpened():
                raise RuntimeError('摄像头未开启，请先调用 /api/camera/open')
            ok, frame = False, None
            for _ in range(3):  # 丢无效帧
                ok, frame = self._cap.read()
                if ok and frame is not None and float(np.mean(frame)) > 0.5:
                    break
                time.sleep(0.03)
            if not ok or frame is None:
                self._last_error = '读取帧失败（设备占用或已断开）'
                raise RuntimeError(self._last_error)
            self._frame_count += 1
            params = [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)]
            ok, buf = cv2.imencode('.jpg', frame, params)
            if not ok:
                raise RuntimeError('JPEG 编码失败')
            return buf.tobytes()


camera_service = CameraService()
