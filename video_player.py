# -*- coding: utf-8 -*-
"""视频播放器窗口：基于 QMediaPlayer 的播放/进度/音量/全屏。"""
import os

from PyQt5.QtCore import Qt, QUrl, QTime
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QSlider, QPushButton, QLabel,
    QStyle, QSizePolicy)
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
from PyQt5.QtMultimediaWidgets import QVideoWidget


def fmt_time(ms):
    if ms < 0:
        ms = 0
    s = int(ms) // 1000
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if h:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class VideoPlayerWindow(QDialog):
    """视频播放窗口，支持播放列表内上一个/下一个。"""

    def __init__(self, videos, index, parent=None):
        super().__init__(parent)
        self.videos = videos
        self.index = index
        self._fullscreen = False
        self.setWindowTitle("视频播放器")
        self.resize(960, 600)
        self.setStyleSheet("""
            QDialog { background: #1e1e1e; }
            QLabel { color: #e6e6e6; }
            QPushButton {
                background: #2d2d30; color: #e6e6e6; border: 1px solid #3e3e42;
                border-radius: 4px; padding: 6px 10px;
            }
            QPushButton:hover { background: #3e3e42; }
            QPushButton:pressed { background: #007acc; }
            QSlider::groove:horizontal {
                height: 4px; background: #3e3e42; border-radius: 2px;
            }
            QSlider::handle:horizontal {
                background: #007acc; width: 14px; margin: -6px 0;
                border-radius: 7px;
            }
            QSlider::sub-page:horizontal { background: #007acc; border-radius: 2px; }
        """)

        self.player = QMediaPlayer()
        self.video_widget = QVideoWidget()
        self.video_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.player.setVideoOutput(self.video_widget)

        # 标题
        self.title_label = QLabel()
        self.title_label.setStyleSheet("font-size: 14px; padding: 4px;")

        # 控件
        self.btn_prev = QPushButton("◀ 上一个")
        self.btn_play = QPushButton()
        self.btn_play.setIcon(self.style().standardIcon(QStyle.SP_MediaPlay))
        self.btn_stop = QPushButton()
        self.btn_stop.setIcon(self.style().standardIcon(QStyle.SP_MediaStop))
        self.btn_next = QPushButton("下一个 ▶")
        self.btn_folder = QPushButton("打开所在目录")
        self.btn_full = QPushButton("全屏")

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 0)
        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setMinimumWidth(120)

        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(70)
        self.vol_slider.setFixedWidth(90)
        self.vol_label = QLabel("🔊")

        ctrl = QHBoxLayout()
        ctrl.addWidget(self.btn_prev)
        ctrl.addWidget(self.btn_play)
        ctrl.addWidget(self.btn_stop)
        ctrl.addWidget(self.btn_next)
        ctrl.addWidget(self.slider, 1)
        ctrl.addWidget(self.time_label)
        ctrl.addWidget(self.vol_label)
        ctrl.addWidget(self.vol_slider)
        ctrl.addWidget(self.btn_folder)
        ctrl.addWidget(self.btn_full)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.title_label)
        layout.addWidget(self.video_widget, 1)
        layout.addLayout(ctrl)

        # 信号
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_stop.clicked.connect(self.stop)
        self.btn_prev.clicked.connect(self.prev)
        self.btn_next.clicked.connect(self.next)
        self.btn_folder.clicked.connect(self.open_folder)
        self.btn_full.clicked.connect(self.toggle_fullscreen)
        self.slider.sliderMoved.connect(self.player.setPosition)
        self.vol_slider.valueChanged.connect(self.player.setVolume)
        self.player.positionChanged.connect(self.on_position)
        self.player.durationChanged.connect(self.on_duration)
        self.player.stateChanged.connect(self.on_state)

        self.player.setVolume(70)
        self.load(index)

    def load(self, index):
        if not self.videos:
            return
        self.index = index % len(self.videos)
        v = self.videos[self.index]
        self.title_label.setText(
            f"{v['filename']}   （{self.index + 1}/{len(self.videos)}）")
        url = QUrl.fromLocalFile(v["path"])
        self.player.setMedia(QMediaContent(url))
        self.player.play()

    def toggle_play(self):
        if self.player.state() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def stop(self):
        self.player.stop()

    def prev(self):
        if len(self.videos) > 1:
            self.load(self.index - 1)

    def next(self):
        if len(self.videos) > 1:
            self.load(self.index + 1)

    def open_folder(self):
        v = self.videos[self.index]
        folder = os.path.dirname(v["path"])
        os.system(f'explorer /select,"{v["path"]}"')

    def toggle_fullscreen(self):
        self._fullscreen = not self._fullscreen
        if self._fullscreen:
            self.showFullScreen()
            self.title_label.hide()
        else:
            self.showNormal()
            self.title_label.show()

    def on_position(self, pos):
        self.slider.blockSignals(True)
        self.slider.setValue(pos)
        self.slider.blockSignals(False)
        self.time_label.setText(f"{fmt_time(pos)} / {fmt_time(self.player.duration())}")

    def on_duration(self, dur):
        self.slider.setRange(0, dur)

    def on_state(self, state):
        if state == QMediaPlayer.PlayingState:
            self.btn_play.setIcon(self.style().standardIcon(QStyle.SP_MediaPause))
        else:
            self.btn_play.setIcon(self.style().standardIcon(QStyle.SP_MediaPlay))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space:
            self.toggle_play()
        elif e.key() == Qt.Key_Right:
            self.player.setPosition(self.player.position() + 5000)
        elif e.key() == Qt.Key_Left:
            self.player.setPosition(self.player.position() - 5000)
        elif e.key() == Qt.Key_Escape and self._fullscreen:
            self.toggle_fullscreen()
        elif e.key() == Qt.Key_F:
            self.toggle_fullscreen()
        elif e.key() == Qt.Key_Up:
            self.vol_slider.setValue(self.vol_slider.value() + 5)
        elif e.key() == Qt.Key_Down:
            self.vol_slider.setValue(self.vol_slider.value() - 5)
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.player.stop()
        super().closeEvent(e)
