"""
ui_widget.py
Modern, frameless, Always-on-Top music widget for Windows.
Features:
- Mini-Pill mode (~46px tall) for floating above the taskbar while coding.
- Expanded card mode with Search bar, Seek scrubber, Volume, and Up Next Radio Queue.
- Smooth drag-and-drop repositioning.
- Modern dark-mode styling with glowing violet/indigo accents.
"""

import os
import requests
from PyQt6.QtCore import Qt, QPoint, pyqtSignal, QSize, QUrl
from PyQt6.QtGui import QIcon, QPixmap, QImage, QPainter, QPainterPath, QColor, QFont, QCursor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QSlider, QScrollArea, QFrame, QStackedWidget,
    QGraphicsDropShadowEffect, QSizePolicy
)
from audio_engine import AudioEngine, TrackInfo


def format_ms(ms: int) -> str:
    """Converts milliseconds to MM:SS string."""
    seconds = max(0, ms // 1000)
    minutes = seconds // 60
    secs = seconds % 60
    return f"{minutes:02d}:{secs:02d}"


def get_rounded_pixmap(pixmap: QPixmap, radius: int = 8) -> QPixmap:
    """Rounds the corners of a QPixmap."""
    if pixmap.isNull():
        return pixmap
    rounded = QPixmap(pixmap.size())
    rounded.fill(Qt.GlobalColor.transparent)
    painter = QPainter(rounded)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    path = QPainterPath()
    path.addRoundedRect(0, 0, pixmap.width(), pixmap.height(), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    return rounded


class ClickableSlider(QSlider):
    """QSlider that jumps directly to clicked position."""
    clicked = pyqtSignal(int)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            val = self.minimum() + ((self.maximum() - self.minimum()) * event.pos().x()) // max(1, self.width())
            self.setValue(val)
            self.clicked.emit(val)
        super().mousePressEvent(event)


class QueueItemWidget(QFrame):
    """Single item row in the 'Up Next' queue."""
    def __init__(self, index: int, track: TrackInfo, is_current: bool, on_click_callback):
        super().__init__()
        self.track = track
        self.on_click_callback = on_click_callback
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)

        # Track number or playing indicator
        self.lbl_num = QLabel(f"{index + 1}" if not is_current else "▶")
        self.lbl_num.setFixedWidth(20)
        self.lbl_num.setStyleSheet(
            "color: #a78bfa; font-weight: bold;" if is_current else "color: #64748b; font-size: 11px;"
        )
        layout.addWidget(self.lbl_num)

        # Track Title & Artist
        info_layout = QVBoxLayout()
        info_layout.setSpacing(2)
        
        self.lbl_title = QLabel(track.title)
        self.lbl_title.setStyleSheet(
            "color: #f8fafc; font-weight: 600; font-size: 12px;" if is_current else "color: #e2e8f0; font-size: 12px;"
        )
        self.lbl_title.setWordWrap(False)

        self.lbl_artist = QLabel(track.artist)
        self.lbl_artist.setStyleSheet("color: #94a3b8; font-size: 11px;")
        self.lbl_artist.setWordWrap(False)

        info_layout.addWidget(self.lbl_title)
        info_layout.addWidget(self.lbl_artist)
        layout.addLayout(info_layout, 1)

        # Duration
        if track.duration:
            self.lbl_dur = QLabel(track.duration)
            self.lbl_dur.setStyleSheet("color: #64748b; font-size: 11px;")
            layout.addWidget(self.lbl_dur)

        # Styling
        if is_current:
            self.setStyleSheet("""
                QFrame {
                    background: rgba(139, 92, 246, 0.15);
                    border: 1px solid rgba(139, 92, 246, 0.35);
                    border-radius: 8px;
                }
            """)
        else:
            self.setStyleSheet("""
                QFrame {
                    background: transparent;
                    border-radius: 8px;
                }
                QFrame:hover {
                    background: rgba(255, 255, 255, 0.06);
                }
            """)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.on_click_callback(self.track)
        super().mousePressEvent(event)


class MusicPlayerWidget(QWidget):
    """
    Main Floating Desktop Player Widget.
    Toggles between a docked Mini-Pill and an Expanded Card.
    """
    # Signals for thread-safe UI updates from background workers
    _search_done = pyqtSignal(list)
    _thumb_loaded = pyqtSignal(bytes)

    def __init__(self, engine: AudioEngine):
        super().__init__()
        self.engine = engine
        self.is_expanded = False
        self.drag_position = QPoint()
        self.is_user_scrubbing = False

        # Connect internal worker signals
        self._search_done.connect(self._apply_search_results)
        self._thumb_loaded.connect(self._apply_thumbnail_bytes)

        # Configure Frameless, Always-On-Top Window
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        # Root Layout & Container Frame
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(10, 10, 10, 10)

        self.container = QFrame()
        self.container.setObjectName("MainContainer")
        root_layout.addWidget(self.container)

        # Drop shadow for clean separation over any background/code editor
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setColor(QColor(0, 0, 0, 160))
        shadow.setOffset(0, 6)
        self.container.setGraphicsEffect(shadow)

        # Setup Views inside stacked layout
        self.container_layout = QVBoxLayout(self.container)
        self.container_layout.setContentsMargins(0, 0, 0, 0)
        self.container_layout.setSpacing(0)

        self._build_mini_pill()
        self._build_expanded_card()

        # Start in Mini-Pill mode
        self.expanded_frame.hide()
        self.mini_frame.show()
        self.resize(360, 64)

        # Connect Engine Signals
        self.engine.track_loaded.connect(self._on_track_loaded)
        self.engine.playback_state_changed.connect(self._on_playback_state_changed)
        self.engine.position_changed.connect(self._on_position_changed)
        self.engine.duration_changed.connect(self._on_duration_changed)
        self.engine.queue_updated.connect(self._on_queue_updated)
        self.engine.buffering_status.connect(self._on_buffering_status)

        self._apply_global_styles()

    # -------------------------------------------------------------
    # UI Building: Mini Pill View
    # -------------------------------------------------------------
    def _build_mini_pill(self):
        self.mini_frame = QFrame()
        self.mini_frame.setObjectName("MiniPillFrame")
        mini_layout = QHBoxLayout(self.mini_frame)
        mini_layout.setContentsMargins(10, 6, 12, 6)
        mini_layout.setSpacing(10)

        # Thumbnail
        self.mini_thumb = QLabel()
        self.mini_thumb.setFixedSize(36, 36)
        self.mini_thumb.setStyleSheet("background: #232734; border-radius: 6px;")
        self.mini_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mini_thumb.setText("🎵")
        mini_layout.addWidget(self.mini_thumb)

        # Title & Artist
        info_box = QVBoxLayout()
        info_box.setSpacing(1)
        info_box.setContentsMargins(0, 2, 0, 2)

        self.mini_title = QLabel("Ready to Play")
        self.mini_title.setObjectName("MiniTitle")
        self.mini_title.setFixedWidth(130)

        self.mini_artist = QLabel("Search or choose song")
        self.mini_artist.setObjectName("MiniArtist")
        self.mini_artist.setFixedWidth(130)

        info_box.addWidget(self.mini_title)
        info_box.addWidget(self.mini_artist)
        mini_layout.addLayout(info_box, 1)

        # Playback Controls
        self.btn_mini_prev = QPushButton("⏮")
        self.btn_mini_prev.setObjectName("IconButton")
        self.btn_mini_prev.setFixedSize(28, 28)
        self.btn_mini_prev.clicked.connect(self.engine.play_previous)
        mini_layout.addWidget(self.btn_mini_prev)

        self.btn_mini_play = QPushButton("▶")
        self.btn_mini_play.setObjectName("PlayButton")
        self.btn_mini_play.setFixedSize(34, 34)
        self.btn_mini_play.clicked.connect(self.engine.toggle_play_pause)
        mini_layout.addWidget(self.btn_mini_play)

        self.btn_mini_next = QPushButton("⏭")
        self.btn_mini_next.setObjectName("IconButton")
        self.btn_mini_next.setFixedSize(28, 28)
        self.btn_mini_next.clicked.connect(self.engine.play_next)
        mini_layout.addWidget(self.btn_mini_next)

        # Expand Chevron
        self.btn_expand = QPushButton("▲")
        self.btn_expand.setObjectName("ChevronButton")
        self.btn_expand.setFixedSize(26, 26)
        self.btn_expand.setToolTip("Expand music controls & search")
        self.btn_expand.clicked.connect(self.toggle_expand)
        mini_layout.addWidget(self.btn_expand)

        self.container_layout.addWidget(self.mini_frame)

    # -------------------------------------------------------------
    # UI Building: Expanded Card View
    # -------------------------------------------------------------
    def _build_expanded_card(self):
        self.expanded_frame = QFrame()
        self.expanded_frame.setObjectName("ExpandedFrame")
        expanded_layout = QVBoxLayout(self.expanded_frame)
        expanded_layout.setContentsMargins(14, 12, 14, 14)
        expanded_layout.setSpacing(12)

        # Top Bar: Title & Window Controls
        top_bar = QHBoxLayout()
        lbl_brand = QLabel("FlowTune")
        lbl_brand.setStyleSheet("font-weight: 700; color: #a78bfa; font-size: 13px;")
        top_bar.addWidget(lbl_brand)

        top_bar.addStretch()

        self.btn_collapse = QPushButton("▼")
        self.btn_collapse.setObjectName("ChevronButton")
        self.btn_collapse.setFixedSize(26, 26)
        self.btn_collapse.setToolTip("Collapse to Mini Pill")
        self.btn_collapse.clicked.connect(self.toggle_expand)
        top_bar.addWidget(self.btn_collapse)

        self.btn_close = QPushButton("✕")
        self.btn_close.setObjectName("ChevronButton")
        self.btn_close.setFixedSize(26, 26)
        self.btn_close.setToolTip("Close")
        self.btn_close.clicked.connect(self.close)
        top_bar.addWidget(self.btn_close)

        expanded_layout.addLayout(top_bar)

        # Search Row
        search_box = QHBoxLayout()
        search_box.setSpacing(6)
        self.search_input = QLineEdit()
        self.search_input.setObjectName("SearchInput")
        self.search_input.setPlaceholderText("🔍 Search song or artist...")
        self.search_input.returnPressed.connect(self._on_search)
        search_box.addWidget(self.search_input, 1)

        self.btn_search = QPushButton("Go")
        self.btn_search.setObjectName("PrimaryButton")
        self.btn_search.setFixedSize(42, 34)
        self.btn_search.clicked.connect(self._on_search)
        search_box.addWidget(self.btn_search)

        expanded_layout.addLayout(search_box)

        # Now Playing Hero Section
        hero_box = QHBoxLayout()
        hero_box.setSpacing(12)

        self.hero_thumb = QLabel()
        self.hero_thumb.setFixedSize(68, 68)
        self.hero_thumb.setStyleSheet("background: #232734; border-radius: 10px;")
        self.hero_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hero_thumb.setText("🎵")
        hero_box.addWidget(self.hero_thumb)

        hero_text_box = QVBoxLayout()
        hero_text_box.setSpacing(2)

        self.hero_title = QLabel("No track selected")
        self.hero_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #f8fafc;")
        self.hero_title.setWordWrap(False)

        self.hero_artist = QLabel("Search songs to begin")
        self.hero_artist.setStyleSheet("font-size: 12px; color: #94a3b8;")
        self.hero_artist.setWordWrap(False)

        self.lbl_status = QLabel("Idle")
        self.lbl_status.setStyleSheet("font-size: 11px; color: #8b5cf6;")

        hero_text_box.addWidget(self.hero_title)
        hero_text_box.addWidget(self.hero_artist)
        hero_text_box.addWidget(self.lbl_status)
        hero_box.addLayout(hero_text_box, 1)

        expanded_layout.addLayout(hero_box)

        # Progress / Seek Bar
        seek_box = QVBoxLayout()
        seek_box.setSpacing(2)

        self.progress_slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setObjectName("ProgressSlider")
        self.progress_slider.setRange(0, 1000)
        self.progress_slider.sliderMoved.connect(self._on_slider_moved)
        self.progress_slider.sliderReleased.connect(self._on_slider_released)
        self.progress_slider.clicked.connect(self._on_slider_clicked)
        seek_box.addWidget(self.progress_slider)

        time_box = QHBoxLayout()
        self.lbl_time_current = QLabel("00:00")
        self.lbl_time_current.setStyleSheet("color: #64748b; font-size: 11px;")
        self.lbl_time_total = QLabel("00:00")
        self.lbl_time_total.setStyleSheet("color: #64748b; font-size: 11px;")
        time_box.addWidget(self.lbl_time_current)
        time_box.addStretch()
        time_box.addWidget(self.lbl_time_total)
        seek_box.addLayout(time_box)

        expanded_layout.addLayout(seek_box)

        # Main Playback Controls
        ctrl_box = QHBoxLayout()
        ctrl_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ctrl_box.setSpacing(16)

        self.btn_hero_prev = QPushButton("⏮")
        self.btn_hero_prev.setObjectName("IconButton")
        self.btn_hero_prev.setFixedSize(36, 36)
        self.btn_hero_prev.clicked.connect(self.engine.play_previous)
        ctrl_box.addWidget(self.btn_hero_prev)

        self.btn_hero_play = QPushButton("▶")
        self.btn_hero_play.setObjectName("PlayButtonLarge")
        self.btn_hero_play.setFixedSize(48, 48)
        self.btn_hero_play.clicked.connect(self.engine.toggle_play_pause)
        ctrl_box.addWidget(self.btn_hero_play)

        self.btn_hero_next = QPushButton("⏭")
        self.btn_hero_next.setObjectName("IconButton")
        self.btn_hero_next.setFixedSize(36, 36)
        self.btn_hero_next.clicked.connect(self.engine.play_next)
        ctrl_box.addWidget(self.btn_hero_next)

        expanded_layout.addLayout(ctrl_box)

        # Volume Slider
        vol_box = QHBoxLayout()
        vol_box.setSpacing(8)
        lbl_vol_icon = QLabel("🔊")
        lbl_vol_icon.setStyleSheet("color: #94a3b8; font-size: 12px;")
        vol_box.addWidget(lbl_vol_icon)

        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setObjectName("VolumeSlider")
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(85)
        self.vol_slider.valueChanged.connect(self.engine.set_volume)
        vol_box.addWidget(self.vol_slider, 1)

        self.lbl_vol_pct = QLabel("85%")
        self.lbl_vol_pct.setStyleSheet("color: #64748b; font-size: 11px; min-width: 28px;")
        self.vol_slider.valueChanged.connect(lambda v: self.lbl_vol_pct.setText(f"{v}%"))
        vol_box.addWidget(self.lbl_vol_pct)

        expanded_layout.addLayout(vol_box)

        # Up Next / Queue Header
        self.lbl_queue_header = QLabel("Up Next (Auto Radio Queue)")
        self.lbl_queue_header.setStyleSheet("font-weight: 700; color: #94a3b8; font-size: 12px; margin-top: 4px;")
        expanded_layout.addWidget(self.lbl_queue_header)

        # Scrollable Queue List
        self.queue_scroll = QScrollArea()
        self.queue_scroll.setObjectName("QueueScroll")
        self.queue_scroll.setWidgetResizable(True)
        self.queue_scroll.setFixedHeight(130)

        self.queue_container = QWidget()
        self.queue_layout = QVBoxLayout(self.queue_container)
        self.queue_layout.setContentsMargins(0, 0, 4, 0)
        self.queue_layout.setSpacing(4)
        self.queue_layout.addStretch()

        self.queue_scroll.setWidget(self.queue_container)
        expanded_layout.addWidget(self.queue_scroll)

        self.container_layout.addWidget(self.expanded_frame)

    # -------------------------------------------------------------
    # Screen Boundary Clamping & Z-Order Management
    # -------------------------------------------------------------
    def ensure_topmost(self):
        """Forces the window to stay visually on top of the taskbar and all other windows."""
        try:
            import ctypes
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            user32.SetWindowPos.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                ctypes.c_uint
            ]
            # HWND_TOPMOST = -1, SWP_NOSIZE = 1, SWP_NOMOVE = 2, SWP_NOACTIVATE = 0x0010
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        except Exception:
            pass
        self.raise_()

    def clamp_to_screen(self, target_x: int = None, target_y: int = None):
        """
        Keeps the widget strictly on the visible monitor screen:
        Allows moving freely anywhere on screen (including directly over the taskbar,
        bottom-right, and bottom-left corners in full screen), but prevents it from
        sliding below the bottom edge of the display monitor or off-screen.
        """
        screen = self.screen().geometry()
        curr_x = self.x() if target_x is None else target_x
        curr_y = self.y() if target_y is None else target_y
        curr_w = self.width()
        curr_h = self.height()

        # Transparent margins offset (10px padding for drop shadow)
        margin = 10

        # Vertical bounds: never slip below the bottom of the screen
        max_y = screen.bottom() - curr_h + margin
        min_y = screen.top() - margin
        clamped_y = max(min_y, min(curr_y, max_y))

        # Horizontal bounds: all the way to bottom-right and bottom-left corners
        max_x = screen.right() - curr_w + margin
        min_x = screen.left() - margin
        clamped_x = max(min_x, min(curr_x, max_x))

        self.move(clamped_x, clamped_y)
        self.ensure_topmost()

    # -------------------------------------------------------------
    # Expand / Collapse Toggle & Geometry Animation
    # -------------------------------------------------------------
    def toggle_expand(self):
        """Toggles between compact pill and expanded view while keeping the widget anchored on screen."""
        current_bottom = self.y() + self.height()

        if self.is_expanded:
            # Collapse to Mini Pill
            self.expanded_frame.hide()
            self.mini_frame.show()
            self.adjustSize()
            new_y = current_bottom - self.height()
            self.is_expanded = False
        else:
            # Expand to Card
            self.mini_frame.hide()
            self.expanded_frame.show()
            self.resize(360, 480)
            new_y = current_bottom - 480
            self.is_expanded = True

        self.clamp_to_screen(self.x(), new_y)
        self.ensure_topmost()

    # -------------------------------------------------------------
    # Drag & Window Movement
    # -------------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.ensure_topmost()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            raw_target = event.globalPosition().toPoint() - self.drag_position
            self.clamp_to_screen(raw_target.x(), raw_target.y())
            event.accept()

    def mouseReleaseEvent(self, event):
        self.ensure_topmost()
        super().mouseReleaseEvent(event)

    def enterEvent(self, event):
        self.ensure_topmost()
        super().enterEvent(event)

    # -------------------------------------------------------------
    # Search Handler
    # -------------------------------------------------------------
    def _on_search(self):
        query = self.search_input.text().strip()
        if not query:
            return

        self.lbl_status.setText("Searching...")
        self.btn_search.setEnabled(False)

        import threading
        def _search_worker():
            results = self.engine.search_tracks(query, limit=10)
            self._search_done.emit(results)

        t = threading.Thread(target=_search_worker, daemon=True)
        t.start()

    def _apply_search_results(self, results: list):
        self.btn_search.setEnabled(True)
        if results:
            self.lbl_status.setText(f"Playing top match ({len(results)} found)")
            first = results[0]
            self.engine.play_track(first, populate_radio=True)
        else:
            self.lbl_status.setText("No tracks found.")

    # -------------------------------------------------------------
    # Engine Event Handlers
    # -------------------------------------------------------------
    def _on_track_loaded(self, track: TrackInfo):
        title = track.title[:30] + "..." if len(track.title) > 30 else track.title
        artist = track.artist[:25] + "..." if len(track.artist) > 25 else track.artist

        self.mini_title.setText(title)
        self.mini_artist.setText(artist)
        self.hero_title.setText(title)
        self.hero_artist.setText(artist)
        self.lbl_status.setText("Playing")

        # Load Thumbnail asynchronously
        if track.thumbnail_url:
            self._load_thumbnail(track.thumbnail_url)
        else:
            self.mini_thumb.setText("🎵")
            self.hero_thumb.setText("🎵")

    def _load_thumbnail(self, url: str):
        import threading
        def _fetch():
            try:
                res = requests.get(url, timeout=4)
                if res.status_code == 200:
                    self._thumb_loaded.emit(res.content)
            except Exception:
                pass
        threading.Thread(target=_fetch, daemon=True).start()

    def _apply_thumbnail_bytes(self, data: bytes):
        image = QImage.fromData(data)
        pixmap = QPixmap.fromImage(image)
        if not pixmap.isNull():
            mini_px = get_rounded_pixmap(
                pixmap.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation), 6
            )
            hero_px = get_rounded_pixmap(
                pixmap.scaled(68, 68, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation), 10
            )
            self.mini_thumb.setPixmap(mini_px)
            self.hero_thumb.setPixmap(hero_px)

    def _on_playback_state_changed(self, is_playing: bool):
        play_icon = "⏸" if is_playing else "▶"
        self.btn_mini_play.setText(play_icon)
        self.btn_hero_play.setText(play_icon)
        if is_playing:
            self.lbl_status.setText("Playing")
        else:
            self.lbl_status.setText("Paused")

    def _on_buffering_status(self, is_buffering: bool):
        if is_buffering:
            self.lbl_status.setText("Buffering...")
            self.btn_mini_play.setText("⏳")
            self.btn_hero_play.setText("⏳")

    def _on_position_changed(self, pos_ms: int):
        if not self.is_user_scrubbing:
            dur = self.progress_slider.maximum()
            if dur > 0:
                self.progress_slider.setValue(pos_ms)
            self.lbl_time_current.setText(format_ms(pos_ms))

    def _on_duration_changed(self, dur_ms: int):
        self.progress_slider.setRange(0, max(1, dur_ms))
        self.lbl_time_total.setText(format_ms(dur_ms))

    def _on_slider_moved(self, value: int):
        self.is_user_scrubbing = True
        self.lbl_time_current.setText(format_ms(value))

    def _on_slider_released(self):
        self.is_user_scrubbing = False
        self.engine.seek(self.progress_slider.value())

    def _on_slider_clicked(self, value: int):
        self.engine.seek(value)

    def _on_queue_updated(self, queue: list):
        # Rebuild Queue List
        while self.queue_layout.count() > 1:
            child = self.queue_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        curr_idx = self.engine.current_index
        for idx, track in enumerate(queue):
            is_cur = (idx == curr_idx)
            item_widget = QueueItemWidget(
                index=idx,
                track=track,
                is_current=is_cur,
                on_click_callback=lambda t, i=idx: self.engine.play_index(i)
            )
            self.queue_layout.insertWidget(idx, item_widget)

    # -------------------------------------------------------------
    # Modern Dark Theme Stylesheet
    # -------------------------------------------------------------
    def _apply_global_styles(self):
        self.setStyleSheet("""
            #MainContainer {
                background: rgba(18, 20, 26, 0.95);
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 14px;
            }
            #MiniPillFrame {
                background: transparent;
            }
            #MiniTitle {
                color: #f8fafc;
                font-weight: 700;
                font-size: 12px;
            }
            #MiniArtist {
                color: #94a3b8;
                font-size: 11px;
            }
            #ExpandedFrame {
                background: transparent;
            }
            #SearchInput {
                background: #1e222d;
                border: 1px solid #333849;
                border-radius: 8px;
                color: #f8fafc;
                padding: 6px 12px;
                font-size: 12px;
            }
            #SearchInput:focus {
                border: 1px solid #8b5cf6;
            }
            #PrimaryButton {
                background: #8b5cf6;
                color: white;
                font-weight: bold;
                border-radius: 8px;
                border: none;
            }
            #PrimaryButton:hover {
                background: #9d74f8;
            }
            #PlayButton {
                background: #8b5cf6;
                color: white;
                font-size: 14px;
                border-radius: 17px;
                border: none;
            }
            #PlayButton:hover {
                background: #a78bfa;
            }
            #PlayButtonLarge {
                background: #8b5cf6;
                color: white;
                font-size: 20px;
                border-radius: 24px;
                border: none;
            }
            #PlayButtonLarge:hover {
                background: #a78bfa;
            }
            #IconButton {
                background: transparent;
                color: #cbd5e1;
                font-size: 14px;
                border-radius: 14px;
                border: none;
            }
            #IconButton:hover {
                background: rgba(255, 255, 255, 0.1);
                color: white;
            }
            #ChevronButton {
                background: rgba(255, 255, 255, 0.05);
                color: #94a3b8;
                font-size: 11px;
                border-radius: 13px;
                border: none;
            }
            #ChevronButton:hover {
                background: rgba(255, 255, 255, 0.12);
                color: white;
            }
            #ProgressSlider::groove:horizontal {
                height: 4px;
                background: #282c3c;
                border-radius: 2px;
            }
            #ProgressSlider::sub-page:horizontal {
                background: #8b5cf6;
                border-radius: 2px;
            }
            #ProgressSlider::handle:horizontal {
                background: #f8fafc;
                width: 10px;
                margin-top: -3px;
                margin-bottom: -3px;
                border-radius: 5px;
            }
            #VolumeSlider::groove:horizontal {
                height: 4px;
                background: #282c3c;
                border-radius: 2px;
            }
            #VolumeSlider::sub-page:horizontal {
                background: #a78bfa;
                border-radius: 2px;
            }
            #VolumeSlider::handle:horizontal {
                background: #e2e8f0;
                width: 8px;
                margin-top: -2px;
                margin-bottom: -2px;
                border-radius: 4px;
            }
            #QueueScroll {
                background: transparent;
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 8px;
            }
            QScrollBar:vertical {
                border: none;
                background: transparent;
                width: 5px;
            }
            QScrollBar::handle:vertical {
                background: #333849;
                border-radius: 2px;
            }
        """)
