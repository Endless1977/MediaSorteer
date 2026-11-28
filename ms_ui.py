# -*- coding: utf-8 -*-
"""MediaSorteer — sci-fi interface: iconen (SVG), achtergrond, zijbalk, kaarten, lege-staat, stijl."""
import math
import os
import re
from pathlib import Path

from PySide6.QtCore import Qt, QByteArray, QRectF, QPointF, QSize, QEvent, QObject
from PySide6.QtGui import (QIcon, QPixmap, QPainter, QColor, QLinearGradient, QRadialGradient, QPen, QFont)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QHBoxLayout, QVBoxLayout, QToolButton, QPushButton,
                               QGraphicsDropShadowEffect, QTabWidget, QApplication)

# ── kleuren ──
BG0, BG1 = "#050b17", "#0a1630"
PANEL, BORDER, BORDER_HI = "#0b1830", "#1a3561", "#2f7bff"
ACCENT, ACCENT2 = "#2a95ff", "#0f6be0"
TEXT, MUTED = "#e8eef8", "#8fa3c0"
GREEN, ORANGE, RED = "#3ddc84", "#ff8a1f", "#ff6b6b"


# ═══════════════════════════════════ iconen ═══════════════════════════════════
def _gear():
    teeth = []
    for i in range(8):
        a = i * math.pi / 4
        x1, y1 = 12 + 6.2 * math.cos(a), 12 + 6.2 * math.sin(a)
        x2, y2 = 12 + 9.2 * math.cos(a), 12 + 9.2 * math.sin(a)
        teeth.append(f"M{x1:.2f} {y1:.2f}L{x2:.2f} {y2:.2f}")
    return (f'<path d="{" ".join(teeth)}" stroke-width="3.2"/><circle cx="12" cy="12" r="6.2"/>'
            '<circle cx="12" cy="12" r="2.4"/>')


FOLDER = '<path d="M3 7.5a2 2 0 0 1 2-2h4.2l2 2.2H19a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
ICONS = {
    "search": '<circle cx="10.5" cy="10.5" r="6.2"/><path d="M15.2 15.2l5 5" stroke-width="2.6"/>',
    "folder": FOLDER,
    "folder_search": FOLDER + '<circle cx="14.5" cy="13.2" r="3.2" fill="{bg}"/><path d="M16.9 15.6l2.6 2.6" stroke-width="2.4"/>',
    "folder_plus": FOLDER + '<path d="M12 10.5v6M9 13.5h6"/>',
    "chart": '<path d="M4 20h16"/><path d="M6.5 17v-5M11 17V7M15.5 17v-8M20 17V5" stroke-width="3"/>',
    "gear": _gear(),
    "info": '<circle cx="12" cy="12" r="9.2"/><path d="M12 11v6" stroke-width="2.4"/><circle cx="12" cy="7.4" r="1.1" fill="{c}" stroke="none"/>',
    "play": '<path d="M7.5 4.8l11.5 7.2-11.5 7.2z" fill="{c}"/>',
    "pause": '<path d="M8.5 5v14M15.5 5v14" stroke-width="3.4"/>',
    "music": '<path d="M9 17.5V5.5l11-2.2v12"/><circle cx="6.3" cy="17.6" r="2.8" fill="{c}"/><circle cx="17.3" cy="15.4" r="2.8" fill="{c}"/>',
    "image": '<rect x="3" y="4" width="18" height="16" rx="2.2"/><circle cx="8.8" cy="9.3" r="1.8"/><path d="M3.5 17.5l5-5 4 4 3-3 5 5"/>',
    "sd": '<path d="M8 3h8.5l3.5 3.5V19a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7z"/><path d="M9 6.5v3.5M12 6.5v3.5M15 6.5v3.5"/>',
    "cd": '<circle cx="12" cy="12" r="9.2"/><circle cx="12" cy="12" r="2.4"/><path d="M12 5.6a6.4 6.4 0 0 1 6.4 6.4"/>',
    "undo": '<path d="M9 13.5L4 8.5l5-5"/><path d="M4 8.5h10a6 6 0 0 1 0 12h-3"/>',
    "broom": '<path d="M20 3.5l-7.2 7.2"/><path d="M12.6 9.8l2.6 2.6-1.6 3.2-7.6 5-2.6-2.6 5-7.6z"/><path d="M8.4 15.6l1.8 1.8"/>',
    "trash": '<path d="M4 7h16M9.5 7V4.5h5V7M6 7l1 13h10l1-13"/><path d="M10 11v5.5M14 11v5.5"/>',
    "star": '<path d="M12 3.2l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17.2l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" fill="{c}"/>',
    "list": '<path d="M9.5 6h10.5M9.5 12h10.5M9.5 18h10.5"/><path d="M4 6h1.5M4 12h1.5M4 18h1.5" stroke-width="2.8"/>',
    "save": '<path d="M5 3.5h11l4 4V19a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19V5a1.5 1.5 0 0 1 1-1.5z"/><path d="M8 3.5v5h7v-5M7.5 20.5v-6.5h9v6.5"/>',
    "tag": '<path d="M3.5 12.2V4.5a1 1 0 0 1 1-1h7.7l8.8 8.8-8.5 8.5z"/><circle cx="8" cy="8" r="1.4"/>',
    "question": '<circle cx="12" cy="12" r="9.2"/><path d="M9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .9-1 1.7"/><circle cx="12" cy="16.8" r=".9" fill="{c}" stroke="none"/>',
    "refresh": '<path d="M20 11.5a8 8 0 1 1-2.4-5.7"/><path d="M20.3 3.8v4.6h-4.6"/>',
    "key": '<circle cx="8" cy="15.5" r="4"/><path d="M10.9 12.6L20 3.5M16.5 7l3 3M14 9.5l2 2"/>',
    "arrow_left": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5" stroke-width="3"/>',
    "check_circle": '<circle cx="12" cy="12" r="10" fill="{c}" stroke="none"/><path d="M7 12.4l3.3 3.3L17.2 9" stroke="#06210f" stroke-width="2.6"/>',
    "down": '<path d="M6 9.5l6 6 6-6" stroke-width="2.4"/>',
    "up": '<path d="M6 14.5l6-6 6 6" stroke-width="2.4"/>',
    "warn": '<path d="M12 3.5l9.5 16.5h-19z"/><path d="M12 10v4.5"/><circle cx="12" cy="17.3" r=".9" fill="{c}" stroke="none"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
}


def svg(name, color=TEXT, width=1.9, glow=False, bg=BG1):
    body = ICONS[name].replace("{c}", color).replace("{bg}", bg)
    layers = ""
    if glow:
        for w, op in ((6.5, .10), (4.6, .16), (3.2, .28)):
            layers += f'<g stroke-width="{w}" opacity="{op}">{re.sub(r"stroke-width=.[0-9.]+.", "", body)}</g>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{layers}{body}</svg>')


_cache = {}


def pixmap(name, color=TEXT, size=20, glow=False, width=1.9):
    key = (name, color, size, glow, width)
    if key not in _cache:
        ratio = QApplication.instance().devicePixelRatio() if QApplication.instance() else 1
        pm = QPixmap(int(size * ratio), int(size * ratio))
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        QSvgRenderer(QByteArray(svg(name, color, width, glow).encode())).render(p)
        p.end()
        pm.setDevicePixelRatio(ratio)
        _cache[key] = pm
    return _cache[key]


def icon(name, color=TEXT, size=20):
    ic = QIcon(pixmap(name, color, size))
    ic.addPixmap(pixmap(name, "#5c6f8c", size), QIcon.Disabled)
    return ic


def write_qss_assets(folder):
    """Kleine afbeeldingen voor stylesheet (vinkjes, pijltjes)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, color, w in (("check", "#ffffff", 2.8), ("down", MUTED, 2.4), ("up", MUTED, 2.4)):
        (folder / f"{name}.svg").write_text(svg(name, color, w), encoding="utf-8")
    return folder.as_posix()


# ═══════════════════════════════════ widgets ══════════════════════════════════
class Background(QWidget):
    """Donkerblauwe achtergrond met lichtlijnen in de kop."""

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        g = QLinearGradient(0, 0, 0, r.height())
        g.setColorAt(0, QColor("#081428"))
        g.setColorAt(0.25, QColor("#060f20"))
        g.setColorAt(1, QColor(BG0))
        p.fillRect(r, g)
        # zachte gloed rechtsboven
        rg = QRadialGradient(QPointF(r.width() * 0.72, -40), r.width() * 0.45)
        rg.setColorAt(0, QColor(40, 110, 255, 70))
        rg.setColorAt(1, QColor(40, 110, 255, 0))
        p.fillRect(r, rg)
        # diagonale lichtlijnen
        w = r.width()
        for i, (x0, a, wd) in enumerate(((0.38, 90, 1.4), (0.42, 55, 1), (0.47, 35, 1), (0.80, 40, 1))):
            lg = QLinearGradient(w * x0, 0, w * x0 + 160, 70)
            lg.setColorAt(0, QColor(80, 160, 255, 0))
            lg.setColorAt(0.5, QColor(80, 160, 255, a))
            lg.setColorAt(1, QColor(80, 160, 255, 0))
            p.setPen(QPen(lg, wd))
            p.drawLine(QPointF(w * x0 - 40, 78), QPointF(w * x0 + 200, -10))
        # oranje glinstering + lijn onder de kop
        og = QLinearGradient(w * 0.80, 0, w * 0.95, 0)
        og.setColorAt(0, QColor(255, 138, 31, 0))
        og.setColorAt(0.6, QColor(255, 150, 50, 180))
        og.setColorAt(1, QColor(255, 138, 31, 0))
        p.setPen(QPen(og, 1.6))
        p.drawLine(QPointF(w * 0.80, 2), QPointF(w * 0.95, 2))
        bl = QLinearGradient(0, 0, w, 0)
        bl.setColorAt(0, QColor(40, 120, 255, 0))
        bl.setColorAt(0.5, QColor(40, 120, 255, 110))
        bl.setColorAt(1, QColor(40, 120, 255, 0))
        p.setPen(QPen(bl, 1))
        p.drawLine(0, 82, w, 82)
        p.end()


class Sidebar(QFrame):
    """Navigatie links, met radar-decoratie onderin."""

    def __init__(self):
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(92)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(6, 10, 6, 10)
        self.v.setSpacing(6)
        self.buttons = []

    def add(self, name, text, cb):
        b = QToolButton()
        b.setObjectName("nav")
        b.setText(text)
        b.setIcon(QIcon(pixmap(name, ACCENT, 30, glow=True)))
        b.setIconSize(QSize(30, 30))
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setCheckable(True)
        b.setAutoExclusive(True)
        b.setFixedSize(80, 74)
        b.clicked.connect(cb)
        self.v.addWidget(b, 0, Qt.AlignHCenter)
        self.buttons.append(b)
        return b

    def finish(self):
        self.v.addStretch()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2, self.height() - 75
        for r, a in ((62, 40), (48, 60), (34, 80), (20, 110)):
            p.setPen(QPen(QColor(50, 140, 255, a), 1.2))
            p.drawEllipse(QPointF(cx, cy), r, r)
        for ang, span, a in ((200, 70, 170), (20, 50, 130), (110, 30, 110)):
            p.setPen(QPen(QColor(70, 170, 255, a), 2.2))
            p.drawArc(QRectF(cx - 55, cy - 55, 110, 110), ang * 16, span * 16)
        p.setPen(QPen(QColor(50, 140, 255, 60), 1))
        p.drawLine(QPointF(cx - 66, cy), QPointF(cx + 66, cy))
        p.drawLine(QPointF(cx, cy - 66), QPointF(cx, cy + 66))
        rg = QRadialGradient(QPointF(cx, cy), 8)
        rg.setColorAt(0, QColor(120, 200, 255, 255))
        rg.setColorAt(1, QColor(40, 120, 255, 0))
        p.setBrush(rg)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx, cy), 8, 8)
        p.end()


class Card(QFrame):
    """Paneel met titelregel (icoon + tekst)."""

    def __init__(self, title, icon_name=None):
        super().__init__()
        self.setObjectName("card")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(14, 10, 14, 12)
        self.v.setSpacing(8)
        if title:
            h = QHBoxLayout()
            h.setSpacing(8)
            if icon_name:
                ic = QLabel()
                ic.setPixmap(pixmap(icon_name, ACCENT, 22, glow=True))
                h.addWidget(ic)
            t = QLabel(title)
            t.setObjectName("cardTitle")
            h.addWidget(t)
            h.addStretch()
            self.v.addLayout(h)


def glow(widget, color=ACCENT, radius=26, alpha=150):
    eff = QGraphicsDropShadowEffect(widget)
    c = QColor(color)
    c.setAlpha(alpha)
    eff.setColor(c)
    eff.setBlurRadius(radius)
    eff.setOffset(0, 0)
    widget.setGraphicsEffect(eff)
    return eff


class EmptyState(QWidget):
    """Groot gloeiend icoon met tekst, gecentreerd over een lijst."""

    def __init__(self, host, icon_name="folder_search", text=""):
        super().__init__(host)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        v = QVBoxLayout(self)
        v.setAlignment(Qt.AlignCenter)
        self.ic = QLabel()
        self.ic.setAlignment(Qt.AlignCenter)
        self.ic.setPixmap(pixmap(icon_name, ACCENT, 120, glow=True, width=1.6))
        self.ic.setStyleSheet("background:transparent")
        self.lbl = QLabel(text)
        self.lbl.setAlignment(Qt.AlignCenter)
        self.lbl.setStyleSheet(f"color:{MUTED};font-size:14px;background:transparent")
        self.lbl.setWordWrap(True)
        self.lbl.setMinimumWidth(420)
        v.addWidget(self.ic)
        v.addWidget(self.lbl)
        host.installEventFilter(self)
        self.resize(host.size())

    def setText(self, t):
        self.lbl.setText(t)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Resize:
            self.resize(obj.size())
        return False


def placeholder(name, text, w=260, h=170):
    ratio = QApplication.instance().devicePixelRatio() if QApplication.instance() else 1
    pm = QPixmap(int(w * ratio), int(h * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    ic = pixmap(name, ACCENT, 96, glow=True, width=1.6)
    p.drawPixmap(int((w - 96) / 2), 18, ic)
    p.setPen(QColor(TEXT))
    f = QFont()
    f.setPointSize(10)
    p.setFont(f)
    p.drawText(QRectF(0, 124, w, 30), Qt.AlignCenter, text)
    p.end()
    return pm


def info_table(rows):
    """HTML-tabel: sleutel (grijs) · waarde."""
    tr = "".join(f"<tr><td style='color:{MUTED};padding:2px 10px 2px 0;white-space:nowrap'>{k}:</td>"
                 f"<td style='padding:2px 0'>{v}</td></tr>" for k, v in rows)
    return f"<table cellspacing='0' cellpadding='0'>{tr}</table>"


# ═══════════════════════ emoji → iconen in knoppen en tabs ════════════════════
EMOJI_ICON = [("🔎", "search"), ("🔍", "search"), ("★", "star"), ("🎧", "music"), ("💾", "save"), ("📋", "list"),
              ("📀", "cd"), ("💿", "cd"), ("📁", "folder_plus"), ("✔", "check"), ("↶", "undo"), ("🧹", "broom"),
              ("🔄", "refresh"), ("←", "arrow_left"), ("✎", "tag"), ("🎵", "music"), ("🎬", "play"),
              ("🖼", "image"), ("+ Map", "folder_plus"), ("+ Nieuw", "folder_plus"), ("− ", "trash"), ("ℹ", "info")]


def _match(text):
    t = text.strip()
    for em, name in EMOJI_ICON:
        if t.startswith(em):
            return name, (t[2:] if em.startswith(("+ ", "− ")) else t[len(em):]).strip()
    return None, text


def iconize(root):
    for b in root.findChildren(QPushButton):
        if b.property("_ic"):
            continue
        name, rest = _match(b.text())
        if name:
            color = "#ffffff" if b.objectName() == "primary" else (ORANGE if b.objectName() == "orange" else ACCENT)
            b.setIcon(icon(name, color, 18))
            b.setIconSize(QSize(18, 18))
            b.setText(rest)
        b.setProperty("_ic", True)
    for tw in root.findChildren(QTabWidget):
        for i in range(tw.count()):
            name, rest = _match(tw.tabText(i))
            if name:
                tw.setTabIcon(i, icon(name, "#ffffff", 18))
                tw.setTabText(i, rest)


class AutoIcons(QObject):
    """Zet iconen in elk venster dat verschijnt (ook dialogen)."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
            iconize(obj)
        return False


def dark_titlebar(widget):
    if os.name != "nt":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        val = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), 4)
        col = ctypes.c_int(0x00281408)          # COLORREF 0x00BBGGRR → #081428
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(col), 4)
    except Exception:
        pass


def stylesheet(assets):
    return f"""
* {{ font-family: "Segoe UI", "Inter", "Noto Sans", sans-serif; }}
QWidget {{ color:{TEXT}; font-size:13px; }}
QMainWindow, QDialog {{ background:{BG0}; }}
QDialog QWidget {{ }}
QLabel {{ background:transparent; }}
QToolTip {{ background:#0d1c36; color:{TEXT}; border:1px solid {BORDER}; padding:5px; }}
#sidebar {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #0b1a36, stop:1 #071022);
           border:1px solid {BORDER}; border-radius:12px; }}
QToolButton#nav {{ background:transparent; border:none; border-radius:10px; color:{TEXT}; font-size:12px;
                   padding:6px 2px 4px 2px; }}
QToolButton#nav:hover {{ background:rgba(42,149,255,0.10); }}
QToolButton#nav:checked {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(42,149,255,0.28),
                   stop:1 rgba(42,149,255,0.10)); border:1px solid #2a6fd6; }}
QToolButton#hdr {{ background:transparent; border:none; border-radius:8px; padding:4px; }}
QToolButton#hdr:hover {{ background:rgba(42,149,255,0.15); }}
#card, QGroupBox {{ background:rgba(11,24,48,0.88); border:1px solid {BORDER}; border-radius:12px; }}
QGroupBox {{ margin-top:16px; padding:10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin:margin; left:12px; padding:0 4px; color:#7fb6ff; font-weight:600; }}
#cardTitle {{ font-size:15px; font-weight:600; }}
#title {{ font-size:26px; font-weight:700; }}
#subtitle {{ color:{MUTED}; font-size:13px; }}
#status {{ color:#7fb6ff; }}
QPushButton {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #12274a, stop:1 #0c1c38);
               border:1px solid {BORDER}; border-radius:8px; padding:7px 14px; color:{TEXT}; }}
QPushButton:hover {{ border-color:{BORDER_HI}; background:#132c55; }}
QPushButton:pressed {{ background:#0b1a33; }}
QPushButton:disabled {{ color:#5c6f8c; border-color:#14284a; background:#0a1630; }}
QPushButton#primary {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #36a2ff, stop:1 #0f6be0);
               border:1px solid #58b4ff; color:white; font-weight:700; font-size:15px; }}
QPushButton#primary:hover {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #4cb0ff, stop:1 #1a78f0); }}
QPushButton#primary:disabled {{ background:#12305e; border-color:#1d3e72; color:#6f87ab; }}
QPushButton#orange {{ background:rgba(255,138,31,0.06); border:1px solid {ORANGE}; color:#ffb877; font-weight:600; }}
QPushButton#orange:hover {{ background:rgba(255,138,31,0.16); }}
QPushButton#orange:disabled {{ border-color:#6b4520; color:#8a6a4a; background:transparent; }}
QPushButton[text="…"] {{ padding:4px; }}
QPushButton#link {{ background:transparent; border:none; color:{MUTED}; text-align:left; padding:2px; }}
QPushButton#link:hover {{ color:{TEXT}; }}
QLineEdit, QSpinBox, QComboBox {{ background:#07122a; border:1px solid {BORDER}; border-radius:7px;
               padding:6px 8px; selection-background-color:{ACCENT2}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color:{BORDER_HI}; }}
QComboBox::drop-down {{ border:none; width:26px; }}
QComboBox::down-arrow {{ image:url({assets}/down.svg); width:14px; height:14px; }}
QComboBox QAbstractItemView {{ background:#0b1830; border:1px solid {BORDER}; selection-background-color:#1a4a8f; }}
QSpinBox::up-button, QSpinBox::down-button {{ border:none; width:20px; background:transparent; }}
QSpinBox::up-arrow {{ image:url({assets}/up.svg); width:12px; height:12px; }}
QSpinBox::down-arrow {{ image:url({assets}/down.svg); width:12px; height:12px; }}
QListWidget, QTreeWidget, QTableWidget {{ background:#07122a; alternate-background-color:#091631;
               border:1px solid {BORDER}; border-radius:10px; outline:0; }}
QListWidget::item {{ padding:3px 4px; border-radius:4px; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {{ background:#164390; }}
QTreeWidget::item {{ height:26px; }}
QHeaderView::section {{ background:#0d1c38; color:{TEXT}; border:none; border-bottom:1px solid {BORDER};
               padding:8px 6px; font-weight:600; }}
QCheckBox {{ spacing:8px; background:transparent; }}
QCheckBox::indicator, QRadioButton::indicator, QTreeWidget::indicator, QListWidget::indicator,
QTableWidget::indicator {{ width:16px; height:16px; border:1.5px solid #3a5784; background:#07122a; }}
QCheckBox::indicator, QTreeWidget::indicator, QListWidget::indicator, QTableWidget::indicator {{ border-radius:4px; }}
QRadioButton::indicator {{ border-radius:9px; }}
QCheckBox::indicator:checked, QTreeWidget::indicator:checked, QListWidget::indicator:checked,
QTableWidget::indicator:checked {{ background:{ACCENT}; border-color:{ACCENT}; image:url({assets}/check.svg); }}
QTreeWidget::indicator:indeterminate {{ background:#1a4a8f; border-color:{ACCENT}; }}
QRadioButton::indicator:checked {{ background:qradialgradient(cx:.5,cy:.5,radius:.5,fx:.5,fy:.5, stop:0 #fff,
               stop:.35 #fff, stop:.45 {ACCENT}, stop:1 {ACCENT}); border-color:{ACCENT}; }}
QTabWidget::pane {{ border:1px solid {BORDER}; border-radius:12px; background:rgba(9,20,42,0.92); top:-1px; }}
QTabBar::tab {{ background:#0e1f3e; border:1px solid {BORDER}; padding:9px 20px; margin-right:6px;
               border-top-left-radius:9px; border-top-right-radius:9px; font-weight:600; }}
QTabBar::tab:hover {{ border-color:{BORDER_HI}; }}
QTabBar::tab:selected {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #36a2ff, stop:1 #0f6be0);
               border-color:#58b4ff; }}
QProgressBar {{ background:#0a1630; border:none; border-radius:3px; }}
QProgressBar::chunk {{ background:qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0f6be0, stop:1 #5cc0ff);
               border-radius:3px; }}
QScrollBar:vertical {{ background:transparent; width:10px; margin:2px; }}
QScrollBar::handle:vertical {{ background:#1f3d6b; border-radius:4px; min-height:30px; }}
QScrollBar:horizontal {{ background:transparent; height:10px; margin:2px; }}
QScrollBar::handle:horizontal {{ background:#1f3d6b; border-radius:4px; min-width:30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
QSplitter::handle {{ background:transparent; }}
QMenu {{ background:#0b1830; border:1px solid {BORDER}; padding:4px; }}
QMenu::item {{ padding:6px 20px; border-radius:5px; }}
QMenu::item:selected {{ background:#164390; }}
QMessageBox {{ background:{BG0}; }}
#preview {{ background:#07122a; border:1px solid {BORDER}; border-radius:10px; color:{MUTED}; }}
#bottombar {{ background:rgba(8,18,38,0.95); border-top:1px solid {BORDER}; }}
"""
