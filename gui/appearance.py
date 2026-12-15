"""Desktop materials and animated theme colors for the texture workspace."""
import sys
from PySide6.QtCore import QVariantAnimation, QEasingCurve, QPropertyAnimation
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import QWidget, QGraphicsOpacityEffect

# Base, five diffuse lights, primary accent and secondary accent.
THEMES = {
    "Аврора": ("#08122a", "#087e99", "#32569a", "#634598", "#553c99", "#106187", "#81edff", "#b9baff"),
    "Графит": ("#101215", "#39434d", "#343a42", "#252b32", "#393e48", "#212830", "#dce9f5", "#a3b8c9"),
    "Нефрит": ("#061b1e", "#0b756f", "#205c64", "#276557", "#105c50", "#145563", "#8bf5cc", "#68dfea"),
    "Закат": ("#1e1025", "#94454a", "#66345d", "#773657", "#753b65", "#54305b", "#ffcb99", "#ff9fbb"),
}


def supports_acrylic():
    if sys.platform != "win32" or sys.getwindowsversion().build < 22621:
        return False
    import ctypes
    return not hasattr(ctypes.windll.ntdll, "wine_get_version")


def enable_acrylic(window):
    """Windows 11 22H2+ transient window material, with a normal title bar."""
    import ctypes as c
    hwnd = c.c_void_p(int(window.winId()))
    try:
        dwm = c.windll.dwmapi
        margins = (c.c_int * 4)(-1, -1, -1, -1)
        if dwm.DwmExtendFrameIntoClientArea(hwnd, margins):
            return False
        def attribute(key, value):
            data = c.c_int(value)
            return dwm.DwmSetWindowAttribute(hwnd, key, c.byref(data), c.sizeof(data))
        attribute(20, 1)  # DWMWA_USE_IMMERSIVE_DARK_MODE
        if attribute(38, 3) == 0:  # DWMSBT_TRANSIENTWINDOW
            return True
        dwm.DwmExtendFrameIntoClientArea(hwnd, (c.c_int * 4)())
    except (AttributeError, OSError):
        pass
    return False


class GlassBackdrop(QWidget):
    acrylic = False

    def __init__(self):
        super().__init__()
        self.colors = list(map(QColor, next(iter(THEMES.values()))[:6]))
        self.transition = QVariantAnimation(self)
        self.transition.setDuration(300)
        self.transition.setStartValue(0.0)
        self.transition.setEndValue(1.0)
        self.transition.setEasingCurve(QEasingCurve.InOutCubic)
        self.transition.valueChanged.connect(self.blend)

    def set_theme(self, name):
        self.transition.stop()
        self.start = self.colors
        self.end = list(map(QColor, THEMES[name][:6]))
        if self.isVisible():
            self.transition.start()
        else:
            self.blend(1.0)

    def blend(self, fraction):
        def mix(a,b):
            return QColor(*(round(x+(y-x)*fraction) for x,y in zip(a.getRgb(),b.getRgb())))
        self.colors = [mix(a,b) for a,b in zip(self.start,self.end)]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        base = QColor(self.colors[0])
        base.setAlpha(158 if self.acrylic else 255)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(event.rect(), base)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        painter.scale(self.width(), self.height())
        lights = ((.02,.30,.39),(.39,-.07,.32),(.98,.06,.34),(.84,.89,.39),(.28,1.10,.32))
        for (x,y,radius), tint in zip(lights, self.colors[1:]):
            glow = QRadialGradient(x, y, radius)
            color = QColor(tint)
            color.setAlpha(175 if self.acrylic else 255)
            glow.setColorAt(0, color)
            color.setAlpha(0)
            glow.setColorAt(1, color)
            painter.fillRect(0, 0, 1, 1, glow)
        painter.end()


def fade_in(page):
    effect = QGraphicsOpacityEffect(page)
    page.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", effect)
    animation.setDuration(170)
    animation.setStartValue(.45)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.finished.connect(lambda: page.setGraphicsEffect(None) if page.graphicsEffect() is effect else None)
    animation.start()
