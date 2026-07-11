# -*- coding: utf-8 -*-
"""全局配置与共享常量。"""
import os
import sys


def _resolve_base_dir():
    """定位应用数据所在目录。
    PyInstaller 打包后 sys.frozen 为真，__file__ 指向临时解压目录，
    此时数据应放在 exe 同级目录，避免数据库与缩略图丢失。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


# 应用数据目录（与程序/exe 同级的 data 文件夹）
BASE_DIR = _resolve_base_dir()
APP_DATA_DIR = os.path.join(BASE_DIR, "data")
THUMB_DIR = os.path.join(APP_DATA_DIR, "thumbnails")
DB_PATH = os.path.join(APP_DATA_DIR, "video_manager.db")

os.makedirs(THUMB_DIR, exist_ok=True)

# 支持的视频扩展名
VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v",
    ".mpg", ".mpeg", ".mpe", ".3gp", ".3g2", ".ts", ".vob", ".ogv",
    ".rm", ".rmvb", ".asf", ".f4v", ".mts", ".m2ts",
}

# 缩略图尺寸
THUMB_WIDTH = 320
THUMB_HEIGHT = 200


def get_ffmpeg():
    """返回 imageio-ffmpeg 自带的 ffmpeg 可执行文件路径。"""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None
