"""Pip the great tit (carbonero comun): tiny artwork, outfits, roaming actor and window.

The bird is 34 px tall (TIT_SIDE = 0.34). He sits side-on when perched and is
seen from behind, wings spread, when flying. He never faces the user head-on.

Everything is drawn with QPainter vector shapes so it stays sharp at any
display scale. The follow window is small and masked to the bird silhouette
(plus a compact notice bubble when one is visible), so clicks away from the
bird go to the desktop.
"""
import math
import random
import time

from PySide6.QtCore import Qt, QPointF, QRect, QRectF, QTimer
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen,
                           QPixmap, QTransform, QRegion)
from PySide6.QtWidgets import QWidget

TIT_SIDE = 0.34                     # bird scale: about 34 px tall
TIT_W, TIT_H = 260, 100             # follow window; only a small mask region takes clicks
ANCHOR_Y = TIT_H - 32               # bird centre inside the window
SIDE_DROP = 50.0 * TIT_SIDE         # feet offset below the bird centre
HIT_RADIUS = 16.0                   # comfortable click / snowball target for a 34 px bird
TOSS_RADIUS = 14.0                  # half height, used when landing after a throw
GRAV_TOSS = 1900.0
RAIN_MODES = (1, 2)
DARK = '#160f0b'

TIT = {
    'back': '#7d8b45', 'breast': '#f1cf3a', 'belly': '#f4d94f', 'wing': '#5c7086',
    'wing_bar': '#f2f5f8', 'wing_tip': '#3f5064', 'tail': '#566a80',
    'head': '#1b1a1e', 'bill': '#1b1a1e', 'leg': '#6b6458', 'hood': '#3f5b7a',
}


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def lerp(a, b, p):
    return a + (b - a) * p


def ease(p):
    p = clamp(p, 0.0, 1.0)
    return 2.0 * p * p if p < 0.5 else 1.0 - ((-2.0 * p + 2.0) ** 2) / 2.0


def _col(value, alpha=None):
    c = QColor(value) if isinstance(value, str) else QColor(value)
    if alpha is not None:
        c.setAlpha(int(alpha))
    return c


def _stroke(p, color, width, alpha=None):
    pen = QPen(_col(color, alpha))
    pen.setWidthF(width)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)


def _brush(p, color, alpha=None):
    if color is None:
        p.setBrush(Qt.NoBrush)
    else:
        p.setBrush(_col(color, alpha))


def _poly_path(points):
    path = QPainterPath()
    path.moveTo(points[0][0], points[0][1])
    for x, y in points[1:]:
        path.lineTo(x, y)
    path.closeSubpath()
    return path


def _poly(p, points, fill=None, stroke=None, sw=1.2, sa=128):
    _brush(p, fill)
    if stroke:
        _stroke(p, stroke, sw, sa)
    else:
        p.setPen(Qt.NoPen)
    p.drawPath(_poly_path(points))


def _ellipse(p, cx, cy, rx, ry, fill=None, stroke=None, sw=1.2, sa=128, deg=0.0, fa=None):
    p.save()
    p.translate(cx, cy)
    if deg:
        p.rotate(deg)
    _brush(p, fill, fa)
    if stroke:
        _stroke(p, stroke, sw, sa)
    else:
        p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(0.0, 0.0), rx, ry)
    p.restore()


def _ellipse_path(cx, cy, rx, ry, deg=0.0):
    path = QPainterPath()
    path.addEllipse(QPointF(0.0, 0.0), rx, ry)
    t = QTransform()
    t.translate(cx, cy)
    if deg:
        t.rotate(deg)
    return t.map(path)


def _star4(p, cx, cy, r, color, alpha=255):
    path = QPainterPath()
    path.moveTo(cx, cy - r)
    path.quadTo(cx + r * 0.16, cy - r * 0.16, cx + r, cy)
    path.quadTo(cx + r * 0.16, cy + r * 0.16, cx, cy + r)
    path.quadTo(cx - r * 0.16, cy + r * 0.16, cx - r, cy)
    path.quadTo(cx - r * 0.16, cy - r * 0.16, cx, cy - r)
    p.setPen(Qt.NoPen)
    p.setBrush(_col(color, alpha))
    p.drawPath(path)


def _path(p, path, fill=None, stroke=None, sw=1.2, sa=128, fa=None):
    _brush(p, fill, fa)
    if stroke:
        _stroke(p, stroke, sw, sa)
    else:
        p.setPen(Qt.NoPen)
    p.drawPath(path)


# ----------------------------------------------------------------- outfits
def _scarf(p, col, trim, sway):
    p.save()
    p.translate(6.0, -64.0)
    tail = QPainterPath()
    tail.moveTo(-4.0, -2.0)
    tail.quadTo(-18.0 + sway, 3.0, -19.0 + sway, 15.0)
    tail.lineTo(-10.0 + sway, 16.0)
    tail.quadTo(-9.0 + sway, 5.0, 3.0, 1.0)
    tail.closeSubpath()
    _path(p, tail, fill=col, stroke=DARK, sw=1.3)
    _stroke(p, trim, 2.0)
    p.drawLine(QPointF(-17.0 + sway, 11.0), QPointF(-11.0 + sway, 12.0))
    _ellipse(p, 6.0, -1.0, 18.5, 6.0, fill=col, stroke=DARK, sw=1.3, deg=-11.5)
    p.setBrush(Qt.NoBrush)
    _stroke(p, trim, 1.8)
    band = QPainterPath()
    band.moveTo(-8.0, 1.0)
    band.quadTo(4.0, 5.0, 22.0, -3.0)
    p.drawPath(band)
    p.restore()


def _hood_back(p):
    _ellipse(p, 15.0, -81.0, 23.5, 23.5, fill=TIT['hood'], stroke=DARK, sw=1.5)


def _cape(p):
    path = QPainterPath()
    path.moveTo(-14.0, -60.0)
    path.quadTo(8.0, -70.0, 37.0, -57.0)
    path.quadTo(38.0, -40.0, 26.0, -33.0)
    path.quadTo(4.0, -27.0, -14.0, -38.0)
    path.quadTo(-21.0, -47.0, -14.0, -60.0)
    path.closeSubpath()
    _path(p, path, fill=TIT['hood'], stroke=DARK, sw=1.5)
    _ellipse(p, 20.0, -45.0, 1.6, 1.6, fill='#e8c95a')
    _ellipse(p, 20.0, -38.0, 1.6, 1.6, fill='#e8c95a')


def _head_outfit(p, mode, cold=False):
    """Outfits drawn in head coordinates: head centre (17, -80), radius 19.5."""
    if mode == 0:  # snow: red beanie with pompom (scarf is drawn at body level)
        p.save()
        p.setBrush(_col('#d9433f'))
        _stroke(p, DARK, 1.4)
        dome = QPainterPath()
        dome.moveTo(17.0 - 21.5, -86.0)
        dome.arcTo(QRectF(17.0 - 21.5, -86.0 - 16.0, 43.0, 32.0), 180.0, -180.0)
        dome.closeSubpath()
        p.drawPath(dome)
        rr = QPainterPath()
        rr.addRoundedRect(QRectF(17.0 - 22.5, -90.5, 45.0, 7.5), 3.5, 3.5)
        _path(p, rr, fill='#f3ede2', stroke=DARK, sw=1.2)
        _ellipse(p, 17.0, -102.5, 4.6, 4.6, fill='#f8f5ee', stroke=DARK, sw=1.2)
        p.restore()
    elif mode == 1:  # rain: yellow sou'wester hat
        dome = QPainterPath()
        dome.moveTo(17.0 - 21.5, -91.0)
        dome.arcTo(QRectF(17.0 - 21.5, -91.0 - 13.0, 43.0, 26.0), 180.0, -180.0)
        dome.closeSubpath()
        _path(p, dome, fill='#f2c230', stroke=DARK, sw=1.4)
        _ellipse(p, 17.0, -91.0, 27.5, 4.4, fill='#f2c230', stroke=DARK, sw=1.3)
        p.setBrush(Qt.NoBrush)
        _stroke(p, '#ffffff', 1.6, 115)
        p.drawArc(QRectF(17.0 - 16.0, -91.0 - 16.0, 32.0, 32.0), 30 * 16, 60 * 16)
    elif mode == 3:  # leaves: autumn leaf
        p.save()
        p.translate(4.0, -98.0)
        p.rotate(-40.0)
        leaf = QPainterPath()
        leaf.moveTo(0.0, 0.0)
        leaf.quadTo(-10.0, -10.0, 0.0, -22.0)
        leaf.quadTo(10.0, -10.0, 0.0, 0.0)
        leaf.closeSubpath()
        _path(p, leaf, fill='#e2812f', stroke=DARK, sw=1.3)
        _stroke(p, '#8a4a1a', 1.4)
        p.drawLine(QPointF(0.0, -2.0), QPointF(0.0, -18.0))
        p.restore()
    elif mode == 4:  # petals: pink flower
        p.save()
        p.translate(1.0, -101.0)
        for i in range(5):
            a = i * math.tau / 5.0 - 0.4
            _ellipse(p, math.cos(a) * 5.4, math.sin(a) * 5.4, 4.4, 4.4,
                     fill='#f59bbb', stroke=DARK, sw=1.1)
        _ellipse(p, 0.0, 0.0, 3.2, 3.2, fill='#f7d44c', stroke=DARK, sw=1.0)
        p.restore()
    elif mode == 5:  # fireflies: two glowing lanterns on antennae
        _stroke(p, '#3a352c', 1.7)
        a1 = QPainterPath()
        a1.moveTo(8.0, -98.0)
        a1.quadTo(5.0, -105.0, 1.0, -111.0)
        p.drawPath(a1)
        a2 = QPainterPath()
        a2.moveTo(24.0, -97.0)
        a2.quadTo(29.0, -103.0, 31.0, -110.0)
        p.drawPath(a2)
        for x, y in ((0.5, -112.0), (31.5, -111.0)):
            _ellipse(p, x, y, 4.6, 4.6, fill='#ffe680', fa=70)
            _ellipse(p, x, y, 3.1, 3.1, fill='#ffe680')
    elif mode == 6:  # meteors: star nightcap
        cap = QPainterPath()
        cap.moveTo(37.0, -95.0)
        cap.quadTo(8.0, -109.0, -21.0, -114.0)
        cap.quadTo(0.0, -99.0, 0.0, -94.0)
        cap.closeSubpath()
        _path(p, cap, fill='#2d3a66', stroke=DARK, sw=1.4)
        band = QPainterPath()
        band.addRoundedRect(QRectF(-1.0, -99.5, 39.0, 6.5), 3.0, 3.0)
        _path(p, band, fill='#e8c95a', stroke=DARK, sw=1.1)
        _star4(p, -20.0, -113.5, 5.2, '#ffd95e')
        _ellipse(p, 8.0, -103.0, 1.3, 1.3, fill='#ffd95e')
        _ellipse(p, 20.0, -99.0, 1.1, 1.1, fill='#ffd95e')
    elif mode == 8:  # clouds: little cloud puff
        _ellipse(p, 17.0, -93.0, 16.0, 6.5, fill='#f5f8fc', stroke='#6e84a0', sw=1.3, sa=150)
        for x, y, r in ((6.0, -95.0, 8.0), (17.0, -102.0, 10.0), (29.0, -96.0, 8.0)):
            _ellipse(p, x, y, r, r, fill='#f5f8fc', stroke='#6e84a0', sw=1.3, sa=150)
        _ellipse(p, 15.0, -90.0, 15.0, 3.5, fill='#96afcd', fa=70)
    elif mode == 9:  # clear: sunglasses
        p.save()
        lens = QPainterPath()
        lens.addRoundedRect(QRectF(14.0, -90.0, 15.5, 8.4), 3.6, 3.6)
        _path(p, lens, fill='#151920', stroke='#ffffff', sw=1.0, sa=90)
        lens2 = QPainterPath()
        lens2.addRoundedRect(QRectF(29.5, -89.5, 9.0, 7.6), 3.2, 3.2)
        _path(p, lens2, fill='#151920', stroke='#ffffff', sw=1.0, sa=90)
        _stroke(p, '#151920', 2.0)
        p.drawLine(QPointF(14.0, -86.5), QPointF(2.0, -88.0))
        _stroke(p, '#ffffff', 1.2, 150)
        p.drawLine(QPointF(17.5, -87.5), QPointF(22.0, -88.8))
        p.restore()


def draw_tit_side(p, opt=None):
    """Side view, facing right, feet at (0, 0). All units are bird units (~100 tall)."""
    o = opt or {}
    mode = int(o.get('mode', -1))
    cold = bool(o.get('cold', False))
    p.save()
    p.translate(0.0, -float(o.get('bob', 0.0)))
    # tail
    p.save()
    p.translate(-20.0, -41.0)
    p.rotate(math.degrees(-0.16 + float(o.get('tail_rot', 0.0)) + float(o.get('lean', 0.0)) * 0.5))
    _poly(p, [(5.0, -6.0), (-32.0, -6.5), (-30.0, 0.0), (-32.0, 6.5), (5.0, 7.0)], fill=TIT['tail'], stroke=DARK, sw=1.2)
    _brush(p, '#1c2434', 95)
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(-29.0, -4.5, 27.0, 2.0))
    p.restore()
    # legs and toes
    _stroke(p, TIT['leg'], 2.6)
    p.drawLine(QPointF(-3.0, -22.0), QPointF(-5.0, -2.0))
    p.drawLine(QPointF(8.0, -22.0), QPointF(10.0, -2.0))
    _stroke(p, TIT['leg'], 2.2)
    for x0, y0, x1, y1 in ((-5.0, -2.0, -1.0, 1.5), (-5.0, -2.0, -10.0, 2.0),
                           (10.0, -2.0, 14.0, 1.5), (10.0, -2.0, 5.0, 2.0)):
        p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
    # body
    p.save()
    p.translate(0.0, -34.0)
    p.rotate(math.degrees(float(o.get('lean', 0.0))))
    p.translate(0.0, 34.0)
    body = _ellipse_path(-2.0, -46.0, 32.0, 25.5, -12.6)
    _path(p, body, fill=TIT['back'])
    p.save()
    p.setClipPath(body)
    _ellipse(p, 9.0, -37.0, 25.0, 23.0, fill=TIT['breast'], deg=-11.5)
    _ellipse(p, 0.0, -24.0, 22.0, 12.0, fill=TIT['belly'], deg=-5.7)
    _poly(p, [(10.0, -68.0), (22.0, -64.0), (25.0, -18.0), (15.0, -16.0)], fill='#1b1a1c')
    p.restore()
    _brush(p, None)
    _stroke(p, DARK, 1.6)
    p.drawPath(body)
    # folded wing
    p.save()
    wing_open = float(o.get('wing_open', 0.0))
    if wing_open:
        p.translate(2.0, -58.0)
        p.rotate(math.degrees(wing_open))
        p.translate(-2.0, 58.0)
    wing = _poly_path([(4.0, -58.0), (-14.0, -62.0), (-34.0, -46.0), (-33.0, -38.0),
                       (-10.0, -28.0), (5.0, -34.0)])
    _path(p, wing, fill=TIT['wing'], stroke=DARK, sw=1.4)
    p.save()
    p.setClipPath(wing)
    _poly(p, [(-11.0, -63.0), (-6.0, -63.0), (-24.0, -29.0), (-30.0, -33.0)], fill=TIT['wing_bar'])
    p.restore()
    _stroke(p, '#000000', 1.2, 60)
    for x1, y1, x2, y2, x3, y3 in ((-6.0, -54.0, -18.0, -48.0, -29.0, -40.0),
                                   (-4.0, -46.0, -14.0, -40.0, -24.0, -34.0)):
        path = QPainterPath()
        path.moveTo(x1, y1)
        path.quadTo(x2, y2, x3, y3)
        p.drawPath(path)
    p.restore()
    p.restore()  # lean
    # head
    lean = float(o.get('lean', 0.0))
    p.save()
    p.translate(lean * 46.0 + float(o.get('head_dx', 0.0)), lean * 17.0 + float(o.get('head_dy', 0.0)))
    if mode == 2:
        _hood_back(p)
    head = _ellipse_path(17.0, -80.0, 19.5, 19.5)
    _path(p, head, fill=TIT['head'])
    p.save()
    p.setClipPath(head)
    _ellipse(p, 26.0, -75.0, 11.0, 9.5, fill='#f2f1ea', deg=5.7)
    _ellipse(p, 14.0, -95.0, 17.0, 7.0, fill='#404250', fa=128)
    p.restore()
    _brush(p, None)
    _stroke(p, DARK, 1.6)
    p.drawPath(head)
    # beak (a little longer so it reads at 34 px)
    beak = _poly_path([(33.0, -88.5), (50.0, -80.0), (33.0, -73.0)])
    _path(p, beak, fill=TIT['bill'], stroke='#08080a', sw=1.1, sa=165)
    _stroke(p, '#ffffff', 1.1, 78)
    p.drawLine(QPointF(37.0, -85.2), QPointF(46.5, -80.6))
    # eye
    if o.get('blink', False):
        _stroke(p, '#f5f4f0', 2.0, 205)
        bl = QPainterPath()
        bl.moveTo(20.5, -84.0)
        bl.quadTo(24.0, -81.5, 27.5, -84.0)
        p.drawPath(bl)
    else:
        _ellipse(p, 24.0, -84.0, 3.1, 3.1, fill='#0d0c0e')
        _ellipse(p, 23.0, -85.2, 1.15, 1.15, fill='#ffffff', fa=215)
    _head_outfit(p, mode, cold)
    p.restore()
    # body-level outfits
    wind = float(o.get('wind', 0.0))
    if mode == 2:
        _cape(p)
    if mode == 1:
        _scarf(p, '#f2c230', '#d79f1c', wind)
    elif mode == 7:
        _scarf(p, '#8fb9b0', '#e7f0ee', wind * 1.2)
    elif mode == 0:
        _scarf(p, '#d9433f', '#f3ede2', wind)
    elif cold and mode in (3, 4, 8, 9):
        _scarf(p, '#d9433f', '#f8e6a8', wind)
    if o.get('chirp', False):
        _stroke(p, '#f0f6ff', 1.3, 180)
        p.setBrush(Qt.NoBrush)
        for r in (5.0, 10.0):
            path = QPainterPath()
            path.arcMoveTo(QRectF(46.0 - r, -79.0 - r, 2.0 * r, 2.0 * r), -32.0)
            path.arcTo(QRectF(46.0 - r, -79.0 - r, 2.0 * r, 2.0 * r), -32.0, 64.0)
            p.drawPath(path)
    p.restore()


def _wing_back(p, side, ang):
    p.save()
    p.translate(side * 7.0, -12.0)
    p.scale(side, 1.0)
    p.rotate(-math.degrees(ang))
    pts = [(0.0, -4.0), (10.0, -11.0), (22.0, -15.5), (38.0, -16.0), (54.0, -13.0),
           (66.0, -7.0), (72.0, -1.0), (67.0, 3.0), (60.0, 0.0), (57.0, 5.0),
           (50.0, 2.0), (46.0, 8.0), (39.0, 5.0), (34.0, 10.0), (24.0, 9.0),
           (12.0, 7.0), (0.0, 4.0)]
    wing = _poly_path(pts)
    _path(p, wing, fill=TIT['wing'], stroke=DARK, sw=1.3, sa=105)
    p.save()
    p.setClipPath(wing)
    _poly(p, [(25.0, -18.0), (33.0, -19.0), (36.0, 12.0), (27.0, 11.0)], fill=TIT['wing_bar'])
    p.restore()
    _poly(p, [(56.0, -14.0), (66.0, -7.0), (72.0, -1.0), (67.0, 3.0), (58.0, 3.0), (62.0, -2.0)],
          fill=TIT['wing_tip'])
    p.restore()


def _back_outfit(p, mode, cold=False):
    """Outfits seen from behind. Head centre (0, -25), radius 11.5."""
    if mode == 0:
        dome = QPainterPath()
        dome.moveTo(-13.0, -29.0)
        dome.arcTo(QRectF(-13.0, -29.0 - 9.5, 26.0, 19.0), 180.0, -180.0)
        dome.closeSubpath()
        _path(p, dome, fill='#d9433f', stroke=DARK, sw=1.3)
        band = QPainterPath()
        band.addRoundedRect(QRectF(-13.0, -32.0, 26.0, 4.5), 2.2, 2.2)
        _path(p, band, fill='#f3ede2', stroke=DARK, sw=1.0)
        _ellipse(p, 0.0, -40.0, 3.1, 3.1, fill='#f8f5ee', stroke=DARK, sw=1.0)
    elif mode == 1:
        dome = QPainterPath()
        dome.moveTo(-13.0, -30.0)
        dome.arcTo(QRectF(-13.0, -30.0 - 8.5, 26.0, 17.0), 180.0, -180.0)
        dome.closeSubpath()
        _path(p, dome, fill='#f2c230', stroke=DARK, sw=1.3)
        _ellipse(p, 0.0, -30.0, 16.5, 3.0, fill='#f2c230', stroke=DARK, sw=1.1)
    elif mode == 3:
        p.save()
        p.translate(0.0, -36.0)
        p.rotate(28.0)
        leaf = QPainterPath()
        leaf.moveTo(0.0, 0.0)
        leaf.quadTo(-6.0, -5.0, 0.0, -12.0)
        leaf.quadTo(6.0, -5.0, 0.0, 0.0)
        leaf.closeSubpath()
        _path(p, leaf, fill='#e2812f', stroke=DARK, sw=1.2)
        p.restore()
    elif mode == 4:
        p.save()
        p.translate(0.0, -37.0)
        for i in range(5):
            a = i * math.tau / 5.0
            _ellipse(p, math.cos(a) * 3.1, math.sin(a) * 3.1, 2.6, 2.6, fill='#f59bbb')
        _ellipse(p, 0.0, 0.0, 2.0, 2.0, fill='#f7d44c')
        p.restore()
    elif mode == 5:
        for x in (-5.0, 5.0):
            _ellipse(p, x, -40.0, 4.0, 4.0, fill='#ffe680', fa=70)
            _ellipse(p, x, -40.0, 2.4, 2.4, fill='#ffe680')
    elif mode == 6:
        cap = QPainterPath()
        cap.moveTo(-11.0, -33.0)
        cap.lineTo(11.0, -33.0)
        cap.quadTo(6.0, -44.0, 12.0, -50.0)
        cap.quadTo(-2.0, -44.0, -11.0, -33.0)
        cap.closeSubpath()
        _path(p, cap, fill='#2d3a66', stroke=DARK, sw=1.3)
        band = QPainterPath()
        band.addRect(QRectF(-12.0, -35.5, 24.0, 4.0))
        _path(p, band, fill='#e8c95a')
        _star4(p, 12.0, -50.0, 3.4, '#ffd95e')
    elif mode == 8:
        _ellipse(p, 0.0, -36.0, 9.0, 4.0, fill='#f5f8fc', stroke='#6e84a0', sw=1.2, sa=150)
        for x, y, r in ((-6.0, -38.0, 4.6), (0.0, -42.0, 5.6), (6.0, -38.0, 4.6)):
            _ellipse(p, x, y, r, r, fill='#f5f8fc', stroke='#6e84a0', sw=1.2, sa=150)
    if mode == 0:
        _ellipse(p, 0.0, -12.0, 12.0, 4.0, fill='#d9433f')
    elif mode == 7:
        _ellipse(p, 0.0, -12.0, 12.5, 4.4, fill='#8fb9b0', stroke=DARK, sw=1.0)
    if mode == 2:
        cape = QPainterPath()
        cape.moveTo(-13.0, -15.0)
        cape.quadTo(0.0, -21.0, 13.0, -15.0)
        cape.quadTo(13.0, -2.0, 9.0, 2.0)
        cape.quadTo(0.0, 6.0, -9.0, 2.0)
        cape.quadTo(-13.0, -2.0, -13.0, -15.0)
        cape.closeSubpath()
        _path(p, cape, fill=TIT['hood'], stroke=DARK, sw=1.2)
    if cold and mode in (3, 4, 8, 9):
        _ellipse(p, 0.0, -12.0, 12.0, 4.0, fill='#d9433f')


def draw_tit_back(p, phase, glide, opt=None):
    """Back view while flying, body centred at (0, 0)."""
    o = opt or {}
    mode = int(o.get('mode', -1))
    cold = bool(o.get('cold', False))
    ang = (0.17 + math.sin(phase * 0.9) * 0.07) if glide else (math.sin(phase) * 0.82 + 0.08)
    fl, fw = 18.0, 21.0
    p.save()
    fan = _poly_path([(-6.0, 12.0), (6.0, 12.0), (fw, 12.0 + fl), (fw * 0.62, 21.0 + fl),
                      (0.0, 17.0 + fl), (-fw * 0.62, 21.0 + fl), (-fw, 12.0 + fl)])
    _path(p, fan, fill=TIT['tail'], stroke=DARK, sw=1.3)
    _stroke(p, '#000000', 1.1, 56)
    for i in range(-2, 3):
        p.drawLine(QPointF(i * 2.2, 15.0), QPointF(i * fw * 0.33, 18.0 + fl))
    for side in (-1, 1):
        _wing_back(p, side, ang)
    body = _ellipse_path(0.0, -2.0, 11.5, 21.0)
    _path(p, body, fill=TIT['back'], stroke=DARK, sw=1.4)
    for side in (-1, 1):
        _ellipse(p, side * 8.0, -11.0, 7.5, 5.5, fill=TIT['wing'], deg=side * -23.0)
    if mode == 2:
        _ellipse(p, 0.0, -25.0, 14.5, 14.5, fill=TIT['hood'], stroke=DARK, sw=1.3)
    head = _ellipse_path(0.0, -25.0, 11.5, 11.5)
    _path(p, head, fill=TIT['head'])
    p.save()
    p.setClipPath(head)
    _ellipse(p, -10.2, -23.0, 2.9, 5.2, fill='#f2f1ea', deg=11.5)
    _ellipse(p, 10.2, -23.0, 2.9, 5.2, fill='#f2f1ea', deg=-11.5)
    _ellipse(p, 0.0, -32.0, 9.0, 5.5, fill='#484a5c', fa=140)
    p.restore()
    _brush(p, None)
    _stroke(p, DARK, 1.4)
    p.drawPath(head)
    _back_outfit(p, mode, cold)
    p.restore()


# ----------------------------------------------------------------- actor
class TitActor:
    """State machine for the tiny great tit: hops, short flights and grab/throw."""
    def __init__(self, world):
        self.world = world
        self.window = None
        self.mode = -1
        self.cold = False
        self.hot = False
        self.calm = False
        self.paused = False
        self.t = 0.0
        self.blink = 0.0
        self.next_blink = random.uniform(1.6, 3.8)
        self.parts = []
        self.notice = None
        self.hit_cd = 1.0
        self.rot = 0.0
        self.rot_v = 0.0
        self.rot_from = 0.0
        self.lying = 0.0
        self.wake_from = 0.0
        self.toss_v = [0.0, 0.0]
        self.tx = 0.0
        self.ty = 0.0
        self.st = 0.0
        self.hx = 0.0
        self.hy = 0.0
        self.held_t = 0.0
        self.wig = 0.0
        self.grab_origin = None
        self.drag_t = 0.0
        self.drag_dist = 0.0
        self.cur_v = [0.0, 0.0]
        self._last_move = None
        self._last_move_t = 0.0
        self.state = 'perch'
        self.surf = None
        self.bx = 0.0
        self.by = 0.0
        self.facing = -1
        self.sub = 'idle'
        self.sub_dur = 1.2
        self.sub_t = 1.2
        self.pending_hops = 0
        self.pending_ready = False
        self.hop_from = 0.0
        self.hop_to = 0.0
        self.hop_t = 0.0
        self.hop_dur = 0.26
        self.hop_h = 6.0
        self.fly = None
        self.fly_cd = random.uniform(2.5, 5.0)
        self.land_t = 0.0
        self.jump = 0.0
        self.reset_to_ground()

    def reset_to_ground(self):
        """Place the bird on the snow at the ground spawn point (used on first show)."""
        self.state = 'perch'
        self.surf = None
        self.bx, self.by = self.world.ground_spawn()
        top = self.world.ground_top(self.bx, (self.bx, self.by))
        if top is not None:
            self.by = top
        self.facing = -1
        self.sub = 'idle'
        self.sub_dur = 1.4
        self.sub_t = 1.4
        self.pending_hops = 0
        self.pending_ready = False
        self.hop_from = self.bx
        self.hop_to = self.bx
        self.fly = None
        self.fly_cd = random.uniform(2.5, 5.0)
        self.land_t = 0.0
        self.jump = 0.0
        self.rot = 0.0
        self.rot_v = 0.0
        self.blink = 0.0
        self.hit_cd = 1.0
        self.toss_v = [0.0, 0.0]
        self.parts = []
        self.notice = None
        self.t = 0.0

    def set_env(self, mode, cold=False, hot=False, calm=False, paused=False):
        self.mode = int(mode)
        self.cold = bool(cold)
        self.hot = bool(hot)
        self.calm = bool(calm)
        self.paused = bool(paused)

    def say(self, text, seconds=7.0):
        """Compact notice bubble above the bird (used for weather announcements)."""
        self.notice = {'text': str(text), 't': 0.0, 'life': max(1.0, float(seconds))}

    def bird_center(self):
        if self.state == 'fly' and self.fly is not None:
            return self.fly['x'], self.fly['y'] - 50.0 * TIT_SIDE
        if self.state in ('tossed', 'stunned', 'wake'):
            return self.tx, self.ty
        if self.state == 'held':
            return self.hx, self.hy
        return self.bx + 3.0 * TIT_SIDE * self.facing, self.by - 50.0 * TIT_SIDE

    # ------------------------------------------------------------- update loop
    def update(self, dt):
        dt = clamp(dt, 0.0, 0.05)
        self.t += dt
        self.next_blink -= dt
        if self.next_blink <= 0.0:
            self.blink = 0.14
            self.next_blink = random.uniform(1.8, 4.4)
        if self.blink > 0.0:
            self.blink = max(0.0, self.blink - dt)
        if self.land_t > 0.0:
            self.land_t = max(0.0, self.land_t - dt)
        if self.hit_cd > 0.0:
            self.hit_cd = max(0.0, self.hit_cd - dt)
        if self.notice is not None:
            self.notice['t'] += dt
            if self.notice['t'] >= self.notice['life']:
                self.notice = None
        self._update_parts(dt)
        if self.state == 'held':
            self._update_held(dt)
        elif self.state == 'tossed':
            self._update_tossed(dt)
        elif self.state == 'stunned':
            self.st += dt
            ks = ease(clamp(self.st / 0.16, 0.0, 1.0))
            self.rot = lerp(self.rot_from, self.lying, ks)
            if self.st > 1.4:
                self.state = 'wake'
                self.st = 0.0
                self.wake_from = self.rot
        elif self.state == 'wake':
            self.st += dt
            k = ease(clamp(self.st / 0.55, 0.0, 1.0))
            self.rot = lerp(self.wake_from, 0.0, k)
            if self.st >= 0.55:
                self.rot = 0.0
                self.state = 'perch'
                self.jump = 0.0
                self.blink = 0.0
                rect = self.world.screen_rect(self.bx, self.by)
                mid_x = rect.center().x() if rect is not None else self.bx
                self.facing = -1 if self.bx > mid_x else 1
                self._set_sub('idle', 0.7)
                self.hit_cd = 0.8
        elif self.state == 'fly':
            self._update_fly(dt)
        else:
            self._update_perch(dt)
        if self.state == 'perch' and self.hit_cd <= 0.0:
            cx, cy = self.bird_center()
            dirn = self.world.ball_hit_at(cx, cy, HIT_RADIUS)
            if dirn:
                self.hit_bird(dirn)

    # ----------------------------------------------------------------- perched
    def _surface_y(self, key, gx):
        if key is None:
            return self.world.ground_top(gx, (gx, self.by))
        return self.world.perch_top(key, gx, (gx, self.by))

    def _set_sub(self, name, dur):
        self.sub = name
        self.sub_dur = dur
        self.sub_t = dur
        self.jump = 0.0
        self.pending_ready = False

    def _choose_action(self):
        if self.state != 'perch':
            return
        r = random.random()
        if self.calm or self.paused:
            if r < 0.36:
                self._set_sub('peck', 0.9)
            elif r < 0.60:
                self._set_sub('preen', 1.0)
            elif r < 0.74:
                self._set_sub('chirp', 0.8)
            else:
                self._set_sub('idle', random.uniform(2.2, 4.2))
            return
        if r < 0.42:
            self.pending_hops = random.randint(2, 4)
            self.pending_ready = True
            self.sub = 'idle'
            self.sub_t = self.sub_dur = 0.22
        elif r < 0.55:
            self._set_sub('peck', 0.9)
        elif r < 0.67:
            self._set_sub('preen', 1.0)
        elif r < 0.76:
            self._set_sub('chirp', 0.8)
        elif r < 0.90 and self.fly_cd <= 0.0:
            if not self._fly_somewhere():
                self._set_sub('idle', random.uniform(0.9, 2.0))
        else:
            self._set_sub('idle', random.uniform(0.9, 2.0))

    def _start_hop(self):
        if self.state != 'perch':
            return
        if self.surf is None:
            rect = self.world.screen_rect(self.bx, self.by)
            if rect is None:
                left, right = self.bx - 200.0, self.bx + 200.0
            else:
                left = rect.left() + 48.0
                right = rect.right() - 48.0
        else:
            info = self.world.perch_info(self.surf, (self.bx, self.by))
            if info is None:
                self._leave_vanished_window()
                return
            left = info['x'] + 14.0
            right = info['x'] + max(14.0, info['w'] - 14.0)
        dirn = self.facing if random.random() < 0.72 else -self.facing
        step = random.uniform(10.0, 16.0)
        if self.bx + dirn * step < left:
            dirn = 1
        if self.bx + dirn * step > right:
            dirn = -1
        target = clamp(self.bx + dirn * step, left, max(left, right))
        if abs(target - self.bx) < 1.5:
            dirn = -dirn
            target = clamp(self.bx + dirn * step, left, max(left, right))
            if abs(target - self.bx) < 1.5:
                self._set_sub('idle', random.uniform(0.8, 1.8))
                return
        self.facing = dirn
        self.hop_from = self.bx
        self.hop_to = target
        self.hop_t = 0.0
        self.hop_dur = 0.26
        self.hop_h = random.uniform(5.0, 7.5)
        self.sub = 'hop'
        self.sub_dur = self.sub_t = 0.26
        self.pending_ready = False

    def _fly_somewhere(self):
        if self.state != 'perch':
            return False
        ref = (self.bx, self.by)
        choices = []
        windows = [q for q in self.world.perches(ref) if q.get('key') != self.surf]
        if windows:
            info = random.choice(windows)
            x, w = info['x'], info['w']
            if w >= 36.0:
                tx = clamp(x + random.uniform(0.22, 0.78) * w, x + 14.0, x + w - 14.0)
                ty = self.world.perch_top(info['key'], tx, ref)
                if ty is None:
                    ty = info['y']
                choices.append((tx, ty, info['key'], 0.56 * float(info.get('weight', 1.0))))
        rect = self.world.screen_rect(self.bx, self.by)
        if self.surf is not None and rect is not None:
            tx = random.uniform(rect.left() + 56.0, rect.right() - 56.0)
            ty = self.world.ground_top(tx, ref)
            if ty is not None:
                choices.append((tx, ty, None, 0.44))
        if not choices:
            return False
        if len(choices) == 1:
            tx, ty, key, _ = choices[0]
        else:
            r = random.random()
            total = 0.0
            pick = choices[-1]
            for ch in choices:
                total += ch[3]
                if r <= total:
                    pick = ch
                    break
            tx, ty, key, _ = pick
        return self.start_flight(tx, ty, key)

    def _leave_vanished_window(self):
        rect = self.world.screen_rect(self.bx, self.by)
        ex = self.bx
        if rect is not None:
            ex = clamp(self.bx, rect.left() + 48.0, rect.right() - 48.0)
        ty = self.world.ground_top(ex, (ex, self.by))
        if ty is not None and self.start_flight(ex, ty, None):
            return
        c = self.bird_center()
        self.state = 'tossed'
        self.st = 0.0
        self.fly = None
        self.surf = None
        self.tx, self.ty = c
        self.toss_v = [0.0, 0.0]
        self.rot = 0.0
        self.rot_from = 0.0
        self.rot_v = 2.0

    def _update_perch(self, dt):
        if self.surf is not None:
            info = self.world.perch_info(self.surf, (self.bx, self.by))
            if info is None:
                self._leave_vanished_window()
                return
            self.bx = clamp(self.bx, info['x'] + 14.0, info['x'] + max(14.0, info['w'] - 14.0))
            top = self.world.perch_top(self.surf, self.bx, (self.bx, self.by))
            if top is None:
                self._leave_vanished_window()
                return
            self.by = top
        else:
            top = self.world.ground_top(self.bx, (self.bx, self.by))
            if top is not None:
                self.by = top
        self.fly_cd = max(0.0, self.fly_cd - dt)
        if self.sub == 'hop':
            self.hop_t += dt
            p = clamp(self.hop_t / self.hop_dur, 0.0, 1.0)
            self.bx = lerp(self.hop_from, self.hop_to, p)
            top = self._surface_y(self.surf, self.bx)
            if top is not None:
                self.by = top - math.sin(math.pi * p) * self.hop_h
            if p >= 1.0:
                if top is not None:
                    self.by = top
                self.world.add_print(self.bx, self.by)
                self.sub = 'idle'
                if self.pending_hops > 0:
                    self.sub_dur = self.sub_t = 0.09
                    self.pending_ready = True
                else:
                    self.sub_dur = self.sub_t = random.uniform(0.9, 2.0)
                    self.pending_ready = False
            return
        self.sub_t -= dt
        if self.sub_t <= 0.0:
            if self.pending_ready and self.pending_hops > 0:
                self.pending_ready = False
                self.pending_hops -= 1
                self._start_hop()
                return
            self._choose_action()

    # ------------------------------------------------------------------ flying
    def start_flight(self, tx, ty, key):
        if self.state != 'perch':
            return False
        dist = math.hypot(tx - self.bx, ty - self.by)
        if dist < 24.0 and key == self.surf:
            return False
        self.fly = {'sx': self.bx, 'sy': self.by, 'tx': tx, 'ty': ty, 'x': self.bx, 'y': self.by,
                    't': 0.0, 'dur': clamp(dist / 260.0, 0.55, 1.45),
                    'arc': clamp(dist * 0.07, 14.0, 46.0), 'key': key,
                    'phase': random.uniform(0.0, 4.0)}
        self.state = 'fly'
        self.surf = None
        self.facing = 1 if tx >= self.bx else -1
        self.sub = 'idle'
        self.sub_t = 0.0
        self.pending_hops = 0
        self.pending_ready = False
        self.fly_cd = random.uniform(4.5, 9.0)
        return True

    def _update_fly(self, dt):
        f = self.fly
        if f is None:
            self.state = 'perch'
            return
        f['t'] += dt
        f['phase'] += dt * 27.0
        k = clamp(f['t'] / f['dur'], 0.0, 1.0)
        ke = ease(k)
        f['x'] = lerp(f['sx'], f['tx'], ke)
        f['y'] = lerp(f['sy'], f['ty'], ke) - math.sin(math.pi * k) * f['arc']
        if k >= 1.0:
            self._arrive()

    def _arrive(self):
        f = self.fly
        self.fly = None
        if f is None:
            return
        key = f['key']
        self.state = 'perch'
        self.surf = key
        self.bx, self.by = f['tx'], f['ty']
        if key is None:
            top = self.world.ground_top(self.bx, (self.bx, self.by))
            if top is not None:
                self.by = top
            self.world.add_print(self.bx, self.by)
        else:
            info = self.world.perch_info(key, (self.bx, self.by))
            if info is None:
                self.surf = None
                top = self.world.ground_top(self.bx, (self.bx, self.by))
                if top is not None:
                    self.by = top
                self.world.add_print(self.bx, self.by)
            else:
                self.bx = clamp(self.bx, info['x'] + 14.0, info['x'] + max(14.0, info['w'] - 14.0))
                top = self.world.perch_top(key, self.bx, (self.bx, self.by))
                self.by = top if top is not None else info['y']
                self.world.add_print(self.bx, self.by)
        rect = self.world.screen_rect(self.bx, self.by)
        mid_x = rect.center().x() if rect is not None else self.bx
        self.facing = -1 if self.bx > mid_x else 1
        self.land_t = 0.18
        self._set_sub('idle', random.uniform(0.7, 1.5))

    # ------------------------------------------------------- grabbed and tossed
    def grab(self, cx, cy):
        if self.state != 'perch':
            return False
        c = self.bird_center()
        self.grab_origin = {'bx': self.bx, 'by': self.by, 'surf': self.surf,
                            'facing': self.facing, 'sub': self.sub, 'sub_dur': self.sub_dur,
                            'sub_t': self.sub_t, 'pending_hops': self.pending_hops,
                            'pending_ready': self.pending_ready, 'fly_cd': self.fly_cd}
        self.state = 'held'
        self.held_t = 0.0
        self.wig = 0.0
        self.drag_t = 0.0
        self.drag_dist = 0.0
        self.hx, self.hy = c
        self.cur_v = [0.0, 0.0]
        self._last_move = (cx, cy)
        self._last_move_t = time.monotonic()
        self.jump = 0.0
        self.fly = None
        self.sub = 'idle'
        self.sub_t = 0.0
        self.pending_hops = 0
        self.pending_ready = False
        self.rot = 0.0
        if self.world.on_grab is not None:
            self.world.on_grab()
        return True

    def move_held(self, gx, gy):
        if self.state != 'held':
            return
        now = time.monotonic()
        if self._last_move is not None:
            dx = gx - self._last_move[0]
            dy = gy - self._last_move[1]
            dtm = max(0.008, now - self._last_move_t)
            self.drag_dist += math.hypot(dx, dy)
            self.cur_v[0] = lerp(self.cur_v[0], dx / dtm, 0.35)
            self.cur_v[1] = lerp(self.cur_v[1], dy / dtm, 0.35)
        self._last_move = (gx, gy)
        self._last_move_t = now

    def _update_held(self, dt):
        self.held_t += dt
        self.drag_t += dt
        self.wig = clamp((self.held_t - 1.0) / 1.4, 0.0, 1.0)
        cx, cy = self.world.cursor()
        k = min(1.0, dt * 20.0)
        self.hx += (cx - self.hx) * k
        self.hy += (cy - 6.0 - self.hy) * k
        decay = math.exp(-dt * 6.0)
        self.cur_v[0] *= decay
        self.cur_v[1] *= decay

    def release_held(self):
        if self.state != 'held':
            return False
        g = self.grab_origin or {}
        if self.drag_t < 0.24 and self.drag_dist < 8.0:
            self.state = 'perch'
            self.bx = g.get('bx', self.hx)
            self.by = g.get('by', self.hy)
            self.surf = g.get('surf', None)
            self.facing = g.get('facing', self.facing)
            self.pending_hops = g.get('pending_hops', 0)
            self.pending_ready = False
            self.fly_cd = g.get('fly_cd', 1.0)
            self.rot = 0.0
            self.jump = 0.0
            self._set_sub('chirp', 0.85)
            if self.world.on_click is not None:
                self.world.on_click()
            return False
        vx = clamp(self.cur_v[0] * 0.85, -1500.0, 1500.0)
        vy = clamp(self.cur_v[1] * 0.85, -1300.0, 800.0) - 60.0
        self.state = 'tossed'
        self.st = 0.0
        self.tx, self.ty = self.hx, self.hy
        self.toss_v = [vx, vy]
        self.rot = 0.0
        self.rot_from = 0.0
        self.rot_v = clamp(vx * 0.004, -6.0, 6.0)
        if abs(self.rot_v) < 0.1:
            self.rot_v = 2.4 if random.random() < 0.5 else -2.4
        self.facing = 1 if vx >= 0 else -1
        self.fly = None
        self.surf = None
        return True

    def hit_bird(self, dirn):
        if self.state != 'perch':
            return False
        c = self.bird_center()
        self.state = 'tossed'
        self.st = 0.0
        self.fly = None
        self.surf = None
        self.jump = 0.0
        self.sub = 'idle'
        self.sub_t = 0.0
        self.pending_hops = 0
        self.pending_ready = False
        self.tx, self.ty = c
        self.rot = 0.0
        self.rot_from = 0.0
        self.rot_v = 3.6 * dirn
        self.toss_v = [220.0 * dirn, -280.0]
        self.facing = dirn
        self.burst(c[0], c[1], 8, 150.0, False)
        if self.world.on_knocked is not None:
            self.world.on_knocked()
        return True

    def _update_tossed(self, dt):
        self.st += dt
        self.toss_v[1] += GRAV_TOSS * dt
        prev_y = self.ty
        nx = self.tx + self.toss_v[0] * dt
        ny = self.ty + self.toss_v[1] * dt
        rect = self.world.screen_rect(self.tx, self.ty)
        if rect is not None:
            left = rect.left() + 26.0
            right = rect.right() - 26.0
            top = rect.top() + 30.0
            if nx < left:
                nx = left
                self.toss_v[0] = abs(self.toss_v[0]) * 0.6
            if nx > right:
                nx = right
                self.toss_v[0] = -abs(self.toss_v[0]) * 0.6
            if ny < top:
                ny = top
                self.toss_v[1] = abs(self.toss_v[1]) * 0.4
        self.tx, self.ty = nx, ny
        self.rot += self.rot_v * dt
        if self.toss_v[1] > 0.0:
            hit = self.world.support_line(nx, prev_y, ny, TOSS_RADIUS, (nx, ny))
            if hit is not None:
                line, key = hit
                self.ty = line - TOSS_RADIUS
                if abs(self.toss_v[1]) > 240.0:
                    self.toss_v[1] = -abs(self.toss_v[1]) * 0.42
                    self.toss_v[0] *= 0.55
                    self.rot_v *= 0.5
                    self.burst(self.tx, line, 5, 90.0, True)
                    self.world.add_print(self.tx, line)
                else:
                    self._land_stunned(line, key)

    def _land_stunned(self, line, key):
        self.state = 'stunned'
        self.st = 0.0
        self.bx = self.tx
        self.by = line
        self.surf = key
        self.rot_from = self.rot
        self.lying = (1.0 if self.rot_v >= 0 else -1.0) * 1.42
        self.toss_v = [0.0, 0.0]
        self.rot_v = 0.0
        self.world.add_print(self.bx, self.by)
        self.burst(self.bx, line, 6, 110.0, True)
        self.wig = 0.0

    # --------------------------------------------------------------- particles
    def burst(self, gx, gy, n, sp, snow):
        c = self.bird_center()
        ox, oy = gx - c[0], gy - c[1]
        for _ in range(n):
            ang = random.uniform(0.0, math.tau)
            v = random.uniform(0.25, 1.0) * sp
            self.parts.append({'x': ox, 'y': oy, 'vx': math.cos(ang) * v,
                               'vy': math.sin(ang) * v - (50.0 if snow else 15.0),
                               'life': random.uniform(0.3, 0.6), 'max': 0.6,
                               'r': random.uniform(0.6, 1.6),
                               'col': '#ffffff' if random.random() < 0.75 else '#cfe6f8',
                               'grav': 320.0 if snow else 500.0})

    def _update_parts(self, dt):
        for q in self.parts:
            q['vy'] += q['grav'] * dt
            q['x'] += q['vx'] * dt
            q['y'] += q['vy'] * dt
            q['life'] -= dt
        self.parts = [q for q in self.parts if q['life'] > 0.0]


# --------------------------------------------------------------- painting
def _side_pose(a):
    """Pose and draw options for the side-on states."""
    t = a.t
    st = a.state
    opts = {'mode': a.mode, 'cold': a.cold, 'blink': a.blink > 0.0, 'bob': 0.0,
            'wing_open': 0.0, 'lean': 0.0, 'head_dx': 0.0, 'head_dy': 0.0,
            'tail_rot': 0.0, 'chirp': False,
            'wind': math.sin(t * 1.7) * 2.6 + (2.5 if a.mode in RAIN_MODES else 0.0)
                    + (1.2 if a.mode == 7 else 0.0)}
    rot = 0.0
    if st == 'perch':
        p_sub = clamp(1.0 - a.sub_t / a.sub_dur, 0.0, 1.0) if a.sub_dur > 0 else 0.0
        opts['bob'] = math.sin(t * 2.1) * 0.55
        if a.sub == 'hop':
            opts['tail_rot'] = -0.18
            opts['lean'] = 0.05
            opts['wing_open'] = 0.14
            opts['bob'] = 0.5
        elif a.sub == 'peck':
            k = abs(math.sin(p_sub * math.pi * 3.0))
            opts['head_dy'] = k * 7.0
            opts['head_dx'] = k * 2.5
            opts['lean'] = k * 0.05
            opts['tail_rot'] = k * 0.16
        elif a.sub == 'preen':
            k = abs(math.sin(p_sub * math.pi * 2.0))
            opts['wing_open'] = k * 0.68
            opts['head_dy'] = 2.0 + k * 2.2
            opts['head_dx'] = -k * 2.0
            opts['lean'] = -k * 0.03
        elif a.sub == 'chirp':
            k = abs(math.sin(p_sub * math.pi * 2.0))
            opts['chirp'] = p_sub < 0.8
            opts['head_dy'] = -k * 2.4
            opts['tail_rot'] = -0.1
            opts['bob'] = max(0.0, math.sin(p_sub * math.pi * 2.0)) * 1.5
        if a.land_t > 0.0:
            opts['bob'] += (a.land_t / 0.18) * 1.5
    elif st == 'held':
        rot = math.sin(t * 6.5) * (0.07 + 0.1 * a.wig) + clamp(a.cur_v[0] * 0.00022, -0.35, 0.35)
        opts['wing_open'] = 0.35 + 0.4 * abs(math.sin(t * 10.0)) * (0.45 + 0.55 * abs(math.sin(t * 2.6)))
        opts['tail_rot'] = 0.12 + 0.1 * math.sin(t * 8.0)
        opts['lean'] = 0.04
    elif st in ('tossed', 'stunned', 'wake'):
        rot = a.rot
        if st == 'tossed':
            opts['wing_open'] = 0.35 + 0.4 * abs(math.sin(t * 16.0))
            opts['chirp'] = a.st < 0.35
        elif st == 'wake':
            opts['wing_open'] = 0.15 + 0.2 * abs(math.sin(t * 9.0))
        opts['tail_rot'] = 0.1
        opts['lean'] = 0.03
    return rot, opts


def paint_actor(p, a, w, h):
    """Paint the actor into a transparent window of size w x h."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    cx, cy = w / 2.0, h - 32.0
    st = a.state
    S = TIT_SIDE
    if st == 'fly' and a.fly is not None:
        f = a.fly
        glide = (f['t'] / f['dur']) > 0.72 if f['dur'] > 0 else False
        p.save()
        p.translate(cx, cy)
        dirn = 1 if f['tx'] >= f['sx'] else -1
        p.rotate(math.degrees(dirn * 0.08 * math.sin(math.pi * clamp(f['t'] / f['dur'], 0.0, 1.0))))
        p.scale(S, S)
        draw_tit_back(p, f['phase'], glide, {'mode': a.mode, 'cold': a.cold})
        p.restore()
    else:
        rot, opts = _side_pose(a)
        if st == 'perch':
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(30, 55, 90, 48))
            p.drawEllipse(QPointF(cx, cy + SIDE_DROP + 0.6), 11.0, 2.0)
        p.save()
        p.translate(cx, cy)
        if rot:
            p.rotate(math.degrees(rot))
        p.translate(0.0, SIDE_DROP - a.jump)
        p.scale(S * a.facing, S)
        draw_tit_side(p, opts)
        p.restore()
        if st == 'stunned' or (st == 'wake' and a.st < 0.22):
            for i in range(3):
                ang = a.t * 3.6 + i * 2.094
                _star4(p, cx + math.cos(ang) * 9.0, cy - 15.0 + math.sin(ang) * 3.0,
                       2.1, '#ffe27a', 235)
    for q in a.parts:
        alpha = clamp(q['life'] / 0.45, 0.0, 1.0)
        p.setPen(Qt.NoPen)
        p.setBrush(_col(q['col'], 255.0 * alpha))
        p.drawEllipse(QPointF(cx + q['x'], cy + q['y']), q['r'], q['r'])
    p.restore()


def render_actor(a, w=TIT_W, h=TIT_H):
    """Offscreen render of the current actor pose (used by tests and previews)."""
    img = QPixmap(int(w), int(h))
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    paint_actor(p, a, w, h)
    p.end()
    return img


class TitWindow(QWidget):
    """Small always-on-top follow window: draws the bird and handles click and grab."""
    def __init__(self, actor, parent=None):
        super().__init__(parent, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool |
                         Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.actor = actor
        actor.window = self
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setFixedSize(TIT_W, TIT_H)
        self.setCursor(Qt.PointingHandCursor)
        self._grabbed = False
        self._mask_key = None
        self._last_tick = time.monotonic()
        self.follow(force_mask=True)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)

    def _tick(self):
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now
        if not self.isVisible():
            return
        self.actor.update(dt)
        self.follow()

    def showEvent(self, event):
        self._last_tick = time.monotonic()
        super().showEvent(event)

    def anchor_rect(self):
        """Global rect around the bird, used to place Pip's Perch next to him."""
        cx, cy = self.actor.bird_center()
        return QRect(int(cx - 20), int(cy - 26), 40, 44)

    def follow(self, force_mask=False):
        cx, cy = self.actor.bird_center()
        self.move(int(round(cx - TIT_W / 2.0)), int(round(cy - ANCHOR_Y)))
        self._sync_mask(force_mask)
        self.update()

    def _notice_font(self):
        font = QFont('Segoe UI')
        font.setPixelSize(11)
        font.setBold(True)
        return font

    def _notice_box(self):
        n = self.actor.notice
        if not n:
            return None
        alpha = min(1.0, n['t'] / 0.14, max(0.0, (n['life'] - n['t']) / 0.35))
        if alpha <= 0.01:
            return None
        font = self._notice_font()
        fm = QFontMetrics(font)
        txt = fm.elidedText(n['text'], Qt.ElideRight, TIT_W - 26)
        tw = fm.horizontalAdvance(txt) + 18.0
        box = QRectF((TIT_W - tw) / 2.0, 4.0, tw, 22.0)
        return box, txt, alpha, font

    def _mask_kind(self):
        a = self.actor
        if a.state == 'fly':
            return 'fly'
        if a.state in ('held', 'tossed', 'stunned', 'wake'):
            return 'loose'
        return 'side'

    def _sync_mask(self, force=False):
        nb = self._notice_box()
        key = (self._mask_kind(), nb[1] if nb is not None else None,
               int(round(nb[0].width())) if nb is not None else 0)
        if not force and key == self._mask_key:
            return
        self._mask_key = key
        kind = key[0]
        cx, cy = TIT_W // 2, ANCHOR_Y
        if kind == 'fly':
            region = QRegion(cx - 31, cy - 25, 62, 50, QRegion.Ellipse)
        elif kind == 'loose':
            region = QRegion(cx - 27, cy - 27, 54, 54, QRegion.Ellipse)
        else:
            region = QRegion(cx - 22, cy - 28, 44, 52, QRegion.Ellipse)
            region += QRegion(cx - 15, cy - 31, 30, 16)
        if nb is not None:
            b = nb[0].adjusted(-2.0, -1.0, 2.0, 1.0).toAlignedRect()
            region += QRegion(b)
        self.setMask(region)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.Antialiasing, True)
        paint_actor(p, self.actor, self.width(), self.height())
        nb = self._notice_box()
        if nb is not None:
            box, txt, alpha, font = nb
            p.save()
            p.setOpacity(alpha)
            p.setPen(QPen(_col('#82aadc', 170), 1.1))
            p.setBrush(QColor(16, 28, 46, 238))
            p.drawRoundedRect(box, 8.0, 8.0)
            p.setFont(font)
            p.setPen(QColor('#eef5ff'))
            p.drawText(box, int(Qt.AlignCenter), txt)
            p.restore()
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.actor.state == 'perch':
            # The transparent margins and speech bubble are not menu buttons.
            pt = event.position().toPoint()
            image = render_actor(self.actor).toImage()
            if not image.rect().contains(pt) or image.pixelColor(pt).alpha() < 64:
                event.ignore()
                return
            g = event.globalPosition()
            if self.actor.grab(g.x(), g.y()):
                self._grabbed = True
                self.setCursor(Qt.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event):
        if self._grabbed:
            g = event.globalPosition()
            self.actor.move_held(g.x(), g.y())
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._grabbed and event.button() == Qt.LeftButton:
            self._grabbed = False
            self.setCursor(Qt.PointingHandCursor)
            self.actor.release_held()
        event.accept()

    def contextMenuEvent(self, event):
        event.accept()
