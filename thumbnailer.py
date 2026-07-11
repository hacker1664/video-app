# -*- coding: utf-8 -*-
"""缩略图生成器：后台线程用 ffmpeg 抽帧生成缩略图。"""
import os
import subprocess
import hashlib

from PyQt5.QtCore import QThread, pyqtSignal

from config import THUMB_DIR, THUMB_WIDTH, THUMB_HEIGHT, get_ffmpeg


def thumb_path_for(video_id, path):
    """根据视频 id 与路径生成稳定的缩略图文件路径。"""
    h = hashlib.md5(f"{video_id}_{path}".encode("utf-8")).hexdigest()[:12]
    return os.path.join(THUMB_DIR, f"{video_id}_{h}.jpg")


class Thumbnailer(QThread):
    """后台生成缩略图。"""
    thumbnail_ready = pyqtSignal(int, str)   # video_id, thumb_path
    finished_thumbs = pyqtSignal(int)        # 成功生成数量
    log = pyqtSignal(str)

    def __init__(self, videos, db):
        super().__init__()
        # videos: 需要生成缩略图的 video dict 列表
        self.videos = videos
        self.db = db
        self._stop = False
        self.ffmpeg = get_ffmpeg()

    def stop(self):
        self._stop = True

    def run(self):
        if not self.ffmpeg:
            self.log.emit("未找到 ffmpeg，无法生成缩略图")
            self.finished_thumbs.emit(0)
            return
        done = 0
        for v in self.videos:
            if self._stop:
                break
            vid = v["id"]
            path = v["path"]
            out = thumb_path_for(vid, path)
            if os.path.exists(out) and os.path.getsize(out) > 0:
                self.db.set_thumbnail(vid, out)
                self.thumbnail_ready.emit(vid, out)
                done += 1
                continue
            duration = v.get("duration", 0) or 0
            ts = max(1.0, duration * 0.1) if duration > 2 else 1.0
            vf = (f"scale={THUMB_WIDTH}:{THUMB_HEIGHT}:"
                  f"force_original_aspect_ratio=decrease,"
                  f"pad={THUMB_WIDTH}:{THUMB_HEIGHT}:(ow-iw)/2:(oh-ih)/2:black")
            try:
                proc = subprocess.run(
                    [self.ffmpeg, "-y", "-ss", f"{ts:.2f}", "-i", path,
                     "-frames:v", "1", "-vf", vf, "-q:v", "4", out],
                    capture_output=True, timeout=20)
                if os.path.exists(out) and os.path.getsize(out) > 0:
                    self.db.set_thumbnail(vid, out)
                    self.thumbnail_ready.emit(vid, out)
                    done += 1
                else:
                    self.thumbnail_ready.emit(vid, "")
            except Exception:
                self.thumbnail_ready.emit(vid, "")
        self.finished_thumbs.emit(done)
