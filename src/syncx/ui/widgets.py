"""Small shared widgets: cards, status pills, the logo and the sync icon."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QLabel, QVBoxLayout, QWidget

from . import theme


def card(parent: QWidget | None = None) -> QFrame:
    f = QFrame(parent)
    f.setObjectName("Card")
    shadow = QGraphicsDropShadowEffect(f)
    shadow.setBlurRadius(36)
    shadow.setOffset(0, 8)
    shadow.setColor(QColor(15, 60, 80, 28))
    f.setGraphicsEffect(shadow)
    return f


def label(text: str, name: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def pill(status: str) -> QLabel:
    text, fg, bg = theme.STATUS_STYLE.get(status, (status.replace("_", " ").title(), theme.MUTED, "#F1F5F9"))
    lb = QLabel(text)
    lb.setAlignment(Qt.AlignCenter)
    lb.setStyleSheet(f"QLabel {{ color: {fg}; background: {bg}; border-radius: 10px; padding: 3px 10px;"
                     f" font-size: 12px; font-weight: 600; }}")
    return lb


def pill_text(role: str) -> QLabel:
    fg, bg = (theme.ACCENT, theme.ACCENT_SOFT) if role == "Owner" else (theme.MUTED, "#F1F5F9")
    lb = QLabel(role)
    lb.setStyleSheet(f"QLabel {{ color: {fg}; background: {bg}; border-radius: 10px; padding: 3px 10px;"
                     f" font-size: 12px; font-weight: 600; }}")
    return lb


def logo_pixmap(size: int = 32) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(theme.ACCENT))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.28, size * 0.28)
    pen = QPen(QColor("white"), size * 0.09, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    m = size * 0.27
    r = QRectF(m, m, size - 2 * m, size - 2 * m)
    p.drawArc(r, 30 * 16, 150 * 16)
    p.drawArc(r, 210 * 16, 150 * 16)
    a = size * 0.12
    p.drawLine(int(r.right()), int(r.center().y() - a), int(r.right()), int(r.center().y() + a * 0.2))
    p.drawLine(int(r.left()), int(r.center().y() + a), int(r.left()), int(r.center().y() - a * 0.2))
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for s in (16, 32, 64, 128, 256):
        icon.addPixmap(logo_pixmap(s))
    return icon


class SyncIcon(QWidget):
    """Rotating arrows while syncing; still when idle."""

    def __init__(self, parent: QWidget | None = None, size: int = 28):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._spinning = False
        self._color = QColor(theme.MUTED)
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)

    def set_state(self, spinning: bool, color: str) -> None:
        self._spinning = spinning
        self._color = QColor(color)
        if spinning and not self._timer.isActive():
            self._timer.start()
        elif not spinning:
            self._timer.stop()
            self._angle = 0
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 8) % 360
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        p.translate(s / 2, s / 2)
        p.rotate(self._angle)
        p.translate(-s / 2, -s / 2)
        pen = QPen(self._color, s * 0.1, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        m = s * 0.18
        r = QRectF(m, m, s - 2 * m, s - 2 * m)
        p.drawArc(r, 30 * 16, 140 * 16)
        p.drawArc(r, 210 * 16, 140 * 16)
        p.end()


def stat_block(title: str, value: str) -> tuple[QWidget, QLabel]:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(2)
    t = label(title, "Muted")
    v = label(value)
    v.setStyleSheet("font-size: 15px; font-weight: 600;")
    lay.addWidget(t)
    lay.addWidget(v)
    return w, v


class GlassBackground(QWidget):
    """Soft teal and blue gradient with light colour glows, so the frosted cards read as glass."""

    def paintEvent(self, _):  # noqa: N802
        from PySide6.QtGui import QLinearGradient, QRadialGradient

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, QColor("#DDF1EE"))
        g.setColorAt(0.5, QColor("#EEF4FA"))
        g.setColorAt(1, QColor("#E3E9F7"))
        p.fillRect(self.rect(), g)
        for cx, cy, r, col in ((0.08, 0.15, 0.45, QColor(15, 118, 110, 60)), (0.92, 0.25, 0.4, QColor(56, 120, 220, 45)),
                               (0.6, 1.0, 0.55, QColor(20, 150, 140, 40))):
            rg = QRadialGradient(w * cx, h * cy, max(w, h) * r)
            rg.setColorAt(0, col)
            c2 = QColor(col)
            c2.setAlpha(0)
            rg.setColorAt(1, c2)
            p.fillRect(self.rect(), rg)
        p.end()
