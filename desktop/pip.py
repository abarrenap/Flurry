"""Pip's Perch: popup control card and avatar for Flurry.

The bird himself is a tiny great tit drawn and animated in tit.py. This file
keeps the avatar used by buttons and dialogs and the PipPanel popup opened
when you click Pip.
"""
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (QColor, QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QGraphicsDropShadowEffect,
                               QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from tit import draw_tit_side

MODES = ['Snow', 'Rain', 'Storm', 'Leaves', 'Petals', 'Fireflies', 'Meteors', 'Mist', 'Clouds', 'Clear']
MODE_GLYPHS = ['\u2744', '\u2602', '\u26a1', '\U0001f342', '\U0001f338', '\u2728',
               '\u2604', '\U0001f32b', '\u2601', '\u2600']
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
RAIN_MODES = (1, 2)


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


PANEL_QSS = """
QFrame#Card {
    background-color: rgba(14, 25, 45, 244);
    border: 1px solid rgba(140, 185, 255, 46);
    border-radius: 20px;
}
QLabel { color: #e6eefb; font-family: "Segoe UI"; font-size: 12px; background: transparent; }
QLabel#Title { color: #ffffff; font-size: 17px; font-weight: 700; }
QLabel#Sub { color: #a9c1dc; font-size: 11.5px; }
QLabel#Section { color: #8fa9c8; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; padding-top: 2px; }
QLabel#Hint { color: #7f97b5; font-size: 10.5px; }
QPushButton { color: #dbe8f8; font-family: "Segoe UI"; font-size: 11.5px; }
QPushButton[role="link"] {
    background: transparent; border: none; color: #8cc4ff; padding: 2px 4px; font-size: 11.5px;
}
QPushButton[role="link"]:hover { color: #ffffff; }
QPushButton[role="close"] {
    background: rgba(255, 255, 255, 20); border: none; border-radius: 13px;
    color: #dce8f7; font-size: 15px; font-weight: 700; padding: 0px; min-width: 26px; max-width: 26px;
    min-height: 26px; max-height: 26px;
}
QPushButton[role="close"]:hover { background: rgba(255, 255, 255, 46); color: #ffffff; }
QPushButton[role="mode"] {
    background: rgba(255, 255, 255, 10); border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 11px; padding: 4px 1px; color: #dbe8f8; font-size: 12px;
}
QPushButton[role="mode"]:hover { background: rgba(255, 255, 255, 26); border-color: rgba(255, 255, 255, 46); }
QPushButton[role="mode"]:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4a8cf0, stop:1 #2a5fc4);
    border: 1px solid #8ebcff; color: #ffffff; font-weight: 600;
}
QPushButton[role="chip"] {
    background: rgba(255, 255, 255, 10); border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 12px; padding: 5px 9px; color: #cfe0f5;
}
QPushButton[role="chip"]:hover { background: rgba(255, 255, 255, 26); }
QPushButton[role="chip"]:checked {
    background: rgba(58, 122, 226, 190); border: 1px solid #8ebcff; color: #ffffff; font-weight: 600;
}
QPushButton[role="act"] {
    background: rgba(255, 255, 255, 12); border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 11px; padding: 7px 8px; color: #e3edfa; font-size: 12px;
}
QPushButton[role="act"]:hover { background: rgba(255, 255, 255, 30); border-color: rgba(255, 255, 255, 46); }
QPushButton[role="danger"] {
    background: rgba(255, 95, 95, 36); border: 1px solid rgba(255, 130, 130, 66);
    border-radius: 11px; padding: 7px; color: #ffd9d9; font-size: 12px; font-weight: 600;
}
QPushButton[role="danger"]:hover { background: rgba(255, 95, 95, 86); color: #ffffff; }
"""


class PipPanel(QWidget):
    """Popup control card opened by clicking Pip. Every Flurry switch is here."""
    def __init__(self, handlers=None, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("Pip's Perch")
        self.handlers = handlers or {}
        self._state = (0, 1, {})
        self.mode_buttons = []
        self.amount_buttons = []
        self.flag_buttons = {}
        self.action_buttons = {}
        self._build()

    def _call(self, name, *args):
        fn = self.handlers.get(name)
        if fn is not None:
            fn(*args)

    def _section(self, text):
        lab = QLabel(text.upper())
        lab.setObjectName('Section')
        return lab

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 16, 16)
        card = QFrame()
        card.setObjectName('Card')
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(34)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 150))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        root = QVBoxLayout(card)
        root.setContentsMargins(18, 12, 18, 12)
        root.setSpacing(7)

        head = QHBoxLayout()
        head.setSpacing(10)
        avatar = QLabel()
        avatar.setFixedSize(46, 46)
        avatar.setPixmap(pip_avatar(46))
        head.addWidget(avatar)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        title = QLabel("Pip's Perch")
        title.setObjectName('Title')
        self.sub = QLabel('Your great tit for all weather.')
        self.sub.setObjectName('Sub')
        self.sub.setWordWrap(True)
        titles.addWidget(title)
        titles.addWidget(self.sub)
        head.addLayout(titles, 1)
        close_btn = QPushButton('\u00d7')
        close_btn.setProperty('role', 'close')
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setToolTip('Close (Esc)')
        close_btn.clicked.connect(self.hide)
        close_btn.setStyleSheet('padding-bottom: 2px;')
        head.addWidget(close_btn, 0, Qt.AlignTop)
        root.addLayout(head)

        links = QHBoxLayout()
        links.setSpacing(4)
        self.city_btn = QPushButton('Set city...')
        self.city_btn.setProperty('role', 'link')
        self.city_btn.setCursor(Qt.PointingHandCursor)
        self.city_btn.clicked.connect(lambda: self._call('set_city'))
        self.refresh_btn = QPushButton('Refresh weather')
        self.refresh_btn.setProperty('role', 'link')
        self.refresh_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_btn.clicked.connect(lambda: self._call('refresh'))
        links.addWidget(self.city_btn)
        links.addStretch(1)
        links.addWidget(self.refresh_btn)
        root.addLayout(links)

        root.addWidget(self._section('Weather'))
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for i, name in enumerate(MODES):
            btn = QPushButton(MODE_GLYPHS[i] + '\n' + name)
            btn.setProperty('role', 'mode')
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(46)
            btn.setToolTip(name + ' weather')
            btn.clicked.connect(lambda checked=False, idx=i: self._mode_clicked(idx))
            self.mode_group.addButton(btn, i)
            self.mode_buttons.append(btn)
            grid.addWidget(btn, i // 5, i % 5)
        root.addLayout(grid)

        amount_row = QHBoxLayout()
        amount_row.setSpacing(6)
        self.amount_group = QButtonGroup(self)
        self.amount_group.setExclusive(True)
        for i, name in enumerate(('Light', 'Cozy', 'Heavy')):
            btn = QPushButton(name)
            btn.setProperty('role', 'chip')
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, idx=i: self._amount_clicked(idx))
            self.amount_group.addButton(btn, i)
            self.amount_buttons.append(btn)
            amount_row.addWidget(btn, 1)
        root.addLayout(amount_row)

        root.addWidget(self._section('Options'))
        opts = QGridLayout()
        opts.setHorizontalSpacing(6)
        opts.setVerticalSpacing(6)
        flag_defs = [('match', 'Match real weather'), ('lights', 'Window lights'),
                     ('behind', 'Flakes behind windows'), ('mascot', 'Pip notices'),
                     ('calm', 'Calm mode'), ('pause', 'Pause Flurry')]
        for idx, (key, label) in enumerate(flag_defs):
            btn = QPushButton(label)
            btn.setProperty('role', 'chip')
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setSizePolicy(btn.sizePolicy().Policy.Expanding, btn.sizePolicy().Policy.Fixed)
            btn.clicked.connect(lambda checked=False, k=key: self._flag_clicked(k, bool(checked)))
            self.flag_buttons[key] = btn
            opts.addWidget(btn, idx // 2, idx % 2)
        root.addLayout(opts)

        root.addWidget(self._section('Flurry'))
        acts = QGridLayout()
        acts.setHorizontalSpacing(6)
        acts.setVerticalSpacing(6)
        act_defs = [('plow', 'Send snowplow'), ('clear', 'Clear drifts'),
                    ('remove', 'Remove balls && snowmen'), ('hide_bird', 'Remove Pip from desktop')]
        for idx, (name, label) in enumerate(act_defs):
            btn = QPushButton(label)
            btn.setProperty('role', 'act')
            btn.setCursor(Qt.PointingHandCursor)
            if name == 'hide_bird':
                btn.setToolTip('Bring Pip back with Pip on Desktop in the tray menu')
                btn.clicked.connect(lambda checked=False: self._call('hide_bird'))
            else:
                btn.clicked.connect(lambda checked=False, n=name: self._call('action', n))
            self.action_buttons[name] = btn
            acts.addWidget(btn, idx // 2, idx % 2)
        root.addLayout(acts)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        gone = QLabel('Drag Pip to grab or throw him.')
        gone.setObjectName('Hint')
        foot.addWidget(gone, 1)
        quit_btn = QPushButton('Quit Flurry')
        quit_btn.setProperty('role', 'danger')
        quit_btn.setCursor(Qt.PointingHandCursor)
        quit_btn.clicked.connect(lambda: self._call('action', 'quit'))
        foot.addWidget(quit_btn)
        root.addSpacing(2)
        root.addLayout(foot)
        self.setStyleSheet(PANEL_QSS)

    def _mode_clicked(self, index):
        mode, amount, flags = self._state
        self._state = (index, amount, dict(flags))
        self._call('set_mode', index)

    def _amount_clicked(self, index):
        mode, amount, flags = self._state
        self._state = (mode, index, dict(flags))
        self._call('set_amount', index)

    def _flag_clicked(self, key, checked):
        mode, amount, flags = self._state
        flags = dict(flags)
        flags[key] = checked
        self._state = (mode, amount, flags)
        self._call('set_flag', key, checked)

    def set_state(self, mode, amount, flags, status_line='', city_label=''):
        mode = int(mode)
        amount = int(amount)
        flags = dict(flags)
        self._state = (mode, amount, flags)
        for i, btn in enumerate(self.mode_buttons):
            btn.setChecked(i == mode)
        for i, btn in enumerate(self.amount_buttons):
            btn.setChecked(i == amount)
        for key, btn in self.flag_buttons.items():
            btn.setChecked(bool(flags.get(key)))
        self.sub.setText(status_line or 'Your great tit for all weather.')
        self.city_btn.setText(('City: ' + city_label + '  \u270e') if city_label else 'Set city...')

    def show_for(self, anchor):
        self.adjustSize()
        w, h = self.width(), self.height()
        rect = anchor.anchor_rect() if hasattr(anchor, 'anchor_rect') else anchor.geometry()
        screen = QApplication.screenAt(rect.center()) or QApplication.primaryScreen()
        x = rect.x() + (rect.width() - w) // 2
        y = rect.y() - h + 14
        if screen is not None:
            area = screen.availableGeometry()
            min_x, max_x = area.left() + 8, area.right() - w - 8
            min_y, max_y = area.top() + 8, area.bottom() - h - 8
            if y < min_y:
                left_x = rect.x() - w + 8
                right_x = rect.x() + rect.width() - 8
                if left_x >= min_x:
                    x = left_x
                elif right_x <= max_x:
                    x = right_x
                y = rect.y() + rect.height() - h
            x = max(min_x, min(max_x, x)) if max_x >= min_x else area.left() + 8
            y = max(min_y, min(max_y, y)) if max_y >= min_y else area.top() + 8
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._call('closed')
