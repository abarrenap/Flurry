"""Pip the great tit: avatar and weather announcements for Flurry.

The bird himself is a tiny great tit drawn and animated in tit.py. This file
keeps the round avatar shown by dialogs and the short lines Pip says when the
weather changes.
"""
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from tit import draw_tit_side

MODE_LINES = {
    0: "Snow! Time for my red beanie and scarf.",
    1: "Rain! My yellow hood is on.",
    2: "Storm! Hood up and holding tight.",
    3: "Leaves are falling. Cozy scarf weather.",
    4: "Petals everywhere! Spring is here.",
    5: "Fireflies! A warm summer night.",
    6: "Meteor shower! Make a wish.",
    7: "Foggy... I can barely see the path.",
    8: "Cloudy and calm. Lovely.",
    9: "Clear skies! Sunglasses on.",
}
def pip_avatar(size=48):
    """Small round portrait of Pip for buttons, dialogs and headers."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(size / 64.0, size / 64.0)
    g = QRadialGradient(QPointF(24, 18), 48)
    g.setColorAt(0.0, QColor('#eaf6ff'))
    g.setColorAt(0.65, QColor('#b7d9f3'))
    g.setColorAt(1.0, QColor('#7fb2dc'))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(32, 32), 30.5, 30.5)
    p.setPen(QPen(QColor('#4f86b8'), 1.6))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(32, 32), 30.5, 30.5)
    clip = QPainterPath()
    clip.addEllipse(QPointF(32, 32), 30.0, 30.0)
    p.save()
    p.setClipPath(clip)
    p.translate(25.0, 53.0)
    p.scale(0.36, 0.36)
    draw_tit_side(p, {'mode': -1})
    p.restore()
    p.end()
    return pix
