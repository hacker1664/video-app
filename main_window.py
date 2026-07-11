# -*- coding: utf-8 -*-
"""主窗口：缩略图网格 + 侧边栏 + 搜索筛选排序 + 详情面板。"""
import os

from PyQt5.QtCore import Qt, QSize, QRectF
from PyQt5.QtGui import QPixmap, QPainter, QColor, QFont, QIcon
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QPushButton, QLineEdit, QComboBox, QLabel, QDockWidget, QTreeWidget,
    QTreeWidgetItem, QMenu, QAction, QInputDialog, QMessageBox, QFileDialog,
    QCheckBox, QDialog, QGroupBox, QStatusBar, QAbstractItemView, QSlider)

from config import DB_PATH, THUMB_WIDTH, THUMB_HEIGHT
from database import Database
from scanner import Scanner, list_windows_drives
from thumbnailer import Thumbnailer, thumb_path_for
from video_player import VideoPlayerWindow, fmt_time


def fmt_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def fmt_duration(sec):
    if not sec:
        return "00:00"
    s = int(sec)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def decorate_thumbnail(thumb_path, duration, is_favorite, size):
    """合成带时长角标与收藏星标的缩略图。"""
    if not thumb_path or not os.path.exists(thumb_path):
        return None
    pm = QPixmap(thumb_path)
    if pm.isNull():
        return None
    pm = pm.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    pm = pm.copy((pm.width() - size.width()) // 2,
                 (pm.height() - size.height()) // 2, size.width(), size.height())
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    # 时长角标
    if duration:
        text = fmt_duration(duration)
        font = QFont("Segoe UI", 8)
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text) + 10
        th = fm.height() + 4
        rect = QRectF(size.width() - tw - 5, size.height() - th - 5, tw, th)
        painter.setBrush(QColor(0, 0, 0, 180))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(rect, 3, 3)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(rect, Qt.AlignCenter, text)
    # 收藏星标
    if is_favorite:
        star = "★"
        font = QFont("Segoe UI", 12)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(255, 200, 0))
        painter.drawText(6, 2, size.width() - 12, 22, Qt.AlignLeft | Qt.AlignTop, star)
    painter.end()
    return pm


class ScanDialog(QDialog):
    """扫描目录选择对话框。"""
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择扫描目录")
        self.resize(420, 460)
        self.db = db
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("选择要扫描的盘符 / 目录："))
        self.drive_checks = []
        grp = QGroupBox("盘符")
        gl = QVBoxLayout(grp)
        for d in list_windows_drives():
            cb = QCheckBox(f"{d}  （整个盘）")
            cb.setChecked(d == "C:\\")
            self.drive_checks.append((d, cb))
            gl.addWidget(cb)
        layout.addWidget(grp)

        self.extra_dirs = []
        grp2 = QGroupBox("自定义目录")
        g2 = QVBoxLayout(grp2)
        self.dir_list = QTreeWidget()
        self.dir_list.setHeaderHidden(True)
        g2.addWidget(self.dir_list)
        row = QHBoxLayout()
        btn_add = QPushButton("添加文件夹")
        btn_add.clicked.connect(self.add_folder)
        btn_common = QPushButton("常用目录")
        btn_common.clicked.connect(self.add_common)
        row.addWidget(btn_add)
        row.addWidget(btn_common)
        g2.addLayout(row)
        layout.addWidget(grp2)

        # 恢复上次选择
        saved = self.db.get_setting("scan_roots", "")
        if saved:
            for d in saved.split("|"):
                if d and os.path.isdir(d):
                    QTreeWidgetItem(self.dir_list, [d])
                    self.extra_dirs.append(d)

        btns = QHBoxLayout()
        ok = QPushButton("开始扫描")
        ok.clicked.connect(self.accept)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        btns.addWidget(ok)
        btns.addWidget(cancel)
        layout.addLayout(btns)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "选择文件夹")
        if d and d not in self.extra_dirs:
            QTreeWidgetItem(self.dir_list, [d])
            self.extra_dirs.append(d)

    def add_common(self):
        home = os.path.expanduser("~")
        candidates = ["Videos", "Downloads", "Desktop", "Pictures"]
        menu = QMenu(self)
        for c in candidates:
            p = os.path.join(home, c)
            if os.path.isdir(p):
                act = QAction(c, self)
                act.triggered.connect(lambda checked, pp=p: self._add_dir(pp))
                menu.addAction(act)
        menu.exec_(self.mapToGlobal(self.rect().center()))

    def _add_dir(self, d):
        if d not in self.extra_dirs:
            QTreeWidgetItem(self.dir_list, [d])
            self.extra_dirs.append(d)

    def selected_roots(self):
        roots = []
        for d, cb in self.drive_checks:
            if cb.isChecked():
                roots.append(d)
        roots.extend(self.extra_dirs)
        # 保存
        self.db.set_setting("scan_roots", "|".join(roots))
        return roots


GLOBAL_STYLE = """
QMainWindow, QDialog { background: #252526; }
QMenuBar { background: #2d2d30; color: #e6e6e6; }
QMenuBar::item:selected { background: #3e3e42; }
QMenu { background: #2d2d30; color: #e6e6e6; border: 1px solid #3e3e42; }
QMenu::item:selected { background: #007acc; }
QToolBar { background: #2d2d30; border: none; spacing: 4px; padding: 3px; }
QLineEdit, QComboBox {
    background: #3c3c3c; color: #e6e6e6; border: 1px solid #3e3e42;
    border-radius: 3px; padding: 4px 6px;
}
QLineEdit:focus { border: 1px solid #007acc; }
QPushButton {
    background: #3c3c3c; color: #e6e6e6; border: 1px solid #3e3e42;
    border-radius: 3px; padding: 5px 10px;
}
QPushButton:hover { background: #4c4c4c; }
QPushButton:pressed { background: #007acc; }
QListWidget {
    background: #1e1e1e; border: none; outline: none;
}
QListWidget::item { border-radius: 4px; }
QListWidget::item:selected { background: #094771; }
QTreeWidget {
    background: #2d2d30; color: #e6e6e6; border: 1px solid #3e3e42;
}
QTreeWidget::item:selected { background: #094771; }
QStatusBar { background: #007acc; color: #ffffff; }
QGroupBox { color: #cccccc; border: 1px solid #3e3e42; border-radius: 4px;
            margin-top: 10px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
QLabel { color: #e6e6e6; }
QCheckBox { color: #e6e6e6; }
QSlider::groove:horizontal { height: 4px; background: #3e3e42; border-radius: 2px; }
QSlider::handle:horizontal { background: #007acc; width: 12px; margin: -5px 0;
                             border-radius: 6px; }
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("视频管理器")
        self.resize(1280, 820)
        self.setStyleSheet(GLOBAL_STYLE)

        self.db = Database(DB_PATH)
        self.current_videos = []
        self.current_filter = {
            "search": "", "favorite_only": False,
            "tag_id": None, "collection_id": None,
            "sort": "name", "order": "asc",
        }
        self.icon_size = QSize(220, 140)
        self.item_by_id = {}
        self.scanner = None
        self.thumb_thread = None
        self._thumb_queue = []
        self._thumb_running = False
        self.player = None
        self.sidebar_selection = ("all", None)

        self._build_ui()
        self.refresh_grid()
        self._load_sidebar()

    # ---------------- UI 构建 ----------------
    def _build_ui(self):
        # 工具栏
        tb = self.addToolBar("main")
        tb.setMovable(False)
        tb.setIconSize(QSize(16, 16))
        self.act_scan = QAction("🔄 扫描视频", self)
        self.act_scan.triggered.connect(self.open_scan_dialog)
        tb.addAction(self.act_scan)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("搜索视频名 / 路径…")
        self.search_box.setFixedWidth(260)
        self.search_box.textChanged.connect(self._on_search_changed)
        tb.addWidget(self.search_box)

        tb.addWidget(QLabel("  排序: "))
        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["名称", "大小", "时长", "修改时间", "录入时间"])
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        tb.addWidget(self.sort_combo)

        self.order_combo = QComboBox()
        self.order_combo.addItems(["升序", "降序"])
        self.order_combo.currentIndexChanged.connect(self._on_sort_changed)
        tb.addWidget(self.order_combo)

        self.fav_btn = QPushButton("⭐ 仅看收藏")
        self.fav_btn.setCheckable(True)
        self.fav_btn.toggled.connect(self._on_fav_toggled)
        tb.addWidget(self.fav_btn)

        tb.addSeparator()
        btn_minus = QPushButton("🔍-")
        btn_minus.setFixedWidth(44)
        btn_minus.clicked.connect(lambda: self._zoom(-20))
        tb.addWidget(btn_minus)
        btn_plus = QPushButton("🔍+")
        btn_plus.setFixedWidth(44)
        btn_plus.clicked.connect(lambda: self._zoom(20))
        tb.addWidget(btn_plus)

        # 网格
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(self.icon_size)
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setSpacing(8)
        self.grid.setWordWrap(True)
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._on_grid_context)
        self.grid.itemDoubleClicked.connect(self._on_item_double)
        self.grid.itemSelectionChanged.connect(self._on_select)
        gw = int(self.icon_size.width() + 16)
        gh = int(self.icon_size.height() + 52)
        self.grid.setGridSize(QSize(gw, gh))

        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.grid)
        self.setCentralWidget(central)

        # 侧边栏
        self._build_sidebar()

        # 状态栏
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status_label = QLabel("就绪")
        self.status.addPermanentWidget(self.status_label)

    def _build_sidebar(self):
        dock = QDockWidget("媒体库", self)
        dock.setFeatures(QDockWidget.NoDockWidgetFeatures)
        dock.setFixedWidth(230)
        tree = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setContextMenuPolicy(Qt.CustomContextMenu)
        tree.itemClicked.connect(self._on_sidebar_click)
        tree.customContextMenuRequested.connect(self._on_sidebar_context)
        self.sidebar = tree

        self.item_all = QTreeWidgetItem(tree, ["🎬 全部视频"])
        self.item_all.setData(0, Qt.UserRole, ("all", None))
        self.item_fav = QTreeWidgetItem(tree, ["⭐ 收藏"])
        self.item_fav.setData(0, Qt.UserRole, ("fav", None))

        self.cat_tags = QTreeWidgetItem(tree, ["🏷 标签"])
        self.cat_tags.setData(0, Qt.UserRole, ("cat", "tags"))
        self.cat_collections = QTreeWidgetItem(tree, ["📁 合集"])
        self.cat_collections.setData(0, Qt.UserRole, ("cat", "collections"))
        tree.expandAll()

        dock.setWidget(tree)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)

    # ---------------- 网格刷新 ----------------
    def refresh_grid(self):
        self.grid.clear()
        self.item_by_id = {}
        f = self.current_filter
        sort_key = ["name", "size", "duration", "modified", "scanned"][self.sort_combo.currentIndex()]
        order = "asc" if self.order_combo.currentIndex() == 0 else "desc"
        f["sort"] = sort_key
        f["order"] = order
        self.current_videos = self.db.query_videos(
            search=f["search"], favorite_only=f["favorite_only"],
            tag_id=f["tag_id"], collection_id=f["collection_id"],
            sort=f["sort"], order=f["order"])
        need_thumbs = []
        for v in self.current_videos:
            self._add_grid_item(v)
            if not v.get("thumbnail_path") or not os.path.exists(v["thumbnail_path"]):
                need_thumbs.append(v)
        self.status_label.setText(f"共 {len(self.current_videos)} 个视频")
        if need_thumbs:
            self._request_thumbnails(need_thumbs)

    def _add_grid_item(self, v):
        item = QListWidgetItem()
        item.setData(Qt.UserRole, v["id"])
        dur = v.get("duration", 0)
        res = ""
        if v.get("width") and v.get("height"):
            res = f"{v['width']}x{v['height']}"
        meta = f"{fmt_duration(dur)}"
        if res:
            meta += f"  ·  {res}"
        meta += f"\n{fmt_size(v.get('size', 0))}"
        item.setText(f"{v['filename']}\n{meta}")
        item.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
        thumb = v.get("thumbnail_path")
        if thumb and os.path.exists(thumb):
            pm = decorate_thumbnail(thumb, dur, v.get("is_favorite"), self.icon_size)
            if pm:
                item.setIcon(QIcon(pm))
        else:
            item.setIcon(QIcon(self._placeholder(dur, v.get("is_favorite"))))
        self.grid.addItem(item)
        self.item_by_id[v["id"]] = item

    def _placeholder(self, duration, is_favorite):
        pm = QPixmap(self.icon_size)
        pm.fill(QColor("#2a2a2a"))
        painter = QPainter(pm)
        painter.setPen(QColor("#666666"))
        painter.drawText(pm.rect(), Qt.AlignCenter, "无缩略图")
        painter.end()
        return pm

    def _zoom(self, delta):
        w = self.icon_size.width() + delta
        w = max(120, min(360, w))
        h = int(w * 140 / 220)
        self.icon_size = QSize(w, h)
        self.grid.setIconSize(self.icon_size)
        self.grid.setGridSize(QSize(w + 16, h + 52))
        # 重新生成图标
        for v in self.current_videos:
            item = self.item_by_id.get(v["id"])
            if item:
                thumb = v.get("thumbnail_path")
                if thumb and os.path.exists(thumb):
                    pm = decorate_thumbnail(thumb, v.get("duration", 0),
                                            v.get("is_favorite"), self.icon_size)
                    if pm:
                        item.setIcon(QIcon(pm))

    # ---------------- 缩略图队列 ----------------
    def _request_thumbnails(self, videos):
        self._thumb_queue.extend(videos)
        if not self._thumb_running:
            self._run_thumbnailer()

    def _run_thumbnailer(self):
        if not self._thumb_queue:
            self._thumb_running = False
            return
        batch = self._thumb_queue[:]
        self._thumb_queue.clear()
        self._thumb_running = True
        self.thumb_thread = Thumbnailer(batch, self.db)
        self.thumb_thread.thumbnail_ready.connect(self._on_thumb_ready)
        self.thumb_thread.finished_thumbs.connect(self._on_thumb_finished)
        self.thumb_thread.start()

    def _on_thumb_ready(self, vid, thumb_path):
        item = self.item_by_id.get(vid)
        if item and thumb_path:
            v = self.db.get_video(vid)
            if v:
                pm = decorate_thumbnail(thumb_path, v.get("duration", 0),
                                        v.get("is_favorite"), self.icon_size)
                if pm:
                    item.setIcon(QIcon(pm))

    def _on_thumb_finished(self, count):
        self._thumb_running = False
        if self._thumb_queue:
            self._run_thumbnailer()

    # ---------------- 侧边栏 ----------------
    def _load_sidebar(self):
        # 标签
        self.cat_tags.takeChildren()
        for t in self.db.get_tags():
            it = QTreeWidgetItem(self.cat_tags,
                                 [f"{t['name']}  ({t['count']})"])
            it.setData(0, Qt.UserRole, ("tag", t["id"]))
            it.setIcon(0, self._color_dot(t.get("color", "#6ea8fe")))
        # 合集
        self.cat_collections.takeChildren()
        for c in self.db.get_collections():
            it = QTreeWidgetItem(self.cat_collections,
                                 [f"{c['name']}  ({c['count']})"])
            it.setData(0, Qt.UserRole, ("collection", c["id"]))
        self.sidebar.expandAll()

    def _color_dot(self, hexcolor):
        pm = QPixmap(14, 14)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(hexcolor))
        p.setPen(Qt.NoPen)
        p.drawEllipse(1, 1, 12, 12)
        p.end()
        return QIcon(pm)

    def _on_sidebar_click(self, item, column):
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        kind, value = data
        self.sidebar_selection = (kind, value)
        self.current_filter["tag_id"] = None
        self.current_filter["collection_id"] = None
        self.current_filter["favorite_only"] = False
        if kind == "all":
            pass
        elif kind == "fav":
            self.current_filter["favorite_only"] = True
        elif kind == "tag":
            self.current_filter["tag_id"] = value
        elif kind == "collection":
            self.current_filter["collection_id"] = value
        else:
            return
        self.refresh_grid()

    def _on_sidebar_context(self, pos):
        item = self.sidebar.itemAt(pos)
        if not item:
            # 空白处：添加标签/合集
            menu = QMenu(self)
            a1 = QAction("新建标签", self)
            a1.triggered.connect(self._new_tag)
            a2 = QAction("新建合集", self)
            a2.triggered.connect(self._new_collection)
            menu.addAction(a1)
            menu.addAction(a2)
            menu.exec_(self.sidebar.viewport().mapToGlobal(pos))
            return
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        kind, value = data
        menu = QMenu(self)
        if kind == "tag":
            a_rename = QAction("重命名", self)
            a_rename.triggered.connect(lambda: self._rename_tag(value))
            a_color = QAction("更改颜色", self)
            a_color.triggered.connect(lambda: self._color_tag(value))
            a_del = QAction("删除标签", self)
            a_del.triggered.connect(lambda: self._delete_tag(value))
            menu.addAction(a_rename)
            menu.addAction(a_color)
            menu.addSeparator()
            menu.addAction(a_del)
        elif kind == "collection":
            a_rename = QAction("重命名", self)
            a_rename.triggered.connect(lambda: self._rename_collection(value))
            a_del = QAction("删除合集", self)
            a_del.triggered.connect(lambda: self._delete_collection(value))
            menu.addAction(a_rename)
            menu.addSeparator()
            menu.addAction(a_del)
        elif data == ("cat", "tags"):
            a = QAction("新建标签", self)
            a.triggered.connect(self._new_tag)
            menu.addAction(a)
        elif data == ("cat", "collections"):
            a = QAction("新建合集", self)
            a.triggered.connect(self._new_collection)
            menu.addAction(a)
        menu.exec_(self.sidebar.viewport().mapToGlobal(pos))

    def _new_tag(self):
        name, ok = QInputDialog.getText(self, "新建标签", "标签名称：")
        if ok and name.strip():
            self.db.add_tag(name.strip())
            self._load_sidebar()

    def _rename_tag(self, tag_id):
        name, ok = QInputDialog.getText(self, "重命名标签", "新名称：")
        if ok and name.strip():
            self.db.rename_tag(tag_id, name.strip())
            self._load_sidebar()

    def _color_tag(self, tag_id):
        from PyQt5.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor("#6ea8fe"), self, "选择颜色")
        if c.isValid():
            self.db.set_tag_color(tag_id, c.name())
            self._load_sidebar()

    def _delete_tag(self, tag_id):
        r = QMessageBox.question(self, "删除标签", "确定删除该标签？")
        if r == QMessageBox.Yes:
            self.db.delete_tag(tag_id)
            self._load_sidebar()

    def _new_collection(self):
        name, ok = QInputDialog.getText(self, "新建合集", "合集名称：")
        if ok and name.strip():
            self.db.add_collection(name.strip())
            self._load_sidebar()

    def _rename_collection(self, cid):
        name, ok = QInputDialog.getText(self, "重命名合集", "新名称：")
        if ok and name.strip():
            self.db.rename_collection(cid, name.strip())
            self._load_sidebar()

    def _delete_collection(self, cid):
        r = QMessageBox.question(self, "删除合集", "确定删除该合集？（不会删除视频文件）")
        if r == QMessageBox.Yes:
            self.db.delete_collection(cid)
            self._load_sidebar()

    # ---------------- 工具栏事件 ----------------
    def _on_search_changed(self, text):
        self.current_filter["search"] = text.strip()
        self.refresh_grid()

    def _on_sort_changed(self):
        self.refresh_grid()

    def _on_fav_toggled(self, checked):
        # 与侧边栏收藏互斥处理
        if checked:
            self.sidebar_selection = ("fav", None)
            self.current_filter["favorite_only"] = True
            self.current_filter["tag_id"] = None
            self.current_filter["collection_id"] = None
            self.sidebar.setCurrentItem(self.item_fav)
        else:
            self.current_filter["favorite_only"] = False
        self.refresh_grid()

    # ---------------- 扫描 ----------------
    def open_scan_dialog(self):
        dlg = ScanDialog(self.db, self)
        if dlg.exec_() == QDialog.Accepted:
            roots = dlg.selected_roots()
            if not roots:
                QMessageBox.information(self, "扫描", "未选择任何目录。")
                return
            self._start_scan(roots)

    def _start_scan(self, roots):
        if self.scanner and self.scanner.isRunning():
            QMessageBox.information(self, "扫描", "已有扫描任务正在运行。")
            return
        self.act_scan.setText("⏹ 停止扫描")
        self.act_scan.triggered.disconnect()
        self.act_scan.triggered.connect(self._stop_scan)
        self.scanner = Scanner(roots, self.db)
        self.scanner.video_found.connect(self._on_video_found)
        self.scanner.progress.connect(self._on_scan_progress)
        self.scanner.finished_scan.connect(self._on_scan_finished)
        self.scanner.log.connect(self._on_scan_log)
        self.status_label.setText("扫描中…")
        self.scanner.start()

    def _stop_scan(self):
        if self.scanner:
            self.scanner.stop()

    def _on_video_found(self, info):
        # 增量加入当前视图（若符合筛选条件则简单追加）
        if self._matches_current_filter(info):
            self.current_videos.append(info)
            self._add_grid_item(info)
            self.status_label.setText(f"共 {len(self.current_videos)} 个视频")
            if not info.get("thumbnail_path"):
                self._request_thumbnails([info])

    def _matches_current_filter(self, info):
        f = self.current_filter
        if f["search"]:
            if f["search"].lower() not in info["filename"].lower() \
                    and f["search"].lower() not in info["path"].lower():
                return False
        if f["favorite_only"] and not info.get("is_favorite"):
            return False
        # 标签/合集筛选下增量判断较复杂，这里保守地不增量加入，扫描结束后刷新
        if f["tag_id"] is not None or f["collection_id"] is not None:
            return False
        return True

    def _on_scan_progress(self, count, path):
        self.status_label.setText(f"扫描中… 已发现 {count} 个  {path}")

    def _on_scan_log(self, msg):
        self.status_label.setText(msg)

    def _on_scan_finished(self, total, new_count):
        self.act_scan.setText("🔄 扫描视频")
        try:
            self.act_scan.triggered.disconnect()
        except TypeError:
            pass
        self.act_scan.triggered.connect(self.open_scan_dialog)
        self.status_label.setText(f"扫描完成：共 {total} 个，新增 {new_count} 个")
        self.refresh_grid()
        self._load_sidebar()

    # ---------------- 网格交互 ----------------
    def _on_item_double(self, item):
        vid = item.data(Qt.UserRole)
        videos = self.current_videos
        idx = next((i for i, v in enumerate(videos) if v["id"] == vid), -1)
        if idx >= 0:
            self.player = VideoPlayerWindow(videos, idx, self)
            self.player.show()

    def _on_select(self):
        pass

    def _on_grid_context(self, pos):
        item = self.grid.itemAt(pos)
        if not item:
            return
        vid = item.data(Qt.UserRole)
        v = self.db.get_video(vid)
        if not v:
            return
        menu = QMenu(self)
        a_play = QAction("▶ 播放", self)
        a_play.triggered.connect(lambda: self._on_item_double(item))
        menu.addAction(a_play)
        a_folder = QAction("📂 打开所在目录", self)
        a_folder.triggered.connect(lambda: os.system(f'explorer /select,"{v["path"]}"'))
        menu.addAction(a_folder)

        a_fav = QAction("★ 取消收藏" if v.get("is_favorite") else "☆ 收藏", self)
        a_fav.triggered.connect(lambda: self._toggle_fav(vid))
        menu.addAction(a_fav)
        menu.addSeparator()

        # 标签子菜单
        tag_menu = menu.addMenu("🏷 标签")
        tags = self.db.get_tags()
        video_tags = {t["id"] for t in self.db.get_video_tags(vid)}
        for t in tags:
            a = QAction(("✓ " if t["id"] in video_tags else "   ") + t["name"], self)
            a.triggered.connect(lambda checked, tid=t["id"]: self._toggle_tag(vid, tid))
            tag_menu.addAction(a)
        tag_menu.addSeparator()
        a_newtag = QAction("+ 新建标签…", self)
        a_newtag.triggered.connect(lambda: self._new_tag_for(vid))
        tag_menu.addAction(a_newtag)

        # 合集子菜单
        col_menu = menu.addMenu("📁 添加到合集")
        for c in self.db.get_collections():
            a = QAction(c["name"], self)
            a.triggered.connect(lambda checked, cid=c["id"]: self._add_to_collection(vid, cid))
            col_menu.addAction(a)
        col_menu.addSeparator()
        a_newcol = QAction("+ 新建合集…", self)
        a_newcol.triggered.connect(lambda: self._new_collection_for(vid))
        col_menu.addAction(a_newcol)

        menu.addSeparator()
        a_refresh = QAction("🔄 重新生成缩略图", self)
        a_refresh.triggered.connect(lambda: self._regen_thumb(v))
        menu.addAction(a_refresh)
        a_remove = QAction("🗑 从库中移除", self)
        a_remove.triggered.connect(lambda: self._remove_from_db(vid))
        menu.addAction(a_remove)
        a_delete = QAction("⚠ 删除文件", self)
        a_delete.triggered.connect(lambda: self._delete_file(vid))
        menu.addAction(a_delete)

        menu.exec_(self.grid.viewport().mapToGlobal(pos))

    def _toggle_fav(self, vid):
        self.db.toggle_favorite(vid)
        self.refresh_grid()

    def _toggle_tag(self, vid, tag_id):
        video_tags = {t["id"] for t in self.db.get_video_tags(vid)}
        if tag_id in video_tags:
            self.db.remove_tag_from_video(vid, tag_id)
        else:
            self.db.add_tag_to_video(vid, tag_id)
        self._load_sidebar()

    def _new_tag_for(self, vid):
        name, ok = QInputDialog.getText(self, "新建标签", "标签名称：")
        if ok and name.strip():
            tid = self.db.add_tag(name.strip())
            if tid:
                self.db.add_tag_to_video(vid, tid)
            self._load_sidebar()

    def _add_to_collection(self, vid, cid):
        self.db.add_to_collection(cid, vid)
        self._load_sidebar()

    def _new_collection_for(self, vid):
        name, ok = QInputDialog.getText(self, "新建合集", "合集名称：")
        if ok and name.strip():
            cid = self.db.add_collection(name.strip())
            if cid:
                self.db.add_to_collection(cid, vid)
            self._load_sidebar()

    def _regen_thumb(self, v):
        out = thumb_path_for(v["id"], v["path"])
        if os.path.exists(out):
            try:
                os.remove(out)
            except OSError:
                pass
        self._request_thumbnails([v])

    def _remove_from_db(self, vid):
        r = QMessageBox.question(self, "移除", "从媒体库移除该视频？（文件保留）")
        if r == QMessageBox.Yes:
            self.db.delete_video(vid)
            self.refresh_grid()
            self._load_sidebar()

    def _delete_file(self, vid):
        v = self.db.get_video(vid)
        if not v:
            return
        r = QMessageBox.warning(
            self, "删除文件",
            f"确定永久删除文件？\n{v['path']}\n此操作不可恢复！",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r == QMessageBox.Yes:
            try:
                os.remove(v["path"])
            except OSError as e:
                QMessageBox.warning(self, "删除失败", str(e))
                return
            self.db.delete_video(vid)
            self.refresh_grid()
            self._load_sidebar()

    # ---------------- 关闭 ----------------
    def closeEvent(self, e):
        if self.scanner and self.scanner.isRunning():
            self.scanner.stop()
            self.scanner.wait(3000)
        if self.thumb_thread and self.thumb_thread.isRunning():
            self.thumb_thread.stop()
            self.thumb_thread.wait(3000)
        self.db.close()
        super().closeEvent(e)
