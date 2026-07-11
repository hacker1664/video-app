# -*- coding: utf-8 -*-
"""视频扫描器：后台线程扫描指定目录，获取文件元数据。"""
import os
import re
import string
import subprocess

from PyQt5.QtCore import QThread, pyqtSignal

from config import VIDEO_EXTENSIONS, get_ffmpeg

DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
RES_RE = re.compile(r"Stream.*Video:.*?(\d{2,5})x(\d{2,5})")


def list_windows_drives():
    """枚举 Windows 可用盘符，如 ['C:\\', 'D:\\']。"""
    drives = []
    for letter in string.ascii_uppercase:
        drv = f"{letter}:\\"
        if os.path.exists(drv):
            drives.append(drv)
    return drives


def get_video_info(path, ffmpeg_exe):
    """用 ffmpeg 读取时长(秒)与分辨率。返回 (duration, width, height)。"""
    if not ffmpeg_exe:
        return 0.0, 0, 0
    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-i", path],
            capture_output=True, text=True, timeout=15)
        output = proc.stderr or ""
        duration = 0.0
        width = height = 0
        m = DURATION_RE.search(output)
        if m:
            h, mi, s = m.groups()
            duration = int(h) * 3600 + int(mi) * 60 + float(s)
        m2 = RES_RE.search(output)
        if m2:
            width, height = int(m2.group(1)), int(m2.group(2))
        return duration, width, height
    except Exception:
        return 0.0, 0, 0


class Scanner(QThread):
    """后台扫描线程。"""
    progress = pyqtSignal(int, str)          # 已发现数量, 当前路径
    video_found = pyqtSignal(dict)           # 单个视频信息
    finished_scan = pyqtSignal(int, int)     # 总数, 新增数
    log = pyqtSignal(str)

    def __init__(self, roots, db):
        super().__init__()
        self.roots = roots
        self.db = db
        self._stop = False
        self.ffmpeg = get_ffmpeg()

    def stop(self):
        self._stop = True

    def run(self):
        total = 0
        new_count = 0
        existing_paths = set()
        # 收集文件
        files = []
        for root in self.roots:
            if self._stop:
                break
            self.log.emit(f"正在扫描: {root}")
            for dirpath, dirnames, filenames in os.walk(root):
                if self._stop:
                    break
                # 跳过无权限目录与系统隐藏目录
                dirnames[:] = [d for d in dirnames
                               if not d.startswith(".") and d not in
                               ("System Volume Information", "$Recycle.Bin",
                                "Windows", "Program Files", "Program Files (x86)")]
                for fn in filenames:
                    ext = os.path.splitext(fn)[1].lower()
                    if ext in VIDEO_EXTENSIONS:
                        files.append(os.path.join(dirpath, fn))
        self.log.emit(f"发现 {len(files)} 个视频文件，正在读取信息…")

        for path in files:
            if self._stop:
                break
            try:
                st = os.stat(path)
            except OSError:
                continue
            existing_paths.add(path)
            filename = os.path.basename(path)
            ext = os.path.splitext(filename)[1].lower()
            # 检查是否需要更新（按修改时间判断是否重新读取元数据）
            old = self.db.get_video_by_path(path)
            modified = st.st_mtime
            need_meta = True
            if old and old.get("modified"):
                try:
                    if abs(float(old["modified"]) - modified) < 1.0 \
                            and old.get("duration", 0) > 0:
                        need_meta = False
                except (ValueError, TypeError):
                    pass
            if need_meta:
                duration, width, height = get_video_info(path, self.ffmpeg)
            else:
                duration = old["duration"]
                width = old["width"]
                height = old["height"]
            info = {
                "path": path, "filename": filename, "extension": ext,
                "size": st.st_size, "duration": duration,
                "width": width, "height": height, "modified": str(modified),
            }
            vid = self.db.upsert_video(
                path, filename, ext, st.st_size, duration, width, height,
                str(modified))
            info["id"] = vid
            if not old:
                new_count += 1
            total += 1
            self.video_found.emit(info)
            if total % 20 == 0:
                self.progress.emit(total, path)
        # 清理已删除的文件
        deleted = self.db.remove_missing(list(existing_paths))
        if deleted:
            self.log.emit(f"清理 {len(deleted)} 个已不存在的记录")
        self.finished_scan.emit(total, new_count)
