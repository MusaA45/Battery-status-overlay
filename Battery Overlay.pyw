"""
Glass-style battery widget (adaptive light/dark)
Just double-click this file. Missing packages are installed automatically on first run.

- Left-drag to move, right-click for Quit
- Red 0-19%, yellow 20-59%, green 60%+, always green while charging
- Lightning bolt only shows while charging
- Text/outline switch between white and dark depending on what's behind the widget
"""
import sys
import subprocess
import ctypes


def _bootstrap():
    """Install PyQt6 + psutil if missing (silent, no console window)."""
    try:
        import PyQt6  # noqa: F401
        import psutil  # noqa: F401
    except ImportError:
        try:
            subprocess.check_call(
                [sys.executable, "-m", "pip", "install", "PyQt6", "psutil"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            try:
                ctypes.windll.user32.MessageBoxW(
                    0,
                    "Couldn't install PyQt6 and psutil automatically.\n"
                    "Open Command Prompt and run:\n\npip install PyQt6 psutil",
                    "Battery widget", 0x10)
            except Exception:
                pass
            sys.exit(1)


_bootstrap()

import psutil  # noqa: E402
from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF  # noqa: E402
from PyQt6.QtGui import (QPainter, QColor, QPen, QBrush, QLinearGradient,  # noqa: E402
                         QPainterPath, QFont, QPolygonF, QFontMetrics,
                         QAction, qRed, qGreen, qBlue)
from PyQt6.QtWidgets import QApplication, QWidget, QMenu  # noqa: E402

# ---- Tweak these ----
WIDTH, HEIGHT = 132, 40
RED = QColor(255, 59, 48)
YELLOW = QColor(255, 204, 0)
GREEN = QColor(52, 199, 89)
BATTERY_MS = 2000       # how often to read the battery
BG_CHECK_MS = 60        # how often to check what's behind the widget
GO_DARK_ABOVE = 0.55    # background brightness (0-1) above which text goes dark
GO_LIGHT_BELOW = 0.45   # brightness below which text goes light again
FADE_SPEED = 0.25       # 0-1, higher = faster colour fade
# ---------------------


def fill_color(percent, charging):
    if charging:
        return GREEN
    if percent < 20:
        return RED
    if percent < 60:
        return YELLOW
    return GREEN


class BatteryWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(WIDTH, HEIGHT)

        self.percent = 0
        self.charging = False
        self.has_battery = True
        self._drag = None

        # 0.0 = light ink (for dark backgrounds), 1.0 = dark ink (for bright backgrounds)
        self.t = 0.0
        self.target = 0.0

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - WIDTH - 20, screen.top() + 20)

        self.refresh()
        t1 = QTimer(self)
        t1.timeout.connect(self.refresh)
        t1.start(BATTERY_MS)

        t2 = QTimer(self)
        t2.timeout.connect(self.check_background)
        t2.start(BG_CHECK_MS)

    # ---------- data ----------
    def refresh(self):
        b = psutil.sensors_battery()
        if b is None:
            self.has_battery = False
        else:
            self.has_battery = True
            self.percent = int(round(b.percent))
            self.charging = bool(b.power_plugged)
        self.update()

    # ---------- background brightness ----------
    def sample_luminance(self):
        """Average brightness (0-1) of a thin ring of screen just outside the widget.
        Sampling outside avoids picking up the widget itself."""
        scr = self.screen() or QApplication.primaryScreen()
        geo = scr.geometry()
        m = 8
        wx, wy = self.x() - geo.x(), self.y() - geo.y()   # widget pos relative to screen

        x0, y0 = max(0, wx - m), max(0, wy - m)
        x1 = min(geo.width(), wx + WIDTH + m)
        y1 = min(geo.height(), wy + HEIGHT + m)
        if x1 <= x0 or y1 <= y0:
            return None

        img = scr.grabWindow(0, x0, y0, x1 - x0, y1 - y0).toImage()
        if img.isNull():
            return None
        scale = img.width() / (x1 - x0)

        total, count = 0.0, 0
        for ly in range(y0, y1, 3):
            for lx in range(x0, x1, 3):
                if wx <= lx < wx + WIDTH and wy <= ly < wy + HEIGHT:
                    continue  # skip the widget's own area
                px = img.pixel(min(img.width() - 1, int((lx - x0) * scale)),
                               min(img.height() - 1, int((ly - y0) * scale)))
                total += (0.2126 * qRed(px) + 0.7152 * qGreen(px)
                          + 0.0722 * qBlue(px)) / 255.0
                count += 1
        return total / count if count else None

    def check_background(self):
        lum = self.sample_luminance()
        if lum is not None:
            # hysteresis stops flickering when the background is mid-grey
            if lum > GO_DARK_ABOVE:
                self.target = 1.0
            elif lum < GO_LIGHT_BELOW:
                self.target = 0.0

        if abs(self.target - self.t) > 0.01:
            self.t += (self.target - self.t) * FADE_SPEED
            self.update()
        elif self.t != self.target:
            self.t = self.target
            self.update()

    def ink(self, alpha):
        """White on dark backgrounds, near-black on bright ones (blended smoothly)."""
        v = int(round(255 * (1 - self.t) + 20 * self.t))
        return QColor(v, v, v, alpha)

    def glass(self, alpha):
        """The glass pill stays white in both modes."""
        return QColor(255, 255, 255, alpha)

    # ---------- painting ----------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw_glass(p)
        self.draw_content(p)

    def draw_glass(self, p):
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = 12

        inner = QLinearGradient(rect.topLeft(), rect.bottomRight())
        inner.setColorAt(0.0, self.glass(22))
        inner.setColorAt(0.5, self.glass(5))
        inner.setColorAt(1.0, self.glass(16))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(inner))
        p.drawRoundedRect(rect, radius, radius)

        edge = QLinearGradient(rect.topLeft(), rect.bottomRight())
        edge.setColorAt(0.0, self.glass(150))
        edge.setColorAt(0.28, self.glass(28))
        edge.setColorAt(0.72, self.glass(28))
        edge.setColorAt(1.0, self.glass(120))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QBrush(edge), 1.2))
        p.drawRoundedRect(rect, radius, radius)

    def draw_content(self, p):
        font = QFont("Segoe UI", 10)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        fm = QFontMetrics(font)

        if not self.has_battery:
            p.setPen(self.ink(220))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No battery")
            return

        text = f"{self.percent}%"
        text_w = fm.horizontalAdvance(text)
        icon_w, icon_h, nub_w = 30, 15, 3
        bolt_w, gap = 8, 6

        total = icon_w + nub_w + gap + text_w
        if self.charging:
            total += bolt_w + gap
        x = (self.width() - total) / 2
        cy = self.height() / 2

        body = QRectF(x, cy - icon_h / 2, icon_w, icon_h)
        color = fill_color(self.percent, self.charging)

        inset = 1.5
        interior = body.adjusted(inset, inset, -inset, -inset)
        fill_w = interior.width() * max(0, min(100, self.percent)) / 100
        if fill_w > 0:
            clip = QPainterPath()
            clip.addRoundedRect(interior, 2.5, 2.5)
            p.save()
            p.setClipPath(clip)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRect(QRectF(interior.left(), interior.top(),
                              fill_w, interior.height()))
            p.restore()

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(self.ink(215), 1.4))
        p.drawRoundedRect(body, 4, 4)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.ink(215))
        p.drawRoundedRect(QRectF(body.right() + 1, cy - 3, nub_w, 6), 1.5, 1.5)

        cursor = body.right() + nub_w + gap

        if self.charging:
            bx, bh = cursor, 13
            top = cy - bh / 2
            bolt = QPolygonF([
                QPointF(bx + 5.5, top),
                QPointF(bx + 0.5, top + 7.2),
                QPointF(bx + 3.6, top + 7.2),
                QPointF(bx + 2.4, top + bh),
                QPointF(bx + 7.6, top + 5.4),
                QPointF(bx + 4.5, top + 5.4),
            ])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.ink(240))
            p.drawPolygon(bolt)
            cursor += bolt_w + gap

        p.setPen(self.ink(235))
        p.drawText(QRectF(cursor, 0, text_w + 4, self.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   text)

    # ---------- interaction ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(QApplication.quit)
        menu.addAction(quit_action)
        menu.exec(e.globalPos())


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = BatteryWidget()
    w.show()
    sys.exit(app.exec())
