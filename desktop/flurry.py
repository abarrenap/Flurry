"""Flurry desktop overlay for macOS, Windows and X11. Coordinates are local to a screen."""
import math
import random
import sys
import os
import time
import traceback
import tempfile
import json
from pathlib import Path
from dataclasses import dataclass, field
from PySide6.QtCore import Qt, QPoint, QPointF, QRect, QRectF, QTimer, QSettings, QLockFile, QSize
from PySide6.QtGui import (QColor, QPainter, QIcon, QPixmap, QRegion, QPen, QBrush, QImage,
                            QCursor, QRadialGradient, QLinearGradient, QPolygonF,
                            QPainterPath)
from PySide6.QtWidgets import (QApplication, QWidget, QSystemTrayIcon, QMenu, QMessageBox, QWidgetAction,
                                QPushButton, QLabel, QButtonGroup, QDialog, QLineEdit,
                                QListWidget, QVBoxLayout, QHBoxLayout)
from windows import frames, monitors
from weather import (WeatherService, outlook_from_open_meteo, parse_place, parse_places,
                     place_text, forecast_url, geocode_url, REFRESH_MS, RETRY_MS)
from pip_avatar import pip_avatar, MODE_LINES
from tit import TitActor, TitWindow

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent))
MODES = ['Snow','Rain','Storm','Leaves','Petals','Fireflies','Meteors','Mist','Clouds','Clear']
AMOUNT_FACTOR = (0.45, 1.0, 2.4)
# One profile per mode: where its particles live, how dense they are and the
# hard cap for big screens. Adornos (rain, leaves, fog...) never share flakes.
WEATHER = {
    0: {'group': 'snow', 'density': 1/4100, 'cap': 900},
    1: {'group': 'rain', 'density': 1/7200, 'cap': 640},
    2: {'group': 'storm', 'density': 1/5000, 'cap': 720},
    3: {'group': 'leaves', 'density': 1/10250, 'cap': 260},
    4: {'group': 'petals', 'density': 1/8200, 'cap': 320},
    5: {'group': 'fireflies', 'density': 1/13670, 'cap': 200},
    6: {'group': 'meteors', 'density': 1/68330, 'cap': 44},
    7: {'group': 'fog', 'density': 1/68330, 'cap': 34},
    8: {'group': 'fog', 'density': 1/102680, 'cap': 28},
    9: {'group': 'none', 'density': 0.0, 'cap': 0},
}
RAIN_LAYERS = (
    {'speed': 9.5, 'len': (10, 16), 'width': 5.0, 'alpha': 105, 'wind': 0.72, 'splash': 0.0, 'line': 1.3},
    {'speed': 14.5, 'len': (19, 27), 'width': 6.5, 'alpha': 160, 'wind': 0.88, 'splash': 0.40, 'line': 1.7},
    {'speed': 20.0, 'len': (32, 44), 'width': 8.0, 'alpha': 220, 'wind': 1.0, 'splash': 0.78, 'line': 2.2},
)
RAIN_SHARE = (0.48, 0.33, 0.19)
STORM_SHARE = (0.30, 0.38, 0.32)
STORM_SPEED = 1.22
LEAF_TONES = ('#e78a2e', '#d95d2b', '#f2b33d', '#c14d2a', '#a8421f')
PETAL_TONES = ('#ffb3d1', '#ffd6e8', '#ff9ec4', '#fff0f6')
rand = random.uniform
TEST = '--test' in sys.argv
FLAGS = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool |
         Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
MAX_PILE = 24.0
DEFAULTS = {'mode': 0, 'amount': 1, 'lights': False, 'behind': False, 'penguins': True,
            'match': False, 'mascot': True, 'calm': False, 'bird': True, 'quirky': False, 'limit_balls': True}
DIALOG_QSS = """
QDialog { background-color: #101d35; }
QLabel { color: #dce8f8; font-family: "Segoe UI"; font-size: 12.5px; }
QLabel#Heading { color: #ffffff; font-size: 16px; font-weight: 700; }
QLineEdit { background: rgba(255,255,255,18); border: 1px solid rgba(140,185,255,70);
            border-radius: 9px; padding: 7px 10px; color: #ffffff; font-size: 13px; }
QLineEdit:focus { border-color: #7fb2ff; }
QListWidget { background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,30);
              border-radius: 9px; color: #e6eefb; padding: 4px; font-size: 12.5px; }
QListWidget::item { padding: 6px; border-radius: 6px; }
QListWidget::item:selected { background: rgba(74,140,240,150); color: white; }
QPushButton { background: rgba(255,255,255,16); border: 1px solid rgba(255,255,255,32);
              border-radius: 9px; padding: 7px 14px; color: #e6eefb; font-size: 12.5px; }
QPushButton:hover { background: rgba(255,255,255,34); }
QPushButton:disabled { color: rgba(255,255,255,70); background: rgba(255,255,255,8); }
QPushButton:default { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #4a8cf0, stop:1 #2a5fc4);
                      border-color: #8ebcff; color: white; font-weight: 600; }
"""
MENU_QSS = """
QMenu { background-color: #12213c; color: #e6eefb; border: 1px solid rgba(140,185,255,60);
        border-radius: 8px; padding: 6px; font-family: "Segoe UI"; font-size: 12.5px; }
QMenu::item { padding: 6px 22px 6px 14px; border-radius: 5px; }
QMenu::item:selected { background: rgba(74,140,240,150); color: #ffffff; }
QMenu::item:disabled { color: #7f97b5; }
QMenu::separator { height: 1px; background: rgba(255,255,255,30); margin: 5px 8px; }
QMenu::right-arrow { width: 10px; height: 10px; }
"""


def to_local(x, y, w, h, origin_x, origin_y, scale):
    return (x - origin_x) / scale, (y - origin_y) / scale, round(w / scale), round(h / scale)


def native_origin(screen):
    """Native top-left of a screen in physical pixels."""
    if sys.platform == 'darwin':
        return screen.geometry().x(),screen.geometry().y()
    scale = screen.devicePixelRatio()
    g = screen.geometry()
    found = monitors()
    for name, x, y, w, h in found:
        if name == screen.name():
            return x, y
    for name, x, y, w, h in found:
        if abs(w / scale - g.width()) <= 1 and abs(h / scale - g.height()) <= 1:
            return x, y
    return round(g.x() * scale), round(g.y() * scale)


def load_config(store):
    config = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        try:
            value = store.value(key, default, type=type(default))
        except (TypeError, ValueError):
            continue
        if key == 'mode':
            if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < len(MODES):
                config[key] = value
        elif key == 'amount':
            if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 3:
                config[key] = value
        elif isinstance(value, (bool, int)) and not isinstance(value, str):
            config[key] = bool(value)
    return config


def acquire_lock(path=None):
    path = str(path or Path(tempfile.gettempdir()) / 'Flurry-desktop.lock')
    lock = QLockFile(path)
    return lock if lock.tryLock(0) else None


def ball_shapes(b):
    """Clickable shapes for a ball or snowman as (x, y, w, h, is_ellipse)."""
    shapes = []
    centers = ball_centers(b)
    for cx, cy, r in centers:
        shapes.append((int(cx - r - 3), int(cy - r - 3), int(2 * r + 6), int(2 * r + 6), True))
    if len(centers) >= 2:
        tx, ty, tr = centers[-1]
        style = ball_style(b)
        if (b.classic and len(centers)>=3) or (not b.classic and style.get('hat', 'none') != 'none'):
            s = max(0.42, min(1.85, tr / 10.0)) * (1 if b.classic else style.get('hat_scale', 1.0))
            shapes.append((int(tx - 17 * s), int(ty - 25 * s), int(34 * s), int(21 * s), False))
    return tuple(shapes)


def above_weather(widget):
    if sys.platform=="darwin":
        import objc
        from AppKit import NSPopUpMenuWindowLevel
        view=objc.objc_object(c_void_p=int(widget.winId()))
        view.window().setLevel_(NSPopUpMenuWindowLevel)


class PlaceDialog(QDialog):
    def showEvent(self,event):
        super().showEvent(event)
        above_weather(self)

    """Search a city with Open-Meteo geocoding. No account or OS permission."""
    def __init__(self, service, current, parent=None):
        super().__init__(parent)
        self.service = service
        self.place = None
        self._items = []
        self.setWindowTitle('Flurry - City for real weather')
        self.setMinimumWidth(460)
        self.setStyleSheet(DIALOG_QSS)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        header = QHBoxLayout()
        header.setSpacing(12)
        picture = QLabel()
        picture.setFixedSize(62, 62)
        picture.setPixmap(pip_avatar(62))
        header.addWidget(picture)
        text_box = QVBoxLayout()
        text_box.setSpacing(3)
        heading = QLabel('Where is your sky?')
        heading.setObjectName('Heading')
        intro = QLabel('Pip matches the Open-Meteo weather for your city. No account or API key is needed. Data by Open-Meteo (CC BY 4.0).')
        intro.setWordWrap(True)
        text_box.addWidget(heading)
        text_box.addWidget(intro)
        header.addLayout(text_box, 1)
        layout.addLayout(header)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('City, for example Madrid')
        self.search_button = QPushButton('Search')
        row.addWidget(self.search, 1)
        row.addWidget(self.search_button)
        layout.addLayout(row)
        self.status = QLabel('Current city: ' + place_text(current) if current else 'Type a city name and press Search.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.results = QListWidget()
        layout.addWidget(self.results, 1)
        buttons = QHBoxLayout()
        cancel = QPushButton('Cancel')
        self.ok = QPushButton('Use this city')
        self.ok.setDefault(True)
        self.ok.setEnabled(False)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        layout.addLayout(buttons)
        self.search_button.clicked.connect(self.run_search)
        self.search.returnPressed.connect(self.run_search)
        self.results.currentRowChanged.connect(self._row_changed)
        self.results.itemDoubleClicked.connect(lambda item: self.accept())
        self.ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        service.found.connect(self.show_results)
        service.searchFailed.connect(self.show_error)
        self.finished.connect(self._detach)
        if current:
            self.search.setText(current.get('name', ''))
            self.search.selectAll()

    def _row_changed(self, row):
        self.ok.setEnabled(0 <= row < len(self._items))

    def _detach(self, *_):
        for signal, slot in ((self.service.found, self.show_results),
                             (self.service.searchFailed, self.show_error)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def run_search(self):
        self.ok.setEnabled(False)
        self.results.clear()
        self._items = []
        self.status.setText('Searching...')
        self.service.search(self.search.text())

    def show_results(self, places):
        self._items = list(places)
        self.results.clear()
        for place in self._items:
            parts = [place.get('name', '')]
            if place.get('admin1') and place['admin1'] != place.get('name'):
                parts.append(place['admin1'])
            if place.get('country'):
                parts.append(place['country'])
            self.results.addItem(', '.join(part for part in parts if part))
        if self._items:
            self.status.setText('Select your city, then press "Use this city".')
            self.results.setCurrentRow(0)
        else:
            self.status.setText('No city found. Try another name.')

    def show_error(self, message):
        self.status.setText(message)

    def accept(self):
        row = self.results.currentRow()
        if 0 <= row < len(self._items):
            self.place = self._items[row]
            super().accept()


@dataclass
class Ridge:
    x: float
    y: float
    width: int
    height: int
    snow: list = field(default_factory=list)
    litter: list = field(default_factory=list)

    def __post_init__(self):
        self.snow = [0.] * math.ceil(self.width/5)

    def index(self, x):
        return min(len(self.snow)-1, max(0, int((x-self.x)/5)))

    def deposit(self,i,mass,visible):
        # Keep falling chunks from building a spike under the window edge.
        for radius in (12,len(self.snow)):
            candidates=range(max(0,i-radius),min(len(self.snow),i+radius+1))
            while mass>1e-8:
                j=min((k for k in candidates if self.snow[k]<MAX_PILE and visible(k)),
                      key=lambda k:self.snow[k]+abs(k-i),default=None)
                if j is None:
                    break
                add=min(mass,MAX_PILE-self.snow[j])
                self.snow[j]+=add
                mass-=add
            if mass<=1e-8:
                break
        return mass

    def surface(self, x):
        r = 10 if self.height else 0
        dx = max(0, r-min(x-self.x,self.x+self.width-x))
        return self.y+r-math.sqrt(max(0,r*r-dx*dx))


@dataclass(eq=False)
class Ball:
    x: float
    y: float
    radii: list
    vx: float = 0
    vy: float = 0
    support: int = -1
    offset: float = 0
    thrown: bool = False
    cooldown: int = 0
    seed: int = 0
    merge_target: object = None
    merge_t: float = 0.0
    merge_x0: float = 0.0
    merge_y0: float = 0.0
    squash: float = 0.0
    classic: bool = False

    def __post_init__(self):
        if not self.seed:
            self.seed = random.randrange(1, 1 << 30)

    def parts(self):
        y = self.y
        for r in self.radii:
            yield y-r, r
            y -= 1.8*r

    def top(self):
        return self.y-1.8*sum(self.radii)


def body_mass(b):
    return sum(r*r for r in b.radii)


def body_circles(b):
    if len(b.radii)==1:
        r=b.radii[0]
        return [(b.x,b.y-r,r)]
    return [(b.x,cy,r*0.96) for cy,r in b.parts()]


def touching(a,b):
    cb=body_circles(b)
    for ax,ay,ar in body_circles(a):
        for bx,by,br in cb:
            if math.hypot(ax-bx,ay-by)<ar+br-0.4:
                return True
    return False


@dataclass
class Clump:
    x: float
    y: float
    vx: float
    vy: float
    mass: float
    r: float
    seed: int = 0


BALL_TONES = {
    'bright': ('#ffffff', '#f8fcff', '#d4e8f7', '#a5c9e2'),
    'cool': ('#ffffff', '#eef6ff', '#bfdaf0', '#8ab1d0'),
    'warm': ('#fffdf6', '#fbf5e7', '#e7dcc6', '#beae90'),
    'dirty': ('#f6f5f0', '#eae7df', '#c9c4b6', '#9a9587'),
}
SCARF_COLORS = ['#e63946', '#2a9d8f', '#457b9d', '#f4a261', '#8e7dbe', '#ff7ba9', '#3a86ff',
                '#ff9f1c', '#2ec4b6', '#6d597a', '#b5182b', '#4d908e', '#e9c46a']
HAT_COLORS = ['#c1121f', '#264653', '#6a4c93', '#2a9d8f', '#ffb703', '#3a86ff', '#8d99ae',
              '#e76f51', '#1d3557', '#bc4749', '#4a4e69', '#9a8c98']
HATS = ['beanie', 'beanie', 'tophat', 'tophat', 'bucket', 'saucepan', 'cone', 'leaf',
        'snowcap', 'snowcap', 'none']
EYES = ['coal', 'coal', 'coal', 'odd', 'crossed', 'button', 'wink', 'angry', 'sad', 'pebble', 'none']
NOSES = ['carrot', 'carrot', 'carrot', 'bigcarrot', 'twig', 'ice', 'bent', 'none']
MOUTHS = ['dots', 'dots', 'smile', 'smile', 'open', 'teeth', 'frown', 'none']
ARMS = ['both', 'both', 'both', 'one', 'raised', 'none']


def ball_style(b):
    """Fixed random design for a ball or snowman. Never changes between paints."""
    key = (b.seed, len(b.radii))
    if getattr(b, '_style_key', None) != key:
        rnd = random.Random(b.seed * 7919 + len(b.radii) * 13)
        count = len(b.radii)
        lopsided = rnd.random() < 0.16
        offsets = [0.0]
        acc = 0.0
        for i in range(1, count):
            amp = 0.16 if lopsided else 0.025
            acc += rnd.uniform(-amp, amp) * b.radii[i - 1]
            offsets.append(acc)
        tone = rnd.choices(['cool', 'bright', 'warm', 'dirty'], [45, 35, 15, 5])[0]
        hat = rnd.choice(HATS)
        hat_color = rnd.choice(HAT_COLORS)
        hat_scale = rnd.uniform(0.88, 1.15)
        if rnd.random() < 0.12:
            hat_scale = rnd.choice([0.55, 1.8])
        style = {
            'lopsided': lopsided,
            'offsets': offsets,
            'tone': tone,
            'lump': 0.045 if lopsided else 0.03,
            'dirt': rnd.random() < 0.08,
            'hat': hat if count >= 2 else 'none',
            'hat_color': hat_color,
            'hat_scale': hat_scale,
            'hat_tilt': rnd.uniform(-11, 11),
            'eyes': rnd.choice(EYES),
            'nose': rnd.choice(NOSES),
            'mouth': rnd.choice(MOUTHS),
            'arms': rnd.choice(ARMS),
            'scarf_color': rnd.choice(SCARF_COLORS),
            'scarf_pattern': rnd.choice(['plain', 'stripes', 'dots']),
            'scarf_tail': rnd.uniform(8, 28),
            'scarf_side': rnd.choice([-1, 1]),
            'scarf_tilt': rnd.uniform(-9, 9),
            'buttons': rnd.choice([0, 1, 2, 2, 3, 3, 4, 5]),
            'button_mat': rnd.choice(['coal', 'coal', 'pebble', 'button']),
            'button_offsets': [rnd.uniform(-0.9, 0.9) for _ in range(5)],
            'mitten': rnd.random() < 0.28,
            'mitten_color': rnd.choice(SCARF_COLORS),
            'earmuffs': rnd.random() < 0.07,
            'patch': rnd.random() < 0.05,
            'nose_len': rnd.uniform(6.5, 9.5),
            'nose_thick': rnd.uniform(2.0, 3.0),
            'nose_angle': rnd.uniform(-16, 20),
            'nose_color': rnd.choice(['#ff8c1a', '#f77f00', '#ff9b30', '#f28c28']),
            'eye_jitter': rnd.uniform(-0.3, 0.3),
        }
        b._style = style
        b._style_key = key
    return b._style


def ball_centers(b):
    """Visual part centers (cx, cy, r), including the fixed lopsided offsets."""
    if b.classic:
        return [(b.x,cy,r) for cy,r in b.parts()]
    offsets = ball_style(b)['offsets']
    result = []
    for i, (cy, r) in enumerate(b.parts()):
        ox = offsets[i] if i < len(offsets) else 0.0
        result.append((b.x + ox, cy, r))
    return result


def _dot(p, x, y, r, c):
    p.setPen(Qt.NoPen)
    p.setBrush(c if isinstance(c, QColor) else QColor(c))
    p.drawEllipse(QPointF(x, y), r, r)


def paint_cap(p,d,color,seed):
    """Reuse just this ledge's narrow Retina strip until its snow changes."""
    scale=p.device().devicePixelRatioF()
    top=int(MAX_PILE)+4
    if (not scale.is_integer() or d.width>8192 or max(d.snow)>MAX_PILE
            or d.x!=int(d.x) or d.y!=int(d.y)):
        draw_snow_cap(p,d.x,d.y,d.width,d.height,d.snow,color,seed)
        return
    heights=tuple(d.snow)
    # End heights change the corner overhangs and the placement of sparkles.
    signature=(d.width,bool(d.height),color.rgba(),seed,scale,heights[0],heights[-1])
    cached=getattr(d,'_cap',None)
    if cached is None or cached[0]!=signature:
        image=QImage(int((d.width+24)*scale),int((top+30)*scale),QImage.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(scale)
        image.fill(Qt.transparent)
        old=()
    else:
        _,old,image=cached
    if heights!=old:
        qp=QPainter(image)
        qp.setRenderHint(QPainter.Antialiasing)
        # Repaint only strips whose interpolation samples changed. Overlap
        # the paths outside each clip to keep joins and antialiasing seamless.
        for start in range(0,d.width,160):
            stop=min(start+160,d.width)
            left,right=max(0,start//5-2),stop//5+3
            if old and heights[left:right]==old[left:right]:
                continue
            x0=start if start else -12
            x1=stop if stop<d.width else stop+12
            qp.setClipRect(QRect(12+x0,0,x1-x0,top+30))
            qp.setCompositionMode(QPainter.CompositionMode_Clear)
            qp.fillRect(qp.clipBoundingRect(),Qt.transparent)
            qp.setCompositionMode(QPainter.CompositionMode_SourceOver)
            draw_snow_cap(qp,12,top,d.width,d.height,d.snow,color,seed,span=(x0,x1))
        qp.end()
        d._cap=(signature,heights,image)
    p.drawImage(QPointF(d.x-12,d.y-top),image)


def draw_snow_cap(p, x, y, w, hwin, snow, base=None, seed=0, lip_scale=1.0, span=None):
    """Snow cap with gradient, blue bottom shade, tapered ends and corner lips."""
    n = len(snow)
    if n == 0 or not any(h > 0 for h in snow):
        return

    def hf(px):
        t = px / 5.0
        i = int(t)
        if i < 0:
            return snow[0]
        if i >= n - 1:
            return snow[-1]
        f = t - i
        return snow[i] * (1 - f) + snow[i + 1] * f

    pale = base is None or (base.red() > 240 and base.green() > 240 and base.blue() > 240)
    if pale:
        c0, c1, c2, c3 = '#ffffff', '#f4fbff', '#d7eaf8', '#aacbe4'
        shade = QColor(110, 150, 190, 140)
        hl = QColor(255, 255, 255, 190)
    else:
        b = base
        c0, c1, c2, c3 = b.lighter(135), b.lighter(118), b.lighter(102), b.darker(118)
        shade = b.darker(150)
        shade.setAlpha(140)
        hl = QColor(255, 255, 255, 120)
    r_win = 10 if hwin else 0
    left_h = hf(0.0)
    right_h = hf(float(w))

    def base_y(px):
        dx = max(0.0, r_win - min(px, w - px))
        return y + r_win - math.sqrt(max(0.0, r_win * r_win - dx * dx))

    L = min(9.0, 4.0 + left_h * 0.45) * lip_scale
    R = min(9.0, 4.0 + right_h * 0.45) * lip_scale
    droop_l = min(11.0, 2.0 + left_h * 0.7) * lip_scale
    droop_r = min(11.0, 2.0 + right_h * 0.7) * lip_scale
    top_pts, bot_pts = [], []

    def add(px, bottom, thick):
        top = bottom - thick
        top_pts.append(QPointF(x + px, top))
        bot_pts.append(QPointF(x + px, bottom))

    steps = max(8, int(w / 2.0))
    left,right=span or (-12,w+12)
    first=max(0,math.floor((left-8)*steps/w))
    last=min(steps,math.ceil((right+8)*steps/w))
    if first==0 and L > 0.2:
        steps_l = max(2, int(L / 1.5))
        for k in range(steps_l):
            u = k / steps_l
            px = -L + u * L
            q = math.sqrt(max(0.0, 1 - (1 - u) ** 2))
            add(px, base_y(0.0) + droop_l * q * (1 - u), left_h * 0.82 * q)
    start=len(top_pts)
    for k in range(first,last+1):
        px = w * k / steps
        taper = 0.82 + 0.18 * smoothstep(min(px, w - px) / 26.0)
        add(px, base_y(px), max(0.0, hf(px)) * taper)
    if last==steps and R > 0.2:
        steps_r = max(2, int(R / 1.5))
        for k in range(1, steps_r + 1):
            v = k / steps_r
            px = w + v * R
            q = math.sqrt(max(0.0, 1 - v * v))
            add(px, base_y(float(w)) + droop_r * q * v, right_h * 0.82 * q)
    path = QPainterPath()
    path.addPolygon(QPolygonF(top_pts + bot_pts[::-1]))
    path.closeSubpath()
    p.save()
    p.translate(0, 2)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(40, 70, 105, 60))
    p.drawPath(path)
    p.restore()
    g = QLinearGradient(0, y - 14, 0, y + 22)
    g.setColorAt(0.0, QColor(c0))
    g.setColorAt(0.45, QColor(c1))
    g.setColorAt(0.8, QColor(c2))
    g.setColorAt(1.0, QColor(c3))
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(path)
    p.setClipPath(path, Qt.IntersectClip)
    inner = bot_pts[start:start+last-first+1]
    if inner:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(shade, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        shade_path = QPainterPath()
        shade_path.moveTo(inner[0].x(), inner[0].y() - 1.2)
        for q in inner[1:]:
            shade_path.lineTo(q.x(), q.y() - 1.2)
        p.drawPath(shade_path)
    inner_top = top_pts[start:start+last-first+1]
    if inner_top:
        p.setPen(QPen(hl, 1.3))
        hl_path = QPainterPath()
        hl_path.moveTo(inner_top[0])
        for q in inner_top[1:]:
            hl_path.lineTo(q)
        p.drawPath(hl_path)
    rnd = random.Random(int(seed) * 31 + 7)
    p.setPen(Qt.NoPen)
    for _ in range(int(max(4, w * 0.06))):
        px = rnd.uniform(-L, w + R)
        py = rnd.uniform(y - 11, y + 13)
        alpha=rnd.randint(28,75)
        rx,ry=rnd.uniform(.4,.8),rnd.uniform(.3,.6)
        if left-2<=px<=right+2:
            p.setBrush(QColor(255,255,255,alpha))
            p.drawEllipse(QPointF(x+px,py),rx,ry)
    p.restore()


def smoothstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def draw_snow_ball(p, cx, cy, r, seed, tone='cool', lump=0.035, dirt=False, highlight=True):
    colors = BALL_TONES.get(tone, BALL_TONES['cool'])
    rnd = random.Random(seed)
    p1, p2, p3 = (rnd.uniform(0, 2 * math.pi) for _ in range(3))
    count = 40 if r < 8 else 56
    pts = []
    for k in range(count):
        a = 2 * math.pi * k / count
        wobble = 1 + lump * (0.62 * math.sin(3 * a + p1) + 0.34 * math.sin(5 * a + p2) + 0.22 * math.sin(8 * a + p3))
        if r > 9:
            wobble += 0.012 * math.sin(13 * a + p2)
        rr = r * wobble
        pts.append(QPointF(cx + math.cos(a) * rr, cy + math.sin(a) * rr * 0.985))
    path = QPainterPath()
    path.addPolygon(QPolygonF(pts))
    path.closeSubpath()
    g = QRadialGradient(QPointF(cx - r * 0.34, cy - r * 0.4), r * 1.55)
    g.setColorAt(0.0, QColor(colors[0]))
    g.setColorAt(0.45, QColor(colors[1]))
    g.setColorAt(0.82, QColor(colors[2]))
    g.setColorAt(1.0, QColor(colors[3]))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(path)
    p.save()
    p.setClipPath(path)
    lg = QLinearGradient(0, cy, 0, cy + r)
    lg.setColorAt(0.55, QColor(60, 105, 150, 0))
    lg.setColorAt(1.0, QColor(60, 105, 150, 55))
    p.fillRect(QRectF(cx - r * 1.2, cy - r * 0.1, r * 2.4, r * 1.2), lg)
    speck_count = min(36, int(6 + r * 0.7))
    for _ in range(speck_count):
        a = rnd.uniform(0, 2 * math.pi)
        d = r * math.sqrt(rnd.uniform(0, 0.82))
        sx = cx + math.cos(a) * d
        sy = cy + math.sin(a) * d
        c = QColor(120, 150, 180, rnd.randint(25, 60)) if rnd.random() < 0.72 else QColor(255, 255, 255, rnd.randint(40, 90))
        p.setBrush(c)
        rad = rnd.uniform(0.35, max(0.9, r * 0.045))
        p.drawEllipse(QPointF(sx, sy), rad, rad * rnd.uniform(0.6, 1.0))
    if dirt:
        smudge = QRadialGradient(QPointF(cx + r * 0.35, cy + r * 0.2), r * 0.55)
        smudge.setColorAt(0, QColor(120, 112, 95, 65))
        smudge.setColorAt(1, QColor(120, 112, 95, 0))
        p.setBrush(smudge)
        p.drawEllipse(QPointF(cx + r * 0.3, cy + r * 0.22), r * 0.6, r * 0.4)
    if highlight and r > 4:
        p.setBrush(QColor(255, 255, 255, 85))
        p.drawEllipse(QPointF(cx - r * 0.36, cy - r * 0.42), r * 0.26, r * 0.17)
    p.restore()


def draw_hat(p, kind, color):
    c = QColor(color)
    dark = c.darker(145)
    light = c.lighter(125)
    if kind == 'beanie':
        path = QPainterPath()
        path.moveTo(-10, -7)
        path.cubicTo(-10, -17, -5, -22, 0, -22)
        path.cubicTo(5, -22, 10, -17, 10, -7)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawPath(path)
        p.setBrush(light)
        p.drawRoundedRect(QRectF(-11, -9, 22, 4), 2, 2)
        _dot(p, 0, -23, 3.2, '#ffffff')
        _dot(p, -0.8, -23.8, 1.2, '#e8f1fa')
    elif kind == 'tophat':
        p.setPen(Qt.NoPen)
        p.setBrush(dark)
        p.drawRoundedRect(QRectF(-7, -24, 14, 15), 1.5, 1.5)
        p.drawRoundedRect(QRectF(-11, -10, 22, 3), 1.5, 1.5)
        p.setBrush(c.lighter(160))
        p.drawRect(QRectF(-7, -14, 14, 3))
    elif kind == 'bucket':
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#7f93a8'))
        p.drawPolygon(QPolygonF([QPointF(-8, -21), QPointF(8, -21), QPointF(10, -8), QPointF(-10, -8)]))
        p.setBrush(QColor('#9fb3c8'))
        p.drawEllipse(QRectF(-8, -23, 16, 4))
        p.setPen(QPen(QColor('#5f7387'), 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(-9, -20, 18, 14), 200 * 16, 140 * 16)
    elif kind == 'saucepan':
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#5b6470'))
        p.drawRoundedRect(QRectF(-9, -18, 18, 10), 2, 2)
        p.setBrush(QColor('#757f8d'))
        p.drawRect(QRectF(-9, -19, 18, 2.5))
        p.setPen(QPen(QColor('#3d444d'), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(9, -13), QPointF(18, -17))
    elif kind == 'cone':
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#ff6b2c'))
        p.drawPolygon(QPolygonF([QPointF(0, -24), QPointF(8, -8), QPointF(-8, -8)]))
        p.setBrush(QColor('#fff4e8'))
        p.drawPolygon(QPolygonF([QPointF(0, -24), QPointF(3, -16), QPointF(-3, -16)]))
        p.setBrush(QColor('#ff6b2c'))
        p.drawRoundedRect(QRectF(-10, -10, 20, 3), 1.5, 1.5)
    elif kind == 'leaf':
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#3a9d5d'))
        leaf = QPainterPath()
        leaf.moveTo(-2, -9)
        leaf.cubicTo(-10, -22, 4, -27, 8, -18)
        leaf.cubicTo(3, -12, 0, -9, -2, -9)
        p.drawPath(leaf)
        p.setPen(QPen(QColor('#1f6a3c'), 1.2))
        p.drawLine(QPointF(-2, -9), QPointF(5, -20))
    elif kind == 'snowcap':
        path = QPainterPath()
        path.moveTo(-9, -8)
        path.cubicTo(-9, -14, -4, -16, 0, -15)
        path.cubicTo(3, -18, 7, -14, 8, -10)
        path.cubicTo(10, -8, 9, -7, 7, -7)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#ffffff'))
        p.drawPath(path)
        p.setBrush(QColor(255, 255, 255, 90))
        p.drawEllipse(QPointF(-2, -12), 3, 1.6)


def draw_scarf(p, cx, y, width, thickness, color, pattern, tail_len, side, tilt, seed=0):
    rnd = random.Random(seed)
    c = QColor(color)
    dark = c.darker(125)
    p.save()
    p.translate(cx, y)
    p.rotate(tilt)
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(-width / 2, -thickness / 2, width, thickness), thickness * 0.45, thickness * 0.45)
    if pattern == 'stripes':
        p.setBrush(c.lighter(160))
        for xx in range(int(-width / 2) + 3, int(width / 2) - 1, 6):
            p.drawRect(QRectF(xx, -thickness / 2, 2.4, thickness))
    elif pattern == 'dots':
        step = max(5, thickness * 0.9)
        for xx in range(int(-width / 2) + 4, int(width / 2) - 2, int(step)):
            _dot(p, xx, 0, thickness * 0.16, c.lighter(180))
    if tail_len > 3:
        tx = side * width * 0.34
        w = max(3.0, thickness * 0.72)
        p.save()
        p.translate(tx, thickness * 0.3)
        p.rotate(side * rnd.uniform(4, 18))
        p.setBrush(c)
        p.drawRoundedRect(QRectF(-w / 2, 0, w, tail_len), w * 0.4, w * 0.4)
        if pattern == 'stripes':
            p.setBrush(c.lighter(160))
            for yy in range(4, int(tail_len) - 2, 7):
                p.drawRect(QRectF(-w / 2, yy, w, 2.2))
        p.setPen(QPen(dark, 1.1))
        for fx in (-w / 2 + 0.8, 0, w / 2 - 0.8):
            p.drawLine(QPointF(fx, tail_len - 1), QPointF(fx, tail_len + 3.2))
        p.restore()
    p.restore()


def _draw_snowman_body(p, b):
    style = ball_style(b)
    centers = ball_centers(b)
    count = len(centers)
    p.setPen(Qt.NoPen)
    if count == 1:
        cx, cy, r = centers[0]
        p.setBrush(QColor(5, 12, 22, 95))
        p.drawEllipse(QPointF(b.x, b.y + 2), r * 1.02, max(2.5, r * 0.22))
        p.setBrush(QColor(5, 12, 22, 45))
        p.drawEllipse(QPointF(b.x, b.y + 4), r * 1.25, max(3.0, r * 0.3))
        draw_snow_ball(p, cx, cy, r, b.seed, style.get('tone', 'cool'), style.get('lump', 0.035), style.get('dirt', False))
        return
    bottom_cx, bottom_cy, bottom_r = centers[0]
    top_cx, top_cy, tr = centers[-1]
    body_i = max(0, count - 2)
    body_cx, body_cy, br = centers[body_i]
    p.setBrush(QColor(5, 12, 22, 100))
    p.drawEllipse(QPointF(bottom_cx, b.y + 2), bottom_r * 1.08, max(3, bottom_r * 0.24))
    p.setBrush(QColor(5, 12, 22, 50))
    p.drawEllipse(QPointF(bottom_cx, b.y + 4), bottom_r * 1.32, max(4, bottom_r * 0.35))
    arms = style.get('arms', 'both')
    if arms != 'none':
        length = max(15.0, br * 1.15 + 7)
        width = max(1.8, br * 0.085)
        for side in (-1, 1):
            if arms == 'one' and side == 1:
                continue
            start = QPointF(body_cx + side * br * 0.78, body_cy - br * 0.08)
            if arms == 'raised':
                mid = QPointF(start.x() + side * length * 0.5, start.y() - length * 0.55)
                end = QPointF(start.x() + side * length * 0.72, start.y() - length * 1.05)
            else:
                mid = QPointF(start.x() + side * length * 0.55, start.y() - length * 0.1)
                end = QPointF(start.x() + side * length * 1.02, start.y() - length * 0.38)
            p.setPen(QPen(QColor('#5b4130'), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawLine(start, mid)
            p.drawLine(mid, end)
            p.drawLine(mid, QPointF(mid.x() + side * length * 0.26, mid.y() - length * 0.32))
            p.drawLine(QPointF((start.x() + mid.x()) / 2, (start.y() + mid.y()) / 2),
                       QPointF((start.x() + mid.x()) / 2 + side * length * 0.12, (start.y() + mid.y()) / 2 + length * 0.26))
            if style.get('mitten'):
                _dot(p, end.x(), end.y(), max(2.4, width * 1.6), style.get('mitten_color', '#e63946'))
    for i, (cx, cy, r) in enumerate(centers):
        draw_snow_ball(p, cx, cy, r, b.seed * 31 + i * 17,
                       tone=style.get('tone', 'cool'),
                       lump=style.get('lump', 0.03),
                       dirt=style.get('dirt', False) and i == 0)
    buttons_n = style.get('buttons', 0)
    if buttons_n > 0:
        p.save()
        p.translate(body_cx, body_cy)
        s = max(0.28, min(1.35, br / 10))
        p.scale(s, s)
        offsets = style.get('button_offsets', [0, 0, 0, 0, 0])
        mat = style.get('button_mat', 'coal')
        for k in range(buttons_n):
            yy = -4 + k * 3.4
            xx = offsets[k % len(offsets)] + (0.6 if style.get('lopsided') else 0)
            if mat == 'coal':
                _dot(p, xx, yy, 1.15, '#141e2b')
                _dot(p, xx - 0.35, yy - 0.35, 0.35, QColor(255, 255, 255, 110))
            elif mat == 'pebble':
                _dot(p, xx, yy, 1.05, '#7f8a96')
            else:
                c = ['#e63946', '#3a86ff', '#ffb703'][k % 3]
                _dot(p, xx, yy, 1.3, c)
                _dot(p, xx - 0.35, yy, 0.28, '#ffffff')
                _dot(p, xx + 0.35, yy, 0.28, '#ffffff')
        p.restore()
    neck_y = top_cy + tr * 0.9
    draw_scarf(p, top_cx, neck_y, max(6.0, tr * 2.0 + 1.5), max(2.8, tr * 0.34),
               style.get('scarf_color', '#e63946'), style.get('scarf_pattern', 'plain'),
               style.get('scarf_tail', 14), style.get('scarf_side', 1), style.get('scarf_tilt', 0),
               b.seed)
    s = max(0.42, min(1.85, tr / 10.0))
    p.save()
    p.translate(top_cx, top_cy)
    p.save()
    p.scale(s, s)
    eyes = style.get('eyes', 'coal')
    jitter = style.get('eye_jitter', 0.0)
    if eyes == 'coal':
        for ex in (-4, 4):
            _dot(p, ex + jitter, -2, 1.45, '#142033')
    elif eyes == 'odd':
        _dot(p, -4.4, -2.3, 2.05, '#142033')
        _dot(p, 3.8, -1.7, 1.0, '#142033')
    elif eyes == 'pebble':
        for ex in (-4, 4):
            _dot(p, ex, -2, 1.5, '#6b7682')
            _dot(p, ex - 0.4, -2.5, 0.45, '#cfd8e0')
    elif eyes == 'crossed':
        p.setPen(QPen(QColor('#142033'), 1.5, Qt.SolidLine, Qt.RoundCap))
        for ex in (-4, 4):
            p.drawLine(QPointF(ex - 1.2, -3.2), QPointF(ex + 1.2, -0.8))
            p.drawLine(QPointF(ex + 1.2, -3.2), QPointF(ex - 1.2, -0.8))
    elif eyes == 'button':
        for ex, c in ((-4, '#3a86ff'), (4, '#e63946')):
            _dot(p, ex, -2, 1.8, c)
            _dot(p, ex - 0.45, -2, 0.38, '#ffffff')
            _dot(p, ex + 0.45, -2, 0.38, '#ffffff')
    elif eyes == 'wink':
        _dot(p, -4, -2, 1.5, '#142033')
        p.setPen(QPen(QColor('#142033'), 1.4, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(2.2, -3.3, 4.0, 2.6), 200 * 16, 140 * 16)
    elif eyes == 'angry':
        for ex in (-4, 4):
            _dot(p, ex, -1.5, 1.4, '#142033')
        p.setPen(QPen(QColor('#142033'), 1.3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(-5.6, -4.6), QPointF(-2.6, -3.4))
        p.drawLine(QPointF(5.6, -4.6), QPointF(2.6, -3.4))
    elif eyes == 'sad':
        for ex in (-4, 4):
            _dot(p, ex, -1.6, 1.4, '#142033')
        p.setPen(QPen(QColor('#142033'), 1.3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(-5.4, -3.4), QPointF(-2.8, -4.4))
        p.drawLine(QPointF(5.4, -3.4), QPointF(2.8, -4.4))
    nose = style.get('nose', 'carrot')
    if nose != 'none':
        p.save()
        p.translate(0, 0.4)
        if nose in ('carrot', 'bigcarrot', 'bent'):
            if nose == 'carrot':
                length = style.get('nose_len', 8.0)
                thick = style.get('nose_thick', 2.5)
                angle = style.get('nose_angle', 0.0)
            elif nose == 'bigcarrot':
                length = 13.5
                thick = 3.8
                angle = style.get('nose_angle', 0.0) * 0.5
            else:
                length = 8.5
                thick = 2.6
                angle = style.get('nose_angle', 0.0)
            p.rotate(angle)
            col = QColor(style.get('nose_color', '#ff8c1a'))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawPolygon(QPolygonF([QPointF(0, -thick * 0.55), QPointF(length, 1.8), QPointF(0, thick)]))
            p.setBrush(col.lighter(130))
            p.drawPolygon(QPolygonF([QPointF(0, -thick * 0.55), QPointF(length * 0.7, 0.6), QPointF(0, 0.2)]))
            if nose == 'bent':
                p.drawPolygon(QPolygonF([QPointF(length * 0.6, 0.2), QPointF(length * 1.25, -1.0), QPointF(length * 0.8, 2.3)]))
        elif nose == 'twig':
            p.setPen(QPen(QColor('#5b4130'), 1.6, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(0, 0), QPointF(7.5, 2.4))
            p.drawLine(QPointF(4.2, 1.3), QPointF(5.6, -1.4))
        elif nose == 'ice':
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#a7dcff'))
            p.drawPolygon(QPolygonF([QPointF(0, -2), QPointF(8, 1), QPointF(0, 2.8)]))
            p.setBrush(QColor('#e2f4ff'))
            p.drawPolygon(QPolygonF([QPointF(0, -2), QPointF(5, 0.2), QPointF(0, -0.2)]))
        p.restore()
    mouth = style.get('mouth', 'dots')
    if mouth != 'none':
        p.setPen(QPen(QColor('#142033'), 1.2, Qt.SolidLine, Qt.RoundCap))
        if mouth == 'dots':
            for ix in (-3, -1.5, 0, 1.5, 3):
                _dot(p, ix, 4.8 + abs(ix) * 0.38, 0.62, '#1b2634')
        elif mouth == 'smile':
            p.drawArc(QRectF(-4.2, 2.3, 8.4, 4.4), 200 * 16, 140 * 16)
        elif mouth == 'frown':
            p.drawArc(QRectF(-4.2, 4.2, 8.4, 4.4), 20 * 16, 140 * 16)
        elif mouth == 'open':
            _dot(p, 0, 5.2, 1.9, '#1b2634')
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#e14b5a'))
            p.drawEllipse(QPointF(0, 5.9), 1.1, 0.9)
        elif mouth == 'teeth':
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#1b2634'))
            p.drawRoundedRect(QRectF(-3.4, 4.0, 6.8, 2.2), 1, 1)
            p.setBrush(QColor('#ffffff'))
            for xx in (-2.2, -0.4, 1.4):
                p.drawRect(QRectF(xx, 4.3, 1.0, 1.5))
    if style.get('patch'):
        p.setPen(QPen(QColor('#141e2b'), 1.2))
        p.drawLine(QPointF(-4, -2), QPointF(6, -5.5))
        _dot(p, -4, -2, 1.9, '#141e2b')
    p.restore()
    hat = style.get('hat', 'none')
    if hat != 'none':
        p.save()
        p.rotate(style.get('hat_tilt', 0.0))
        p.scale(s * (1 if b.classic else style.get('hat_scale', 1.0)), s * (1 if b.classic else style.get('hat_scale', 1.0)))
        draw_hat(p, hat, style.get('hat_color', '#c1121f'))
        p.restore()
    if style.get('earmuffs'):
        p.setPen(QPen(QColor('#3a4655'), 1.8, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(-(tr + 1), -(tr + 2), (tr + 1) * 2, tr * 2.1), 20 * 16, 140 * 16)
        for ex in (-tr, tr):
            _dot(p, ex, -1.0, max(2.4, tr * 0.24), '#e63946')
    p.restore()


def draw_classic(p,b):
    def dot(x,y,r,c):
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(x,y),r,r)
    for cy,r in b.parts():
        grad=QRadialGradient(QPointF(b.x-r*.3,cy-r*.4),r*1.5)
        grad.setColorAt(0,Qt.white)
        grad.setColorAt(.55,QColor('#f6fcff'))
        grad.setColorAt(1,QColor('#82bfe6'))
        dot(b.x,cy,r,grad)
    if len(b.radii)>=3:
        p.save()
        p.translate(b.x,cy)
        p.scale(r/10,r/10)
        for x in (-4,4):
            dot(x,-2,1.4,QColor('#102039'))
        p.setBrush(QColor('orange'))
        p.drawPolygon(QPolygonF([QPointF(0,-1),QPointF(8,2),QPointF(0,3)]))
        for i in range(-2,3):
            dot(i*1.5,6-i*i*.4,.65,QColor('black'))
        p.setBrush(QColor('#ef233c'))
        p.drawRoundedRect(QRectF(-11,7,22,5),2,2)
        p.drawRoundedRect(QRectF(5,9,5,12),2,2)
        p.drawPolygon(QPolygonF([QPointF(-10,-7),QPointF(4,-21),QPointF(15,-13),QPointF(10,-7)]))
        dot(15,-13,3,Qt.white)
        p.setBrush(Qt.white)
        p.drawRoundedRect(QRectF(-11,-10,22,4),2,2)
        p.restore()

def draw_snowman(p, b):
    if b.classic:
        draw_classic(p,b)
        return
    squash = getattr(b, 'squash', 0.0)
    if squash > 0.01:
        p.save()
        p.translate(b.x, b.y)
        p.scale(1 + 0.055 * squash, 1 - 0.09 * squash)
        p.translate(-b.x, -b.y)
        _draw_snowman_body(p, b)
        p.restore()
    else:
        _draw_snowman_body(p, b)


def draw_clump(p, c):
    rnd = random.Random(int(c.seed or (c.x * 13 + c.y * 7)))
    if c.vy > 6:
        p.setPen(QPen(QColor(255, 255, 255, 55), max(1.9, c.r * 0.28), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(c.x, c.y - c.r * 0.4), QPointF(c.x - c.vx * 0.6, c.y - c.r * 1.9))
    pts = []
    for k in range(18):
        a = 2 * math.pi * k / 18
        rr = c.r * (1 + 0.12 * math.sin(3 * a + rnd.uniform(0, 6)) + 0.07 * math.sin(5 * a + rnd.uniform(0, 6)))
        pts.append(QPointF(c.x + math.cos(a) * rr, c.y + math.sin(a) * rr))
    path = QPainterPath()
    path.addPolygon(QPolygonF(pts))
    path.closeSubpath()
    g = QRadialGradient(QPointF(c.x - c.r * 0.3, c.y - c.r * 0.35), c.r * 1.5)
    g.setColorAt(0, QColor('#ffffff'))
    g.setColorAt(0.6, QColor('#f4fbff'))
    g.setColorAt(1, QColor('#a6c8e2'))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(35, 55, 80, 60))
    p.drawEllipse(QPointF(c.x + 1, c.y + 1.5), c.r * 1.02, c.r * 1.02)
    p.setBrush(g)
    p.drawPath(path)


def paint_rain_drop(qp, w, h, layer):
    lyr = RAIN_LAYERS[layer]
    g = QLinearGradient(w/2, 2, w/2, h-2)
    g.setColorAt(0.0, QColor(210,235,255,0))
    g.setColorAt(0.25, QColor(210,235,255,int(lyr['alpha']*0.75)))
    g.setColorAt(0.75, QColor(232,246,255,lyr['alpha']))
    g.setColorAt(1.0, QColor(210,235,255,int(lyr['alpha']*0.5)))
    qp.setPen(QPen(QBrush(g), lyr['line'], Qt.SolidLine, Qt.RoundCap))
    qp.drawLine(QPointF(w/2, 2.0), QPointF(w/2, h-2.0))


def draw_wet_rim(p, d, wet):
    """Glossy wet top edge on a window. Fades as `wet` goes to zero."""
    a = max(0.0, min(1.0, wet))
    if a <= 0.03:
        return
    x0, x1 = d.x + 5.0, d.x + d.width - 5.0
    if x1 <= x0:
        return
    g = QLinearGradient(x0, 0, x1, 0)
    g.setColorAt(0.0, QColor(120, 205, 250, int(30*a)))
    g.setColorAt(0.18, QColor(170, 226, 255, int(130*a)))
    g.setColorAt(0.50, QColor(228, 248, 255, int(225*a)))
    g.setColorAt(0.82, QColor(170, 226, 255, int(130*a)))
    g.setColorAt(1.0, QColor(120, 205, 250, int(30*a)))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(x0, d.y - 2.1, x1 - x0, 3.8), 1.9, 1.9)
    p.setBrush(QColor(236, 251, 255, int(195*a)))
    for fx, rw in ((0.14, 4.0), (0.36, 2.8), (0.58, 3.6), (0.80, 2.6)):
        p.drawEllipse(QPointF(x0 + (x1 - x0)*fx, d.y - 1.5), rw, 1.35)
    if a > 0.12:
        drop = 3.0 + 6.0 * a
        for px in (d.x + 4.0, d.x + d.width - 4.0):
            p.setPen(QPen(QColor(185, 232, 255, int(150*a)), 1.5, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(px, d.y + 2.0), QPointF(px, d.y + 2.0 + drop))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(228, 248, 255, int(205*a)))
            p.drawEllipse(QPointF(px, d.y + 2.8 + drop), 2.2, 2.6)


def draw_litter(p, d):
    """Leaves and petals resting on a window top. They are decoration only."""
    for off, thick, kind, seed in d.litter:
        tones = PETAL_TONES if kind == 4 else LEAF_TONES
        col = QColor(tones[seed % len(tones)])
        ang = ((seed >> 5) % 77) - 38
        p.save()
        p.translate(d.x + off, d.y - thick - 1.2)
        p.rotate(ang * 0.5 if kind == 4 else ang)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        if kind == 4:
            p.drawEllipse(QPointF(0, 0), 3.4, 2.4)
        else:
            p.drawEllipse(QPointF(0, 0), 5.0, 2.6)
            p.setPen(QPen(QColor(80, 44, 20, 120), 0.8))
            p.drawLine(QPointF(-4.0, 0), QPointF(4.4, 0))
        p.restore()


@dataclass(eq=False)
class Penguin:
    x: float
    y: float
    support: int
    offset: float
    face: int
    vx: float=0
    vy: float=0
    slide: int=0
    cool: int=0

    def box(self):
        return QRectF(self.x-25,self.y-27,50,29) if self.slide else QRectF(self.x-22,self.y-41,44,43)


class Input(QWidget):
    """Only snow and movable objects intercept clicks. Empty masks are hidden."""
    def __init__(self, scene):
        super().__init__(None, FLAGS)
        self.scene = scene
        self.dismiss_panel = None
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setGeometry(scene.screen.geometry())
        self.setCursor(Qt.OpenHandCursor)

    def origin_offset(self):
        # The macOS window manager can move/resize the input tool independently
        # of the transparent scene when the menu bar or Dock changes.
        return self.mapToGlobal(QPoint())-self.scene.mapToGlobal(QPoint())

    def scene_point(self,local):
        return local+QPointF(self.origin_offset())

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(event.rect(), QColor(0,0,0,1))
        p.end()

    def keyPressEvent(self,e):
        if self.scene.manual:
            if e.key()==Qt.Key_Escape:
                self.scene.drive(False)
            elif e.key()==Qt.Key_Up and not e.isAutoRepeat():
                self.scene.jump_truck()
            elif e.key() in (Qt.Key_Left,Qt.Key_Right):
                self.scene.keys.add(e.key())
                if not e.isAutoRepeat():
                    self.scene.steer()

    def keyReleaseEvent(self,e):
        if not e.isAutoRepeat():
            self.scene.keys.discard(e.key())

    def focusOutEvent(self,e):
        self.scene.keys.clear()
        super().focusOutEvent(e)

    def mousePressEvent(self, e):
        if e.button()==Qt.LeftButton:
            if self.dismiss_panel:
                self.dismiss_panel()
            if self.scene.drag is None:
                self.scene.press(self.scene_point(e.position()))
            if self.scene.drag=='truck' or isinstance(self.scene.drag,Ball):
                self.grabMouse()

    def mouseDoubleClickEvent(self, e):
        if self.scene.blade and self.scene.truck_box().contains(self.scene_point(e.position())):
            self.scene.drive(not self.scene.manual)
            return
        b = self.scene.ball_at(self.scene_point(e.position()))
        if b:
            self.scene.pop_ball(b)
        elif e.button()==Qt.LeftButton:
            self.mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.scene.drag:
            self.scene.move_object(self.scene_point(e.position()))

    def mouseReleaseEvent(self, e):
        if QWidget.mouseGrabber() is self:
            self.releaseMouse()
        self.scene.release(self.scene_point(e.position()))


class Scene(QWidget):
    def __init__(self, screen, config):
        super().__init__(None, FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setGeometry(screen.geometry())
        self.screen = screen
        self.config = config
        self.notifications=QRegion()
        self.banner_active=False
        self.input = Input(self)
        self.truck = QPixmap(str(ROOT/'Plow.png' if getattr(sys,'frozen',False) else ROOT/'Resources/Plow.png'))
        self.penguin=QPixmap(str(ROOT/'Penguin.png' if getattr(sys,'frozen',False) else ROOT/'Resources/Penguin.png'))
        self.glide=QPixmap(str(ROOT/'Glide.png' if getattr(sys,'frozen',False) else ROOT/'Resources/Glide.png'))
        self.birds=[]
        self.next_bird=0
        self.keys=set()
        self.jumping=False
        self.manual=False
        self.tick = 0
        self.balls = []
        self.drag = None
        self.last = QPointF()
        self.pointer = None
        self.floor_button = None
        self._visual_sig = None
        self._mask_sig = None
        self._sprites = {}
        self.on_lightning = None
        self._last_mode = None
        self._wx_rng = random.Random(1)
        self.reset()

    def showEvent(self,event):
        super().showEvent(event)
        if sys.platform=="darwin":
            import objc
            from AppKit import NSStatusWindowLevel
            # Only the click-through artwork extends over the menu bar.
            window=objc.objc_object(c_void_p=int(self.winId())).window()
            window.setLevel_(NSStatusWindowLevel-3 if self.banner_active else NSStatusWindowLevel)
            window.setIgnoresMouseEvents_(True)

    def floor_y(self):
        """Local y of the walkable floor: bottom of the work area, above the taskbar."""
        try:
            work = self.screen.availableGeometry()
            geo = self.screen.geometry()
            y = work.y() + work.height() - geo.y()
        except Exception:
            return float(self.height())
        return float(max(0, min(self.height(), y)))

    def reset(self):
        if self.manual:
            self.drive(False)
        self.facing=1
        self.birds.clear()
        self.edges = {0:Ridge(0,self.floor_y(),self.width(),0)}
        self.brushed_floor={}
        self.flakes = []
        self.snow_credit = 0.0
        self.side_countdown = self._wx_rng.randint(1,32)
        self.ledge_hits = 0
        self.clumps = []
        self._drip = {}
        self.route = 0
        self.blade = None
        self.parked = False
        self.fall = 0
        self.pops = []
        self.prints = []
        self.rain = []
        self.splashes = []
        self.leaves = []
        self.petals = []
        self.fireflies = []
        self.meteors = []
        self.fog = []
        self.debris = []
        self.wet = {}
        self.bolt = None
        self.flash = 0.0
        self.wind = 0.0
        self.gust_t = 0
        self.bolt_t = 90
        self._last_mode = None
        self._wx_rng = random.Random(1)
        self.drag = None
        self.drag_goal = None
        self.drag_grab = QPointF()
        self.drag_vel = (0.0, 0.0)
        self.drag_hist = []
        self._visual_sig = None
        self._mask_sig = None

    def scatter(self, x, y, mass, speed=0):
        n = min(90,max(1,math.ceil(mass/3)))
        for _ in range(n):
            self.flakes.append([x,y,rand(-1,1)+speed,rand(-3,1),rand(1,3),mass/n])

    def sync_notifications(self,boxes):
        area=QRegion()
        origin=self.screen.geometry().topLeft()
        banner=False
        for x,y,w,h in boxes:
            rect=QRectF(x-origin.x(),y-origin.y(),w,h).toAlignedRect()
            visible=rect.intersected(self.rect())
            if visible.isEmpty():
                continue
            # Notification Center hosts banners in a transparent display-sized
            # window at level 23. Let the compositor handle its transparent parts.
            if visible.width()>=self.width()*.8 and visible.height()>=self.height()*.8:
                banner=True
                continue
            area|=rect.adjusted(-4,-4,4,4).intersected(self.rect())
        if banner!=self.banner_active:
            self.banner_active=banner
            if sys.platform=="darwin":
                import objc
                from AppKit import NSStatusWindowLevel
                window=objc.objc_object(c_void_p=int(self.winId())).window()
                window.setLevel_(NSStatusWindowLevel-3 if banner else NSStatusWindowLevel)
        if area!=self.notifications:
            self.notifications=area
            self._mask_sig=None
            self.update()

    def sync(self, rows):
        edges = {}
        scale = 1 if sys.platform=='darwin' else self.screen.devicePixelRatio()
        ox, oy = native_origin(self.screen)
        for key,x,y,w,h in rows:
            x,y,w,h = to_local(x,y,w,h,ox,oy,scale)
            if w<90 or h<45 or y+h<=0 or y>=self.height() or x+w<=0 or x>=self.width():
                continue
            d = self.edges.get(key)
            if d is None:
                d = Ridge(x,y,w,h)
            elif w != d.width:
                new = Ridge(x,y,w,h)
                left_items = []
                right_items = []
                for i,m in enumerate(d.snow):
                    if m<=0:
                        continue
                    px = d.x+min(i*5+2,d.width-1)
                    if x<=px<x+w:
                        new.snow[new.index(px)] += m
                    elif px < x:
                        left_items.append((x-2, m))
                    else:
                        right_items.append((x+w+2, m))
                if left_items:
                    self._shed(left_items, d.y, -1, corner=True)
                if right_items:
                    self._shed(right_items, d.y, 1, corner=True)
                d = new
            else:
                if abs(x-d.x)>80 or abs(y-d.y)>90:
                    items = [(d.x+i*5, m) for i,m in enumerate(d.snow) if m>0]
                    if items:
                        self._shed(items, d.y, 0)
                    d.snow = [0.0]*len(d.snow)
                    d.litter = []
                d.x,d.y,d.height = x,y,h
            edges[key]=d
        edges[0]=self.edges[0]
        if self.blade and self.route in self.edges and self.drag!='truck':
            if self.route in edges:
                d=edges[self.route]
                if self.manual and self.offset>d.width:
                    self.route=-1
                    self.fall=0
                    self.edges=edges
                    return
                self.blade=[d.x+(d.width if self.parked else self.offset),d.y]
            else:
                self.route=-1
                self.fall=0
                self.parked=False
        self.edges=edges

    def _shed(self, items, y, direction=0, corner=False):
        items=[(px,m) for px,m in items if m>0]
        total=sum(m for _,m in items)
        if total<=0:
            return
        count=min(80,max(1,math.ceil(total/1.4)))
        chunk=total/count
        marks=[]
        acc=0.0
        for px,m in items:
            acc+=m
            marks.append((acc,px))
        for k in range(count):
            target=(k+0.5)/count*total
            px=next((p for c,p in marks if c>=target), marks[-1][1])
            if corner:
                x=px+rand(-2,2)
                yy=y+rand(2,8)
                vx=rand(-0.5,0.5)+direction*rand(0.2,1.2)
                vy=rand(-0.6,0.9)
            else:
                x=px+rand(-3,3)
                yy=y+rand(-2,2)
                vx=rand(-0.8,0.8)
                vy=rand(-1.0,1.0)
            self.add_clump(x,yy,vx,vy,chunk)

    def add_print(self, x, y):
        """Footprints left by Pip on the snow. They fade in a few seconds."""
        if len(self.prints) >= 48:
            del self.prints[:len(self.prints) - 47]
        self.prints.append([x, y, 0])

    def add_clump(self, x, y, vx, vy, mass, r=None):
        if mass<=0:
            return
        if r is None:
            r=min(9.0,max(1.8,1.5+math.sqrt(mass)*2.1))
        else:
            r=min(9.0,max(1.2,r))
        self.clumps.append(Clump(x,y,vx,vy,mass,r,random.randrange(1,1<<30)))

    def avalanche(self):
        if self.config['mode'] != 0:
            return
        for key,d in self.edges.items():
            n=len(d.snow)
            if n<3 or not any(d.snow):
                continue
            limit=14 if key==0 else 7
            changes=[0.0]*n
            unstable=max(d.snow)-min(d.snow)>3.2
            for i,h in enumerate(d.snow if unstable else ()):
                if h<=4.0:
                    continue
                for j in (i-1,i+1):
                    if j<0 or j>=n:
                        continue
                    gap=h-d.snow[j]
                    if gap>3.2:
                        amount=min(0.10*(gap-3.2),0.30,max(0.0,limit-d.snow[j]))
                        if amount>0.001 and self.exposed_bin(key,j) and self.exposed_bin(key,i):
                            changes[i]-=amount
                            changes[j]+=amount
            if any(changes):
                for i,c in enumerate(changes):
                    if c:
                        d.snow[i]=max(0.0,d.snow[i]+c)
            if key!=0 and n>=2:
                for side,h in ((-1,d.snow[0]),(1,d.snow[-1])):
                    if h>4.2 and self.exposed_bin(key,0 if side<0 else n-1):
                        acc=self._drip.get((key,side),0.0)+0.0055*(h-4.2)
                        if acc>=1.0:
                            acc-=1.0
                            take=min(h*0.55,max(0.5,0.4+0.07*h))
                            remaining=take
                            idxs=(0,1) if side<0 else (n-1,n-2)
                            for idx in idxs:
                                if remaining<=1e-9:
                                    break
                                got=min(d.snow[idx],remaining)
                                d.snow[idx]-=got
                                remaining-=got
                            taken=take-remaining
                            if taken>1e-6:
                                edge_x=d.x-2.0 if side<0 else d.x+d.width+2.0
                                self.add_clump(edge_x,d.y+7.0+rand(0,4),side*rand(0.2,0.9),rand(0.15,0.9),taken)
                        self._drip[(key,side)]=acc

    def update_clumps(self):
        for c in self.clumps[:]:
            c.vy=min(30.0,c.vy+0.95)
            old_y=c.y
            c.x+=c.vx
            c.y+=c.vy
            if c.vy>0:
                line,key=self.below(c.x,old_y,c.y,True)
                if key is not None:
                    d=self.edges[key]
                    i=d.index(c.x)
                    c.mass=d.deposit(i,c.mass,lambda j:self.exposed_bin(key,j))
                    if c.mass>1e-8 and key:
                        c.y=d.y+12
                        continue
                    self.clumps.remove(c)
                    continue
            if c.y>self.height()+40 or c.x<-60 or c.x>self.width()+60:
                self.clumps.remove(c)

    def exposed(self,key,x):
        if not key:
            return True
        y=self.edges[key].surface(x)
        # Native frames are front to back. Even a skipped ledge still hides
        # the windows behind its body.
        for other,cover in self.edges.items():
            if other==key:
                break
            if other and cover.x<=x<cover.x+cover.width and cover.y<=y<cover.y+cover.height:
                return False
        return True

    def exposed_bin(self,key,i):
        d=self.edges[key]
        return self.exposed(key,d.x+min(d.width-.5,5*i+2.5))

    def below(self,x,y,end, snow=False,skip=None):
        best=(float('inf'),None)
        for key,d in self.edges.items():
            if d.y>=1 and key!=skip and d.x<=x<d.x+d.width:
                line=d.surface(x)
                if line>=y-0.01 and line<=end+(d.snow[d.index(x)] if snow else 0) and line<best[0]:
                    if not snow or self.exposed(key,x):
                        best=(line,key)
        return best

    def send(self,key=0,x=-5):
        if self.manual:
            self.drive(False)
        self.facing=1
        d=self.edges[key]
        self.blade=[x,d.y]
        self.route=key
        self.parked=False
        self.offset=x-d.x
        self.fall=0

    def target(self,p):
        for key,d in self.edges.items():
            if key and d.x<=p.x()<d.x+d.width and d.y-32<=p.y()<d.y+d.height:
                return key
        return 0

    def truck_box(self):
        x,y=self.blade
        return QRectF(x-(108 if self.facing>0 else 8),y-58,116,58)

    def drive(self,enabled):
        self.jumping=False
        self.manual=enabled
        self.keys.clear()
        if enabled:
            self.parked=False
            self.blade[0]=max(108,min(self.width()-8,self.blade[0]))
            self.blade[1]=max(58,min(self.floor_y(),self.blade[1]))
            if self.route in self.edges:
                self.offset=self.blade[0]-self.edges[self.route].x
            self.drag=None
            self.input.setWindowFlag(Qt.WindowDoesNotAcceptFocus,False)
            self.input.show()
            self.input.raise_()
            self.input.activateWindow()
            self.input.setFocus()
        else:
            self.input.setWindowFlag(Qt.WindowDoesNotAcceptFocus,True)
            if self.blade:
                if self.facing<0:
                    self.blade[0]+=100
                    self.facing=1
                d=self.edges.get(self.route)
                if d and d.x<=self.blade[0]<d.x+d.width:
                    self.offset=self.blade[0]-d.x
                else:
                    self.route=-1
                self.fall=0

    def jump_truck(self):
        if self.manual and self.blade and self.drag!='truck' and self.route in self.edges:
            self.route=-1
            self.jumping=True
            self.fall=-16

    def steer(self):
        dx=int(Qt.Key_Right in self.keys)-int(Qt.Key_Left in self.keys)
        if self.drag=="truck":
            self.jumping=False
            return
        if self.route not in self.edges and not self.jumping:
            self.fall_truck()
            return
        if not dx:
            if self.jumping:
                self.fall_truck()
            return
        if dx and dx!=self.facing:
            self.blade[0]+=100*dx
            self.facing=dx
        self.blade[0]+=dx*5
        left=108 if self.facing>0 else 8
        self.blade[0]=max(left,min(self.width()-116+left,self.blade[0]))
        if self.jumping:
            self.fall_truck()
            return
        x,y=self.blade
        d=self.edges[self.route]
        self.offset=x-d.x
        if self.route and not d.x<=x<d.x+d.width:
            self.route=-1
            self.fall=0
            self.fall_truck()
            return
        self.sweep_blade(d,x,y,dx)

    def sweep_blade(self,d,x,y,dx):
        i=d.index(x)
        mass=d.snow[i]
        d.snow[i]=0
        for b in self.balls[:]:
            if b is not self.drag and abs(b.x-x)<b.radii[0]+7 and y-28<=b.y<=y+12:
                mass+=sum(math.pi*r*r/5 for r in b.radii)
                self.balls.remove(b)
        distance=len(d.snow)-1-i if dx>0 else i
        for step in range(1,distance+1):
            if mass<=0:
                break
            j=i+dx*step
            moved=min(mass,max(0,max(20,MAX_PILE-(step-1)*.85)-d.snow[j]))
            d.snow[j]+=moved
            mass-=moved
        # Spill excess as soon as the advancing pile reaches the edge.
        if mass>0 and d.height:
            edge=d.x+d.width+1 if dx>0 else d.x-1
            self.scatter(max(0,min(self.width()-1,edge)),d.y+1,mass,dx*1.3)
        for step in range(1,min(30,distance)):
            j=i+dx*step
            delta=max(0,(d.snow[j]-d.snow[j+dx]-3)*.5)
            d.snow[j]-=delta
            d.snow[j+dx]+=delta

    def waddle(self):
        if not self.config['penguins']:
            self.birds.clear()
            return
        if len(self.birds)<3 and (not self.birds or self.tick>=self.next_bird):
            choices=[k for k,d in self.edges.items() if d.y>=48 and min(d.x+d.width,self.width())-max(0,d.x)>90]
            key=random.choice(choices[:-1] or choices) if not self.birds else random.choice(choices)
            d=self.edges[key]
            x=rand(max(d.x,0)+25,min(self.width(),d.x+d.width)-25)
            self.birds.append(Penguin(x,d.y,key,x-d.x,random.choice([-1,1])))
            self.next_bird=self.tick+random.randint(130,320)
        for b in self.birds:
            if b is self.drag:
                continue
            b.cool=max(0,b.cool-1)
            d=self.edges.get(b.support)
            if d:
                left=max(0,d.x)+19
                right=min(self.width(),d.x+d.width)-19
                if left>right or d.y<42:
                    b.support=-1
                    continue
                b.x=max(left,min(right,d.x+b.offset))
                depth=d.snow[d.index(b.x)]
                b.slide=max(0,b.slide-1) if depth>0.3 else 0
                if depth>1 and not b.slide and random.random()<.018:
                    b.slide=random.randint(30,65)
                if (b.x<=left and b.face<0) or (b.x>=right and b.face>0):
                    b.face*=-1
                    b.slide=0
                b.x+=b.face*(1.05+2.95*min(1,b.slide/10))
                b.offset=b.x-d.x
                target=d.surface(b.x)-min(depth,20)
                b.y+=.32*(target-b.y) if b.slide and abs(target-b.y)<12 else target-b.y
                if self.blade and not b.cool and self.truck_box().adjusted(-54,-18,54,30).contains(QPointF(b.x,b.y-10)):
                    b.support=-1
                    b.slide=0
                    b.cool=40
                    b.vx=-self.facing*6
                    b.vy=-15
            else:
                b.slide=0
                b.vy=min(32,b.vy+1)
                b.x+=b.vx
                b.vx*=.98
                if b.x<18 or b.x>self.width()-18:
                    b.vx*=-.65
                    b.x=max(18,min(self.width()-18,b.x))
                if b.vx:
                    b.face=1 if b.vx>0 else -1
                line,key=self.below(b.x,b.y,b.y+b.vy)
                if key is not None and b.vy>=0 and line>=42:
                    b.y=line
                    b.support=key
                    b.offset=b.x-self.edges[key].x
                else:
                    b.y=max(40,min(self.floor_y(),b.y+b.vy))
                    if b.y<=40:
                        b.vy=abs(b.vy)*.4

    def fall_truck(self):
        x,y=self.blade
        self.fall=min(32,self.fall+1.6)
        if self.fall<0:
            self.blade[1]=max(min(y,58),y+self.fall)
            return
        line,key=min(((d.y,k) for k,d in self.edges.items()
                      if k and y<d.y<self.floor_y() and d.x<=x<d.x+d.width),
                     default=(self.floor_y(),0))
        if y+self.fall<line:
            self.blade[1]+=self.fall
            return
        self.jumping=False
        self.blade[1]=line
        self.route=key
        self.offset=x-self.edges[key].x
        self.fall=0
        self.parked=False

    def push(self):
        if self.manual:
            self.steer()
            return
        if not self.blade or self.parked or self.drag=='truck':
            return
        x,y=self.blade
        if self.route not in self.edges:
            self.fall_truck()
            return
        d=self.edges[self.route]
        if x>=d.x+d.width:
            if self.route:
                self.sweep_blade(d,x,y,1)
                self.parked=True
                self.blade[0]=d.x+d.width
            elif x>self.width()+115:
                self.blade=None
        elif x>=d.x:
            if d.litter:
                d.litter=[l for l in d.litter if not (x-8<=d.x+l[0]<=x+18)]
            self.sweep_blade(d,x,y,1)
        if self.blade and not self.parked:
            self.blade[0]+=5
            self.offset=self.blade[0]-d.x

    def ball_at(self,p):
        for b in reversed(self.balls):
            for cx,cy,r in ball_centers(b):
                if math.hypot(p.x()-cx,p.y()-cy)<=r+4:
                    return b
            if len(b.radii)>=2:
                for x,y,w,h,ellipse in ball_shapes(b)[len(b.radii):]:
                    if x<=p.x()<=x+w and y<=p.y()<=y+h:
                        return b
        return None

    def press(self,p):
        self.last=QPointF(p)
        self.samples=[(time.monotonic(),QPointF(p))]
        self.drag=next((b for b in reversed(self.birds) if b.box().contains(p)),None)
        if self.drag:
            self.drag.support=-1
            self.drag.slide=0
            return
        hit=self.ball_at(p)
        if hit:
            self.drag=hit
            hit.support=-1
            hit.vx=hit.vy=0
            hit.merge_target=None
            hit.merge_t=0.0
            self.drag_grab=QPointF(hit.x-p.x(),hit.y-p.y())
            self.drag_goal=QPointF(hit.x,hit.y)
            self.drag_vel=(0.0,0.0)
            self.drag_hist=[(time.monotonic(),hit.x,hit.y)]
        elif self.blade and self.truck_box().contains(p):
            self.drag='truck'
            self.drag_goal=None
            self.keys.clear()
            self.truck_press=QPointF(p)
            self.truck_origin=QPointF(*self.blade)
            self.truck_moved=False
            if self.manual:
                self.input.activateWindow()
                self.input.setFocus()
        else:
            self.drag=Ball(p.x(),p.y(),[3])
            self.balls.append(self.drag)
            self.drag_grab=QPointF(0,0)
            self.drag_goal=QPointF(p.x(),p.y())
            self.drag_vel=(0.0,0.0)
            self.drag_hist=[(time.monotonic(),p.x(),p.y())]

    def move_object(self,p):
        if self.drag=='truck':
            if (p-self.truck_press).manhattanLength()>4:
                self.last=QPointF(p)
                self.truck_moved=True
                point=self.truck_origin+p-self.truck_press
                self.blade=[point.x(),point.y()]
            return
        b=self.drag
        if isinstance(b,Penguin):
            delta=p-self.last
            b.x=max(18,min(self.width()-18,b.x+delta.x()))
            b.y=max(40,min(self.floor_y(),b.y+delta.y()))
            self.last=QPointF(p)
            self.samples.append((time.monotonic(),QPointF(p)))
            self.samples=self.samples[-25:]
            return
        if not isinstance(b,Ball) or b not in self.balls:
            return
        self.drag_goal=QPointF(p.x()+self.drag_grab.x(),p.y()+self.drag_grab.y())
        self.last=QPointF(p)
        self.samples.append((time.monotonic(),QPointF(p)))
        self.samples=self.samples[-25:]

    def _collect_snow(self,b,ox,oy,nx,ny):
        dx,dy=nx-ox,ny-oy
        length=max(1,int(math.hypot(dx,dy)))
        mass=((b.radii[0]-3)/12)**2*900
        capacity=900 if self.config['limit_balls'] else math.inf
        if mass>=capacity:
            return
        half=max(2.5,b.radii[0])
        for k in range(0,length+1,3):
            t=k/length
            cx=ox+dx*t
            cy=oy+dy*t
            for d in self.edges.values():
                if not (d.x-half<=cx<d.x+d.width+half):
                    continue
                i0=d.index(cx-half)
                i1=min(len(d.snow)-1,d.index(cx+half))
                hit=False
                for i in range(i0,i1+1):
                    if d.snow[i]>0 and d.y-d.snow[i]-14<=cy<=d.y+14:
                        take=min(d.snow[i],max(0,capacity-mass)/5)
                        mass+=take*5
                        d.snow[i]-=take
                        hit=True
                if hit:
                    break
        b.radii[0]=3+12*math.sqrt(mass/900)
        b._style_key=None

    def _follow_drag(self):
        b=self.drag
        if not isinstance(b,Ball) or b not in self.balls or self.drag_goal is None:
            return
        ox,oy=b.x,b.y
        tx,ty=self.drag_goal.x(),self.drag_goal.y()
        dx,dy=tx-ox,ty-oy
        dist=math.hypot(dx,dy)
        if dist<0.3:
            nx,ny=tx,ty
        else:
            mass=body_mass(b)
            follow=0.20+0.22/(1.0+mass/1000.0)
            max_speed=24.0+6500.0/(mass+120.0)
            move=min(dist*follow,max_speed)
            if move<min(dist,0.35):
                move=min(dist,0.35)
            nx=ox+dx/dist*move
            ny=oy+dy/dist*move
        moved=math.hypot(nx-ox,ny-oy)
        if moved>1e-4:
            if len(b.radii)==1 and self.config['mode']==0:
                self._collect_snow(b,ox,oy,nx,ny)
            b.x,b.y=nx,ny
            b.vx,b.vy=nx-ox,ny-oy
            now=time.monotonic()
            self.drag_hist.append((now,nx,ny))
            self.drag_hist=[h for h in self.drag_hist if now-h[0]<=0.15][-8:]
            self.drag_vel=(nx-ox,ny-oy)
        else:
            b.vx=b.vy=0.0
            self.drag_vel=(0.0,0.0)

    def release(self,p):
        b=self.drag
        # A short drag can start and end between two physics updates.
        if isinstance(b,Ball) and b.radii==[3]:
            if (p-self.last).manhattanLength()>0:
                self.move_object(p)
            self._follow_drag()
        self.drag=None
        if isinstance(b,Penguin):
            now=time.monotonic()
            b.vx=b.vy=0
            b.y=max(40,min(self.floor_y(),b.y))
            for t,old in self.samples:
                if now-t<.09:
                    v=(p-old)/max(.4,(now-t)*30)
                    factor=min(1,48/max(1,math.hypot(v.x(),v.y())))
                    b.vx,b.vy=v.x()*factor,v.y()*factor
                    break
            return
        if b=='truck':
            self.drag=None
            if not self.truck_moved:
                return
            if self.manual:
                self.route=self.target(p)
                self.jumping=False
                self.fall=0
                d=self.edges[self.route]
                left=108 if self.facing>0 else 8
                self.blade=[max(left,min(self.width()-116+left,p.x())),d.y]
                self.offset=self.blade[0]-d.x
                self.input.activateWindow()
                self.input.setFocus()
                return
            self.send(self.target(p),max(0,min(self.width()-1,p.x())))
            return
        self.drag_goal=None
        if not isinstance(b,Ball) or b not in self.balls:
            self.drag_vel=(0.0,0.0)
            return
        if len(b.radii)==1 and b.radii[0]<=3:
            self.cancel_merges_to(b)
            self.balls.remove(b)
            self.drag_vel=(0.0,0.0)
            return
        vx,vy=self.drag_vel
        speed=math.hypot(vx,vy)
        if speed>2.2:
            mass=body_mass(b)
            cap=max(28.0,68.0-math.sqrt(mass)*0.65)
            if speed>cap:
                vx*=cap/speed
                vy*=cap/speed
            b.vx,b.vy,b.thrown=vx,vy,True
            b.support=-1
        else:
            b.vx=b.vy=0.0
            b.thrown=False
        b.cooldown=0
        self.drag_vel=(0.0,0.0)

    def cancel_merges_to(self,target):
        for c in self.balls:
            if c.merge_target is target:
                c.merge_target=None
                c.merge_t=0.0

    def update_settling(self):
        for b in self.balls[:]:
            target=b.merge_target
            if target is None:
                continue
            if target not in self.balls or b not in self.balls:
                b.merge_target=None
                continue
            b.merge_t=min(1.0,b.merge_t+1.0/18.0)
            t=b.merge_t
            e=t*t*(3.0-2.0*t)
            tx=target.x
            ty=target.top()
            b.x=b.merge_x0+(tx-b.merge_x0)*e
            lift=math.sin(t*math.pi)*max(2.0,min(6.0,target.radii[-1]*0.12))
            b.y=b.merge_y0+(ty-b.merge_y0)*e-lift
            b.vx=b.vy=0.0
            b.support=-1
            b.thrown=False
            if t>=1.0:
                if len(target.radii)+len(b.radii)<=4:
                    joint_y=target.top()-b.radii[0]
                    target.radii.extend(b.radii)
                    target.seed=random.randrange(1,1<<30)
                    target._style_key=None
                    target.squash=1.0
                    self.pops.append([target.x,joint_y,0.0,max(10.0,min(26.0,max(target.radii)*0.9))])
                self.balls.remove(b)
                b.merge_target=None

    def _can_stack(self,falling,base):
        if not self.config.get('quirky'):
            if base.radii[-1]<=falling.radii[0] or len(base.radii)+len(falling.radii)>3:
                return False
            if any(part.merge_target is base for part in self.balls):
                return False
        if falling is base or falling is self.drag or len(base.radii)>=4:
            return False
        reserved=len(falling.radii)+sum(len(c.radii) for c in self.balls if c is not falling and c.merge_target is base)
        if len(base.radii)+reserved>4:
            return False
        r=falling.radii[0]
        top_r=base.radii[-1]
        tol=max(12.0,0.35*max(r,top_r))
        if abs(falling.x-base.x)>=tol or falling.vy<0:
            return False
        vtol=max(11.0,0.36*max(r,top_r))+max(0.0,falling.vy)*0.55
        return falling.y-vtol<=base.top()<=falling.y+vtol

    def _start_merge(self,falling,base):
        falling.merge_target=base
        falling.merge_t=0.0
        falling.merge_x0=falling.x
        falling.merge_y0=falling.y
        falling.vx=falling.vy=0.0
        falling.support=-1
        falling.thrown=False
        base.squash=max(base.squash,0.28)
        self.pops.append([base.x,falling.y-falling.radii[0]*0.2,0.0,max(8.0,min(18.0,falling.radii[0]*1.1))])

    def _collide_pair(self,a,b):
        best=None
        cb=body_circles(b)
        for ax,ay,ar in body_circles(a):
            for bx,by,br in cb:
                dx,dy=bx-ax,by-ay
                dist=math.hypot(dx,dy)
                overlap=ar+br-dist
                if overlap>0.02 and (best is None or overlap>best[0]):
                    if dist<1e-5:
                        nx,ny=0.0,1.0
                    else:
                        nx,ny=dx/dist,dy/dist
                    best=(overlap,nx,ny)
        if best is None:
            return
        overlap,nx,ny=best
        inv_a=0.0 if a is self.drag else 1.0/body_mass(a)
        inv_b=0.0 if b is self.drag else 1.0/body_mass(b)
        total=inv_a+inv_b
        if total<=0:
            return
        corr=max(0.0,overlap-0.12)/total*0.85
        a.x-=nx*corr*inv_a
        a.y-=ny*corr*inv_a
        b.x+=nx*corr*inv_b
        b.y+=ny*corr*inv_b
        rvx=b.vx-a.vx
        rvy=b.vy-a.vy
        vn=rvx*nx+rvy*ny
        if vn<0:
            e=0.34 if (len(a.radii)==1 and len(b.radii)==1) else 0.22
            j=-(1.0+e)*vn/total
            a.vx-=j*nx*inv_a
            a.vy-=j*ny*inv_a
            b.vx+=j*nx*inv_b
            b.vy+=j*ny*inv_b
            tx,ty=-ny,nx
            vt=(b.vx-a.vx)*tx+(b.vy-a.vy)*ty
            jt=-vt*0.14/total
            a.vx-=jt*tx*inv_a
            a.vy-=jt*ty*inv_a
            b.vx+=jt*tx*inv_b
            b.vy+=jt*ty*inv_b
        for body,inv in ((a,inv_a),(b,inv_b)):
            if inv>0 and body in self.balls:
                if abs(body.vx)>0.05 or abs(body.vy)>0.05:
                    body.support=-1

    def _shatter(self,other,striker):
        if other not in self.balls:
            return
        power=min(55.0,math.hypot(striker.vx,striker.vy)*0.68+striker.radii[0]*0.18)
        self.cancel_merges_to(other)
        parts=list(other.parts())
        self.balls.remove(other)
        direction=-1 if striker.vx<0 else 1
        factors=[0.8,-0.4,0.35,0.22]
        for i,(cy,rr) in enumerate(parts):
            vx=power*factors[min(i,len(factors)-1)]*direction
            px=other.x+rand(-0.35,0.35)*rr
            self.balls.append(Ball(px,cy+rr,[rr],vx,-power*(0.4+i*0.3),cooldown=25))
        striker.vx*=-0.32
        striker.vy=-power*0.25
        striker.thrown=False
        striker.cooldown=25
        striker.support=-1
        self.pops.append([other.x,other.y-other.radii[0],0.0,max(14.0,min(34.0,other.radii[0]*1.2))])

    def _resolve_collisions(self):
        snapshot=self.balls[:]
        n=len(snapshot)
        for i in range(n):
            a=snapshot[i]
            if a not in self.balls or a.merge_target is not None:
                continue
            for j in range(i+1,n):
                b=snapshot[j]
                if b not in self.balls or b.merge_target is not None:
                    continue
                if a.merge_target is not None:
                    break
                if a.cooldown or b.cooldown:
                    continue
                if a.thrown and b is not self.drag and len(b.radii)>=2 and touching(a,b):
                    self._shatter(b,a)
                    continue
                if b.thrown and a is not self.drag and len(a.radii)>=2 and touching(a,b):
                    self._shatter(a,b)
                    break
                merged=False
                for falling,base in ((a,b),(b,a)):
                    if falling is self.drag:
                        continue
                    if self._can_stack(falling,base):
                        self._start_merge(falling,base)
                        merged=True
                        break
                if merged:
                    if a.merge_target is not None:
                        break
                    continue
                self._collide_pair(a,b)

    def _move_ball(self,b,frac):
        r=b.radii[0]
        b.x+=b.vx*frac
        if b.x<r or b.x>self.width()-r:
            b.vx*=-0.4
            b.x=max(r,min(self.width()-r,b.x))
        y=b.y+b.vy*frac
        if y<2*r:
            y=2*r
            b.vy=abs(b.vy)*0.3
        line,key=self.below(b.x,b.y,y)
        if key is not None and b.vy>=0:
            b.y=line
            b.vx*=0.68 if len(b.radii)==1 else 0.58
            if len(b.radii)>=3 and b.vy>4:
                d=self.edges[key]
                i=d.index(b.x)
                for j in range(max(0,i-3),min(len(d.snow),i+4)):
                    if d.snow[j]:
                        self.scatter(d.x+j*5,line-3,d.snow[j],j-i)
                        d.snow[j]=0
            if len(b.radii)>=2:
                b.squash=max(b.squash,min(0.8,b.vy/14.0))
            if b.vy>7:
                bounce=0.29 if len(b.radii)==1 else 0.18
                limit=11.0 if len(b.radii)==1 else 7.0
                b.vy=-min(limit,b.vy*bounce)
            else:
                b.vy=0
                if abs(b.vx)<0.8:
                    b.vx=0
                    b.support=key
                    b.offset=b.x-self.edges[key].x
                    b.thrown=False
            return
        b.y=min(self.floor_y(),y)

    def pop_ball(self,b):
        if b not in self.balls:
            return
        if self.drag is b:
            self.drag=None
            self.drag_goal=None
            self.drag_vel=(0.0,0.0)
        self.cancel_merges_to(b)
        self.balls.remove(b)
        self.explode_ball(b)
        self._visual_sig=None

    def explode_ball(self,b):
        centers=ball_centers(b)
        mx=sum(c[0] for c in centers)/len(centers)
        my=sum(c[1] for c in centers)/len(centers)
        for cx,cy,r in centers:
            part=math.pi*r*r*0.22
            n=max(3,min(14,int(r*0.42)+3))
            chunk=part*0.50/n
            for _ in range(n):
                a=rand(0,2*math.pi)
                d=r*rand(0.35,0.85)
                dx=cx-mx+math.cos(a)*r*0.55
                dy=cy-my+math.sin(a)*r*0.55
                norm=math.hypot(dx,dy) or 1.0
                spd=rand(2.8,6.2)*(0.85+0.25*min(2.0,r/18.0))
                vx=dx/norm*spd+rand(-0.9,0.9)
                vy=dy/norm*spd-rand(0.8,2.8)
                cr=min(8.5,max(2.0,r*rand(0.16,0.38)))
                self.add_clump(cx+math.cos(a)*d,cy+math.sin(a)*d,
                               vx,vy,chunk*rand(0.6,1.4),cr)
            fn=max(8,min(34,int(r*0.95)+6))
            powder=part*0.50/fn
            for _ in range(fn):
                a=rand(0,2*math.pi)
                d=random.random()*r*0.7
                spd=rand(1.4,7.4)
                self.flakes.append([cx+math.cos(a)*d,cy+math.sin(a)*d,
                                    math.cos(a)*spd,math.sin(a)*spd-rand(0.6,3.0),
                                    rand(0.9,2.9),powder])
        extent=max((math.hypot(cx-mx,cy-my)+r for cx,cy,r in centers),default=b.radii[0])
        self.pops.append([mx,my,0.0,max(18.0,min(90.0,extent*1.8))])
        self.pops.append([mx,my,2.0,max(12.0,min(60.0,extent*1.25))])
        if len(centers)>1:
            cx,cy,r=centers[-1]
            self.pops.append([cx,cy,0.0,max(14.0,r*2.0)])

    def physics(self):
        for ball in self.balls:
            ball.classic=not self.config.get('quirky')
        self._follow_drag()
        self.update_settling()
        for pop in self.pops:
            pop[2]+=1
        self.pops=[p for p in self.pops if p[2]<12]
        active=[]
        for b in self.balls[:]:
            if b is self.drag or b.merge_target is not None:
                continue
            b.cooldown=max(0,b.cooldown-1)
            b.squash*=0.78
            if b.squash<0.02:
                b.squash=0.0
            if b.support in self.edges and b.support!=0 and abs(b.vx)<0.05 and abs(b.vy)<0.05 and not b.thrown:
                d=self.edges[b.support]
                if b.offset<d.width:
                    b.x=d.x+b.offset
                    b.y=d.surface(b.x)
                    continue
            b.support=-1
            b.vy=min(75.0,b.vy+1.55)
            active.append(b)
        maxv=max((math.hypot(b.vx,b.vy) for b in active),default=0.0)
        steps=max(1,min(14,int(math.ceil(maxv/4.0))))
        for _ in range(steps):
            for b in active:
                if b not in self.balls or b is self.drag or b.merge_target is not None:
                    continue
                self._move_ball(b,1.0/steps)
            self._resolve_collisions()

    def sprite(self, key, w, h, paint_fn):
        """Cached pixmap for one decorative particle shape (per device pixel ratio)."""
        dpr = max(1.0, self.devicePixelRatioF())
        full = (key, round(dpr, 2), round(w, 2), round(h, 2))
        pm = self._sprites.get(full)
        if pm is not None:
            return pm
        pm = QPixmap(max(1, int(math.ceil(w*dpr))), max(1, int(math.ceil(h*dpr))))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        qp = QPainter(pm)
        qp.setRenderHint(QPainter.Antialiasing)
        paint_fn(qp, w, h)
        qp.end()
        self._sprites[full] = pm
        return pm

    def weather_target(self, mode=None):
        mode = self.config['mode'] if mode is None else mode
        prof = WEATHER[mode]
        n = self.width()*self.height()*prof['density']*AMOUNT_FACTOR[self.config['amount']]
        return min(prof['cap'], int(n))

    def _sync_mode(self, mode):
        if self._last_mode == mode:
            return
        self._last_mode = mode
        self._wx_rng = random.Random(1000 + mode*37)
        self.rain = []
        self.splashes = []
        self.leaves = []
        self.petals = []
        self.fireflies = []
        self.meteors = []
        self.fog = []
        self.debris = []
        self.bolt = None
        self.flash = 0.0
        self.wind = 0.0
        self.gust_t = 0
        self.bolt_t = int(self._wx_rng.uniform(80, 160))
        self.flakes = [f for f in self.flakes if f[5]]
        if mode not in (3, 4):
            for d in self.edges.values():
                d.litter = []

    def trigger_lightning(self, x=None):
        """Make a new bolt and flash. Does not call the shared hook."""
        w, h = self.width(), self.height()
        if w <= 1 or h <= 1:
            return
        rng = self._wx_rng
        bx = float(x) if x is not None else w*rng.uniform(0.14, 0.86)
        bx = max(w*0.06, min(w*0.94, bx))
        top = h*rng.uniform(0.0, 0.05)
        bottom = h*rng.uniform(0.32, 0.52)
        n = 7
        pts = []
        for i in range(n + 1):
            t = i/n
            px = bx + rng.uniform(-1, 1)*w*0.03*(1.0 - 0.35*t)
            py = top + (bottom - top)*t
            pts.append((px, py))
        branches = []
        for _ in range(rng.randint(1, 2)):
            idx = rng.randint(2, n - 2)
            sx, sy = pts[idx]
            sign = rng.choice((-1, 1))
            bp = [(sx, sy)]
            for j in range(1, 4):
                bp.append((sx + sign*w*0.018*j + rng.uniform(-w*0.006, w*0.006),
                           sy + (bottom - top)*0.085*j))
            branches.append(bp)
        self.bolt = {'pts': pts, 'branches': branches, 'age': 0}
        self.flash = 1.0

    def _decay_wet(self):
        for key in list(self.wet):
            if key not in self.edges:
                self.wet.pop(key, None)
                continue
            v = self.wet[key]*0.992
            if v < 0.02:
                self.wet.pop(key, None)
            else:
                self.wet[key] = v

    def _add_splash(self, x, y, on_window, scale=1.0):
        w, h = self.width(), self.height()
        x = max(2.0, min(w - 2.0, x))
        y = max(2.0, min(h - 2.0, y))
        life = (9 if on_window else 11) + int(scale*4)
        if len(self.splashes) >= 180:
            del self.splashes[:len(self.splashes) - 179]
        self.splashes.append([x, y, 0, life, scale, 1 if on_window else 0])

    def _step_splashes(self):
        for sp in self.splashes:
            sp[2] += 1
        self.splashes = [sp for sp in self.splashes if sp[2] < sp[3]]

    def _step_bolt(self, mode):
        if self.flash > 0.0:
            self.flash *= 0.70
            if self.flash < 0.02:
                self.flash = 0.0
        if self.bolt is not None:
            self.bolt['age'] += 1
            if self.bolt['age'] >= 9:
                self.bolt = None
        if mode != 2:
            return
        ph = (self.gust_t % 240)/240.0
        if 0.12 <= ph <= 0.56:
            self.wind = max(0.0, math.sin(math.pi*(ph - 0.12)/0.44))**1.3
        else:
            self.wind = 0.0
        self.gust_t += 1
        self.bolt_t -= 1
        if self.bolt_t <= 0:
            self.bolt_t = int(self._wx_rng.uniform(150, 260))
            self.trigger_lightning()
            hook = self.on_lightning
            if hook is not None:
                hook(self)

    def _step_debris(self, mode):
        rng = self._wx_rng
        if mode == 2 and self.wind > 0.35 and len(self.debris) < 6 and rng.random() < 0.22*self.wind:
            self.debris.append([self.width() + 12.0,
                                rng.uniform(self.height()*0.12, self.height()*0.72),
                                -rng.uniform(5.5, 9.5)*(0.65 + self.wind),
                                rng.uniform(-1.4, 1.4),
                                rng.uniform(0, math.pi*2),
                                rng.uniform(-0.26, 0.26),
                                rng.uniform(2.8, 5.0),
                                rng.choice(LEAF_TONES)])
        keep = []
        for d in self.debris:
            d[0] += d[2]
            d[1] += d[3] + math.sin(self.tick*0.19 + d[4])*0.55
            d[4] += d[5]
            if -24 < d[0] < self.width() + 40 and -30 < d[1] < self.height() + 30:
                keep.append(d)
        self.debris = keep

    def _step_snow(self, spawn=True):
        """Snow flakes in Snow mode; snow powder (mass) falls in every mode."""
        flakes = self.flakes
        if spawn:
            target = self.weather_target(0)
            n_snow = sum(1 for f in flakes if not f[5])
            # Keep a steady flux from above even when windows stop flakes early.
            self.snow_credit += target * 1.65 / max(1,self.height())
            count=int(self.snow_credit)
            self.snow_credit-=count
            for _ in range(min(count,max(0,target-n_snow))):
                # Use part of the existing snowfall budget at the upwind edge.
                self.side_countdown-=1
                if self.side_countdown<=0:
                    self.side_countdown=self._wx_rng.randint(16,48)
                    x,y=rand(-15,-4),rand(0,self.floor_y()-12)
                else:
                    x,y=rand(0,self.width()),-5
                # Give each falling flake its own drift and sway phase.
                flakes.append([x,y,rand(.09,.50),rand(0,math.tau),rand(1,3.5),0])
        keep = []
        for f in flakes:
            x, y, vx, vy, r, mass = f[:6]
            skipped=f[6] if len(f)>6 else None
            if mass:
                vy = min(26, vy + .85)
                x = max(0, min(self.width() - 1, x + vx))
                end = y + vy
                vx *= .97
            else:
                fall=.85*r
                wave=math.sin(self.tick*(.023+.009*r)+vy)
                x+=fall*((vx or .32)+.23*wave)
                if x-r>self.width():
                    continue
                end=y+fall
            if end > y:
                line, key = self.below(x,y,end,True,skipped)
                # Count first contacts only. Never bypass the floor or a second window.
                if key and not mass and skipped is None:
                    self.ledge_hits+=1
                    if self.ledge_hits%20==0:
                        skipped=key
                        line,key=self.below(x,y,end,True,skipped)
                if key is not None:
                    d = self.edges[key]
                    i = d.index(x)
                    if mass:
                        excess=d.deposit(i,mass,lambda j:self.exposed_bin(key,j))
                        if excess>1e-8 and key:
                            keep.append([x,d.y+12,vx,vy,r,excess])
                    else:
                        for j in range(max(0, i - 2), min(len(d.snow), i + 3)):
                            if not self.exposed_bin(key,j):
                                continue
                            d.snow[j] = max(d.snow[j], min(7 if key else 14, d.snow[j] + r*.055*(3 - abs(i - j))))
                    continue
            if end <= self.height() + 6:
                keep.append([x,end,vx,vy,r,mass,skipped])
        self.flakes = keep

    def _spawn_rain(self, layer, fresh):
        lyr = RAIN_LAYERS[layer]
        rng = self._wx_rng
        w = self.width()
        return [rng.uniform(-0.05*w, w*1.06) if fresh else rng.uniform(0, w*1.02),
                rng.uniform(-20, self.height()) if fresh else -rng.uniform(8, 60),
                layer, rng.uniform(*lyr['len']), rng.uniform(0.88, 1.14)]

    def _step_rain(self, mode):
        target = self.weather_target(mode)
        if len(self.rain) > target:
            del self.rain[target:]
        fresh = not self.rain
        rng = self._wx_rng
        weights = STORM_SHARE if mode == 2 else RAIN_SHARE
        while len(self.rain) < target:
            pick = rng.random()
            if pick < weights[0]:
                layer = 0
            elif pick < weights[0] + weights[1]:
                layer = 1
            else:
                layer = 2
            self.rain.append(self._spawn_rain(layer, fresh))
        base_slant = 0.11 if mode == 1 else 0.26
        wind_bonus = 0.06 if mode == 1 else 0.46
        speed_mode = 1.0 if mode == 1 else STORM_SPEED
        wet_mul = 1.0 if mode == 1 else 1.2
        heavy = 1.0 + 0.22*self.config['amount']
        w, h = self.width(), self.height()
        for drop in self.rain:
            x, y, layer, length, mul = drop
            lyr = RAIN_LAYERS[layer]
            speed = lyr['speed']*speed_mode*mul*(1.0 + 0.20*self.wind*lyr['wind'])
            slant = base_slant + wind_bonus*self.wind*lyr['wind']
            nx, ny = x - slant*speed, y + speed
            if ny > 0:
                line, key = self.below(nx, y, ny, True)
                if key is not None:
                    d = self.edges[key]
                    hit_y = line - d.snow[d.index(nx)]
                    on_win = bool(key)
                    p = lyr['splash']*(1.0 if on_win else 0.45)*heavy
                    if p > 0 and rng.random() < p:
                        self._add_splash(nx, hit_y, on_win, 0.75 + 0.35*lyr['splash'])
                        if on_win:
                            self.wet[key] = min(1.0, self.wet.get(key, 0.0) + (0.035 + 0.075*lyr['splash'])*wet_mul)
                    if on_win or rng.random() < 0.55:
                        drop[0], drop[1] = rng.uniform(0, w*1.04), -rng.uniform(8, 70)
                        continue
            if ny > h + 24 or nx < -30 or nx > w + 30:
                drop[0], drop[1] = rng.uniform(0, w*1.04), -rng.uniform(8, 70)
            else:
                drop[0], drop[1] = nx, ny
        if len(self.splashes) > 180:
            del self.splashes[:len(self.splashes) - 180]

    def add_litter(self, key, x, kind):
        d = self.edges.get(key)
        if d is None:
            return
        i = d.index(x)
        cap = max(4, d.width // 10)
        if len(d.litter) >= cap:
            d.litter.pop(0)
        d.litter.append([max(0.0, min(d.width - 1.0, x - d.x)), float(d.snow[i]), kind,
                         self._wx_rng.randrange(1 << 30)])

    def _step_falling(self, mode):
        group = self.leaves if mode == 3 else self.petals
        target = self.weather_target(mode)
        if len(group) > target:
            del group[target:]
        fresh = not group
        rng = self._wx_rng
        while len(group) < target:
            group.append([rng.uniform(0, self.width()), rng.uniform(0, self.height()) if fresh else -5.0,
                          rng.uniform(1.0, 3.5), 0.0])
        drift, fall = (0.45, 0.85) if mode == 3 else (0.6, 0.7)
        w, h = self.width(), self.height()
        for f in group:
            x, y, r, _ = f
            wave = math.sin(self.tick*.045 + r*8)
            nx = (x + wave*.7 + drift) % w
            ny = min(h + 8.0, y + fall*r)
            if ny > y:
                line, key = self.below(nx, y, ny, True)
                if key is not None:
                    if key:
                        self.add_litter(key, nx, mode)
                    f[0], f[1] = rng.uniform(0, w), -5.0
                    continue
            if ny > h + 6:
                f[0], f[1] = rng.uniform(0, w), -5.0
            else:
                f[0], f[1] = nx, ny

    def _step_fireflies(self):
        target = self.weather_target(5)
        group = self.fireflies
        if len(group) > target:
            del group[target:]
        if not group:
            rng = self._wx_rng
            for _ in range(target):
                group.append([rng.uniform(0, self.width()), rng.uniform(0, self.height()), rng.uniform(1.0, 3.5)])
        w = self.width()
        for f in group:
            wave = math.sin(self.tick*.045 + f[2]*8)
            f[0] = (f[0] + wave*.35) % w

    def _step_meteors(self):
        target = self.weather_target(6)
        group = self.meteors
        if len(group) > target:
            del group[target:]
        rng = self._wx_rng
        if not group:
            for _ in range(target):
                group.append([rng.uniform(0, self.width()), rng.uniform(0, self.height()), rng.uniform(1.0, 3.5)])
        w, h = self.width(), self.height()
        for f in group:
            wave = math.sin(self.tick*.045 + f[2]*8)
            f[0] = (f[0] + wave*.35 - 14) % w
            f[1] += 8*f[2]
            if f[1] > h + 6:
                f[0], f[1] = rng.uniform(0, w), -5.0

    def _step_fog(self, mode):
        target = self.weather_target(mode)
        group = self.fog
        if len(group) > target:
            del group[target:]
        if not group:
            rng = self._wx_rng
            for _ in range(target):
                group.append([rng.uniform(0, self.width()), rng.uniform(0, self.height()), rng.uniform(1.0, 3.5)])
        w = self.width()
        drift = 0.45 if mode == 7 else 0.25
        for f in group:
            wave = math.sin(self.tick*.045 + f[2]*8)
            f[0] = (f[0] + wave*.7 + drift) % w

    def _step_weather(self, mode):
        self._decay_wet()
        self._step_splashes()
        self._step_bolt(mode)
        self._step_debris(mode)
        if mode == 0:
            self._step_snow(True)
        else:
            self._step_snow(False)
        if mode in (1, 2):
            self._step_rain(mode)
        elif mode in (3, 4):
            self._step_falling(mode)
        elif mode == 5:
            self._step_fireflies()
        elif mode == 6:
            self._step_meteors()
        elif mode in (7, 8):
            self._step_fog(mode)

    def brush_snow(self,start,end):
        dx,dy=end.x()-start.x(),end.y()-start.y()
        length=math.hypot(dx,dy)
        if not length or not self.rect().contains(end):
            return
        # Sample the path between frames, disturbing each snow column once.
        steps=min(48,math.ceil(length/5))
        touched=set()
        for step in range(1,steps+1):
            x=start.x()+dx*step/steps
            y=start.y()+dy*step/steps
            if self.blade and self.truck_box().adjusted(-12,-4,12,4).contains(QPointF(x,y)):
                continue
            for key,d in self.edges.items():
                if not d.x<=x<d.x+d.width:
                    continue
                i=d.index(x)
                base=d.surface(x)
                if base-d.snow[i]-4<=y<=base+2:
                    for j in range(max(0,i-2),min(len(d.snow),i+3)):
                        if (key,j) in touched or d.snow[j]<.2:
                            continue
                        touched.add((key,j))
                        take=d.snow[j]*(.48-.12*abs(i-j))
                        if not key:
                            # Preserve the pre-hover target for the next half second.
                            old=self.brushed_floor.get(j,(0,0))[0]
                            self.brushed_floor[j]=(max(old,d.snow[j]),self.tick+15)
                            # Keep a thin base under the pointer for click-and-roll.
                            take=min(take,max(0,d.snow[j]-1.5))
                            if take<=0:
                                continue
                        side=1 if j>i or (j==i and dx>=0) else -1
                        self.scatter(d.x+j*5,base-d.snow[j],take,side*2+max(-3,min(3,dx/8)))
                        d.snow[j]-=take
                    break
                if key and d.y<=y<d.y+d.height and y<self.floor_y()-14:
                    break

    def floor_hit_height(self,i,depth):
        if depth<.2:
            return 0
        recent=self.brushed_floor.get(i,(0,0))[0]
        return max(6,math.ceil(max(depth,recent))+2)

    def floor_press(self,pos,down):
        # macOS may route the initial press to the Dock or the window behind
        # a changing mask. Only start on a new press over actual floor snow.
        previous=self.floor_button
        self.floor_button=down
        if self.drag is not None:
            if isinstance(self.drag,Ball):
                if down:
                    self.move_object(QPointF(pos))
                elif previous:
                    self.release(QPointF(pos))
            return
        if not down or previous is not False or not self.rect().contains(pos):
            return
        floor=self.edges[0]
        if pos.y()>=floor.y or pos.y()<floor.y-48:
            return
        if self.notifications.contains(pos) or QApplication.activeModalWidget():
            return
        widget=QApplication.widgetAt(self.mapToGlobal(pos))
        if widget not in (None,self.input,self):
            return
        if self.blade and self.truck_box().contains(QPointF(pos)):
            return
        if any(b.box().contains(QPointF(pos)) for b in self.birds):
            return
        depth=floor.snow[floor.index(pos.x())]
        snow=floor.y-pos.y()<=self.floor_hit_height(floor.index(pos.x()),depth)
        ball=self.ball_at(QPointF(pos))
        if ball is None and (not snow or self.config['mode']!=0):
            return
        if self.config.get('behind') and ball is None and any(
                k and d.x<=pos.x()<d.x+d.width and d.y<=pos.y()<d.y+d.height
                for k,d in self.edges.items()):
            return
        self.press(QPointF(pos))

    def _animating(self, mode):
        return bool(self.config["lights"] or self.flakes or self.clumps or self.pops or self.prints or self.rain or self.splashes
                    or self.leaves or self.petals or self.fireflies or self.meteors or self.fog
                    or self.debris or self.bolt is not None or self.flash > 0.01 or self.wind > 0.02
                    or any(v > 0.03 for v in self.wet.values()) or bool(self.birds))

    def step(self):
        self.tick+=1
        if self.tick%30==0 and 0 in self.edges:
            fy=self.floor_y()
            if abs(self.edges[0].y-fy)>0.5:
                self.edges[0].y=fy
        mode=self.config['mode']
        self._sync_mode(mode)
        if self.brushed_floor:
            self.brushed_floor={i:t for i,t in self.brushed_floor.items() if t[1]>self.tick}
        position=self.mapFromGlobal(QCursor.pos())
        if sys.platform=="darwin" and not TEST:
            from AppKit import NSEvent
            self.floor_press(position,bool(NSEvent.pressedMouseButtons() & 1))
        if self.pointer is not None and not self.drag and not TEST and mode==0 and not self.floor_button:
            self.brush_snow(self.pointer,position)
        self.pointer=position
        self.push()
        self.physics()
        self.waddle()
        self.avalanche()
        self.update_clumps()
        self._step_weather(mode)
        if self.prints:
            for pr in self.prints:
                pr[2]+=1
            self.prints=[pr for pr in self.prints if pr[2]<420]
        sig=self.visual_signature()
        if self._animating(mode) or sig!=self._visual_sig or getattr(self,"_last_flakes",None):
            self.refresh_frame(sig)
            self._visual_sig=sig
        self.update_input_mask()

    def refresh_frame(self,sig):
        # A changed layout, interaction or weather effect still gets a full paint.
        # In steady snow, invalidate the old and new flake positions plus the lights.
        if (self.config['mode']!=0 or self.balls or self.blade or self.birds
                or self.clumps or self.pops or self.prints or self.wet or self.debris
                or self.splashes or self.flash or self.bolt or len(self.flakes)>160):
            self._last_flakes=None
            self.update()
            return
        dirty=QRegion()
        for x,y,_,_,r,*_ in self.flakes:
            size=math.ceil(r)+2
            dirty|=QRect(int(x)-size,int(y)-size,size*2+1,size*2+1)
        old=getattr(self,'_last_flakes',None)
        self._last_flakes=dirty
        prev=self._visual_sig
        if old is None or prev is None or sig[:3]!=prev[:3] or len(sig[3])!=len(prev[3]):
            self.update()
            return
        dirty=dirty.united(old)
        for before,after in zip(prev[3],sig[3]):
            if before[:5]!=after[:5] or before[6]!=after[6]:
                self.update()
                return
            if before[5]!=after[5]:
                _,x,y,w,_,snow,_=after
                height=math.ceil(max(max(snow),max(before[5])))+4
                dirty|=QRect(int(x)-13,int(y)-height,w+26,height+36)
        if self.config['lights']:
            for key,d in self.edges.items():
                if key:
                    dirty|=QRect(int(d.x)-3,int(d.y)-13,d.width+20,41)
        if not dirty.isEmpty():
            self.update(dirty)

    def visual_signature(self):
        return (self.config['mode'],self.config['lights'],self.config.get('behind'),
                tuple((k,d.x,d.y,d.width,d.height,tuple(d.snow),
                       tuple((round(l[0],1),l[2]) for l in d.litter)) for k,d in self.edges.items()),
                tuple((round(b.x,2),round(b.y,2),b.seed,tuple(b.radii),round(b.squash,3)) for b in self.balls),
                None if self.blade is None else (self.blade[0],self.blade[1]),
                self.drag=='truck',
                tuple((round(b.x,1),round(b.y,1),b.slide) for b in self.birds),
                tuple((round(c.x,1),round(c.y,1),round(c.r,1)) for c in self.clumps),
                tuple((round(p[0],1),round(p[1],1),p[2]) for p in self.pops),
                tuple((k,round(v,2)) for k,v in sorted(self.wet.items())))

    def hit_heights(self,key,d):
        # A flake or penguin moving elsewhere should not rebuild this ridge.
        signature=(tuple(d.snow),None if key else tuple(self.brushed_floor.items()))
        cached=getattr(d,'_hits',None)
        if cached is None or cached[0]!=signature:
            heights=tuple((math.ceil(h) if h>=1 else 0) if key else self.floor_hit_height(i,h)
                          for i,h in enumerate(d.snow))
            d._hits=(signature,heights)
        return d._hits[1]

    def mask_signature(self):
        snow=()
        if self.config['mode']==0:
            snow=tuple((key,int(d.x),int(d.y),d.width,d.height,
                        self.hit_heights(key,d))
                       for key,d in self.edges.items())
        return (self.config['mode']==0,snow,tuple(ball_shapes(b) for b in self.balls),
                tuple(b.box().toAlignedRect().getRect() for b in self.birds),
                None if not self.blade else (int(self.blade[0]),int(self.blade[1]),self.facing))

    def build_mask(self):
        mask=QRegion()
        if self.config['mode']==0:
            occluders=QRegion()
            for key,d in self.edges.items():
                rects=[]
                for i,height in enumerate(self.hit_heights(key,d)):
                    if not height:
                        continue
                    x=int(d.x+i*5)
                    top=int(d.y)-height
                    if rects and rects[-1][0]+rects[-1][2]==x and rects[-1][1]==top and rects[-1][3]==height:
                        prev=rects[-1]
                        rects[-1]=(prev[0],top,prev[2]+5,height)
                    else:
                        rects.append((x,top,5,height))
                if rects:
                    ridge=QRegion()
                    for r in rects:
                        ridge|=QRect(*r)
                    if (key or self.config.get("behind")) and not occluders.isEmpty():
                        ridge=ridge.subtracted(occluders)
                    mask|=ridge
                if key!=0:
                    occluders|=QRect(int(d.x),int(d.y),d.width,d.height)
        for b in self.balls:
            for x,y,w,h,ellipse in ball_shapes(b):
                mask|=QRegion(QRect(x,y,w,h),QRegion.Ellipse if ellipse else QRegion.Rectangle)
        for bird in self.birds:
            mask|=QRegion(bird.box().toAlignedRect())
        if self.blade:
            mask|=self.truck_box().toAlignedRect()
        return mask.intersected(QRegion(self.rect())).subtracted(self.notifications)

    def update_input_mask(self):
        if self.drag:
            return
        offset=self.input.origin_offset()
        sig=(self.mask_signature(),offset,self.input.size(),self.config.get("behind"))
        if sig==self._mask_sig:
            return
        self._mask_sig=sig
        mask=self.build_mask()
        if mask.isEmpty():
            self.input.hide()
        else:
            self.input.setMask(mask.translated(-offset))
            if not self.input.isVisible():
                self.input.show()
                if self.input.origin_offset()!=offset:
                    self.input.setMask(mask.translated(-self.input.origin_offset()))

    def _paint_drop(self, p, x, y, layer, length):
        lyr = RAIN_LAYERS[layer]
        mode = self.config['mode']
        base_slant = 0.11 if mode == 1 else 0.26
        wind_bonus = 0.06 if mode == 1 else 0.46
        slant = base_slant + wind_bonus*self.wind*lyr['wind']
        pm = self.sprite(('drop', layer), lyr['width'], 40.0,
                         lambda qp, w, h, i=layer: paint_rain_drop(qp, w, h, i))
        p.save()
        p.translate(x, y)
        p.rotate(math.degrees(math.atan(slant)))
        p.scale(1.0, length/40.0)
        p.drawPixmap(QPointF(-lyr['width']/2.0, -20.0), pm)
        p.restore()

    def _paint_splashes(self, p):
        for x, y, age, life, s, on_window in self.splashes:
            k = age/max(1, life)
            fade = max(0.0, 1.0 - k)
            if fade <= 0:
                continue
            p.setPen(QPen(QColor(200, 232, 255, int(150*fade)), 1.1, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(x, y + 0.6), (2.6 + 8.5*k)*s, (0.9 + 2.3*k)*s)
            if on_window and age < 5:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(222, 244, 255, int(205*fade)))
                lift = math.sin(math.pi*min(1.0, (age + 0.6)/5.5))
                for dx, h, rr in ((-5.0, 4.5, 1.15), (-1.8, 7.6, 1.3), (2.0, 8.4, 1.25), (5.4, 5.2, 1.1)):
                    p.drawEllipse(QPointF(x + dx*s*0.8*(0.6 + k), y - h*s*lift), rr*s, rr*s)

    def _paint_gusts(self, p):
        w, h = self.width(), self.height()
        span = w + 460
        speed = 18 + 14*self.wind
        for k in range(3):
            x = span - ((self.tick*speed + k*span*0.37) % span) - 230
            y0 = h*(0.16 + 0.23*k)
            path = QPainterPath()
            path.moveTo(x - 190, y0 + 20)
            path.cubicTo(x - 70, y0 - 34*self.wind, x + 60, y0 + 32, x + 200, y0 - 14)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(225, 240, 255, int(min(26, 5 + 20*self.wind))), 18, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(path)
            p.setPen(QPen(QColor(238, 248, 255, int(min(22, 4 + 18*self.wind))), 7, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(path)

    def _paint_bolt(self, p):
        b = self.bolt
        fade = max(0.0, 1.0 - b['age']/9.0)
        if fade <= 0:
            return
        lines = [(b['pts'], 3.0)] + [(br, 1.9) for br in b['branches']]
        p.setBrush(Qt.NoBrush)
        for pts, width in lines:
            poly = QPolygonF([QPointF(px, py) for px, py in pts])
            p.setPen(QPen(QColor(255, 231, 130, int(80*fade)), width*4.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(poly)
            p.setPen(QPen(QColor(255, 252, 228, int(250*fade)), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(poly)

    def paint_lights(self,p,d,visible,bulbs):
        # The same bulb index pulses in sync across windows. Reuse its
        # exact antialiased image for this frame only, including the halo.
        p.setPen(Qt.NoPen)
        scale=p.device().devicePixelRatioF()
        for i in range(d.width//26):
            cx=d.x+13+i*26
            cy=d.y+7+4*math.sin(i)
            left,top=math.floor(cx)-15,math.floor(cy)-15
            if not visible.intersects(QRect(left,top,31,31)):
                continue
            if bulbs is None:
                self.draw_bulb(p,i,cx,cy)
                continue
            if i not in bulbs:
                img=QImage(int(30*scale),int(30*scale),QImage.Format_ARGB32_Premultiplied)
                img.setDevicePixelRatio(scale)
                img.fill(Qt.transparent)
                q=QPainter(img)
                q.setRenderHint(QPainter.Antialiasing)
                q.setPen(Qt.NoPen)
                self.draw_bulb(q,i,cx-left,cy-top)
                q.end()
                bulbs[i]=img
            p.drawImage(QPoint(left,top),bulbs[i])

    def draw_bulb(self,p,i,cx,cy):
        tint=QColor(('#ff424a','#ffce21','#43ddec','#39df73')[i%4])
        pulse=0.76+0.24*math.sin(self.tick/9+i)
        halo=QRadialGradient(cx,cy,14)
        for stop,alpha in ((0,210),(.36,125),(.65,48),(1,0)):
            glow=QColor(tint)
            glow.setAlpha(round(alpha*pulse))
            halo.setColorAt(stop,glow)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx,cy),14,14)
        p.setBrush(tint)
        p.drawEllipse(QPointF(cx,cy),3,4)
        p.setBrush(QColor(255,255,235,215))
        p.drawEllipse(QPointF(cx-.6,cy-1),1.35,1.35)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(),Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.Antialiasing)
        mode=self.config['mode']
        color=QColor({3:'#ff9b30',4:'#ffa2c9',5:'#ffef69'}.get(mode,'white'))
        def dot(x,y,r,c):
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawEllipse(QPointF(x,y),r,r)
        p.save()
        region=QRegion(self.rect())
        repaint=event.region()
        dpr=p.device().devicePixelRatioF()
        bulbs={} if (dpr.is_integer() and len(self.edges)>2 and
                     all(d.x==int(d.x) and d.y==int(d.y) for d in self.edges.values())) else None
        for key,d in self.edges.items():
            # Floor snow and the blade share the foreground, including over a maximized window.
            visible=region if key or self.config.get('behind') else QRegion(self.rect())
            p.setClipRegion(visible)
            if key and self.wet.get(key,0.0)>0.03:
                draw_wet_rim(p,d,self.wet[key])
            if any(d.snow):
                band=QRectF(d.x-12,d.y-max(d.snow)-3,d.width+24,max(d.snow)+33).toAlignedRect()
                if repaint.intersects(band) and (not key or region.intersects(band)):
                    paint_cap(p,d,color,key if isinstance(key,int) else 0)
            if d.litter:
                draw_litter(p,d)
            if key and d.y>=1 and self.config["lights"]:
                band=QRect(int(d.x)-3,int(d.y)-13,d.width+20,41)
                if visible.intersects(band) and repaint.intersects(band):
                    self.paint_lights(p,d,visible.intersected(repaint),bulbs)
            if key:
                region-=QRegion(int(d.x),int(d.y),d.width,d.height)
        p.restore()
        if self.config.get('behind'):
            p.setClipRegion(region)
        if mode==2 and self.wind>0.12:
            self._paint_gusts(p)
        for x,y,r in self.fog:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255,255,255,14))
            p.drawEllipse(QPointF(x,y),r*65,r*15)
        for x,y,layer,length,mul in self.rain:
            self._paint_drop(p,x,y,layer,length)
        self._paint_splashes(p)
        if self.flakes:
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            for flake in self.flakes:
                p.drawEllipse(QPointF(flake[0],flake[1]),flake[4],flake[4])
        for x,y,r,_ in self.leaves:
            dot(x,y,r,color)
        for x,y,r,_ in self.petals:
            dot(x,y,r,color)
        for x,y,r in self.fireflies:
            dot(x,y+math.sin(self.tick*.045+r*8),r,color)
        for x,y,r in self.meteors:
            p.setPen(QPen(QColor(220,237,255,170),1.3))
            p.drawLine(QPointF(x,y),QPointF(x+32,y-6*r))
        for d in self.debris:
            p.save()
            p.translate(d[0],d[1])
            p.rotate(math.degrees(d[4]))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(d[7]))
            p.drawEllipse(QPointF(0,0),d[6],d[6]*0.48)
            p.restore()
        p.setClipping(False)
        for px,py,age in self.prints:
            a=max(0.0,1.0-age/420.0)*0.6
            if a<=0.01:
                continue
            p.save()
            p.translate(px,py)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(105,146,188,int(255*a)))
            p.save();p.translate(-2.0,0.4);p.rotate(10.0);p.drawEllipse(QPointF(0.0,0.0),2.5,1.0);p.restore()
            p.save();p.translate(2.0,0.8);p.rotate(-10.0);p.drawEllipse(QPointF(0.0,0.0),2.5,1.0);p.restore()
            p.restore()
        for c in self.clumps:
            draw_clump(p,c)
        for px,py,age,maxr in self.pops:
            k=min(1.0,max(0.0,age/12.0))
            fade=max(0.0,1.0-k)
            alpha=int(185*fade**1.2)
            if alpha>0:
                rr=maxr*(0.22+0.9*k)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255,255,255,int(55*fade**1.5)))
                p.drawEllipse(QPointF(px,py),rr*0.78,rr*0.62)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(255,255,255,alpha),max(1.0,4.2*fade),Qt.SolidLine,Qt.RoundCap))
                p.drawEllipse(QPointF(px,py),rr,rr*0.8)
        for b in self.balls:
            draw_snowman(p,b)
        if self.flash>0.01 or self.bolt is not None:
            if self.flash>0.01:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(205,228,255,int(min(60,46*self.flash))))
                p.drawRect(self.rect())
            if self.bolt is not None:
                self._paint_bolt(p)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        for bird in self.birds:
            p.save()
            beat=math.sin(self.tick*.52+bird.offset*.025)
            p.translate(bird.x,bird.y)
            p.scale(bird.face,1)
            if bird.slide:
                for i in range(4):
                    t=(self.tick*.085+i*.25)%1
                    dot(-13-t*17,-2-5*math.sin(math.pi*t),1.5-t,QColor(232,249,255,190))
                p.drawPixmap(QRectF(-25,-26,50,28),self.glide,QRectF(self.glide.rect()))
                p.restore()
                continue
            elif bird.support!=-1:
                p.translate(0,-abs(beat)*2)
                p.rotate(beat*7)
            else:
                p.rotate(max(-35,min(35,bird.vy*1.5)))
            p.drawPixmap(QRectF(-18,-40,36,40),self.penguin,QRectF(self.penguin.rect()))
            p.restore()
        if self.blade:
            x,y=self.blade
            if self.drag=='truck':
                point=self.last
                d=self.edges[self.target(point)]
                p.setPen(QPen(QColor('cyan'),3))
                p.drawLine(QPointF(point.x(),d.y-2),QPointF(d.x+d.width if self.facing>0 else d.x,d.y-2))
            p.save()
            if self.facing<0:
                p.translate(2*x,0)
                p.scale(-1,1)
            p.drawPixmap(QRectF(x-108,y-58,116,58),self.truck,QRectF(self.truck.rect()))
            p.restore()
        # Clear after every effect, including those that reset the painter clip.
        if not self.notifications.isEmpty():
            p.setClipRegion(self.notifications)
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(self.rect(),Qt.transparent)
        p.end()


def detect_horizontal_lines(image, sx, sy, sw, sh, work_bottom=None, max_lines=12):
    """Find long horizontal UI edges (dividers, box borders, bars) in a screen image."""
    if image is None or image.isNull() or sw <= 0 or sh <= 0:
        return []
    aw = 360
    ah = max(20, int(round(aw * sh / sw)))
    if ah > 420:
        ah = 420
        aw = max(20, int(round(ah * sw / sh)))
    scaled = image.scaled(aw, ah, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
    w, h = scaled.width(), scaled.height()
    if w < 8 or h < 6:
        return []
    bpl = scaled.bytesPerLine()
    data = bytes(scaled.constBits())
    lum = []
    for y in range(h):
        base = y * bpl
        row = [0] * w
        for x in range(w):
            i = base + x * 4
            row[x] = (data[i + 2] * 77 + data[i + 1] * 150 + data[i] * 29) >> 8
        lum.append(row)
    min_run = max(12, int(w * 0.10))
    cands = []
    for y in range(1, h - 1):
        runs = []
        start = -1
        gap = 0
        for x in range(w):
            if abs(lum[y][x] - lum[y + 1][x]) >= 3:
                if start < 0:
                    start = x
                gap = 0
            elif start >= 0:
                gap += 1
                if gap > 2:
                    end = x - gap
                    if end - start + 1 >= min_run:
                        runs.append((start, end))
                    start = -1
                    gap = 0
        if start >= 0:
            end = w - 1 - gap if gap else w - 1
            if end - start + 1 >= min_run:
                runs.append((start, end))
        for x0, x1 in runs:
            span = x1 - x0 + 1
            row_y, row_n = lum[y], lum[y + 1]
            active = sum(1 for x in range(x0, x1 + 1) if abs(row_y[x] - row_n[x]) >= 3)
            if active >= 0.75 * span:
                cands.append([y, x0, x1])
    merged = []
    for y, x0, x1 in sorted(cands, key=lambda q: -(q[2] - q[1])):
        for m in merged:
            if abs(m[0] / m[3] - y) <= 2.5 and min(m[2], x1) - max(m[1], x0) > 0.5 * min(m[2] - m[1], x1 - x0):
                m[0] += y
                m[3] += 1
                m[1] = min(m[1], x0)
                m[2] = max(m[2], x1)
                break
        else:
            merged.append([float(y), x0, x1, 1])
    full = image.convertToFormat(QImage.Format.Format_RGB32)
    fw, fh = full.width(), full.height()
    fbpl = full.bytesPerLine()
    fdata = bytes(full.constBits())
    if fw < 8 or fh < 4:
        return []
    fx, fy = fw / sw, fh / sh
    scale_x = sw / w
    scale_y = sh / h
    min_w = max(70.0, sw * 0.08)
    out = []
    for ysum, x0, x1, count in sorted(merged, key=lambda m: -(m[2] - m[1])):
        y_local = (ysum / count + 0.5) * scale_y
        if y_local < 24 or y_local > sh - 12:
            continue
        gx = sx + x0 * scale_x
        gy = sy + y_local
        gw = (x1 - x0 + 1) * scale_x
        if gw < min_w:
            continue
        if work_bottom is not None and gy > work_bottom - 8:
            continue
        px0 = int(max(0.0, (gx - sx) * fx))
        px1 = int(min(float(fw), (gx + gw - sx) * fx))
        if px1 - px0 < 24:
            continue
        py = int((gy - sy) * fy)
        step = 2
        n = max(1, (px1 - px0) // step)
        need = max(8, int(n * 0.45))
        found_y = None
        order = []
        for off in (0, -1, 1, -2, 2):
            r = py + off
            if 0 <= r < fh - 1 and r not in order:
                order.append(r)
        for r in order:
            b1 = r * fbpl
            b2 = (r + 1) * fbpl
            run = best = gap = 0
            col = 0
            x = px0
            while col < n:
                i1 = b1 + x * 4
                i2 = b2 + x * 4
                l1 = (fdata[i1 + 2] * 77 + fdata[i1 + 1] * 150 + fdata[i1] * 29) >> 8
                l2 = (fdata[i2 + 2] * 77 + fdata[i2 + 1] * 150 + fdata[i2] * 29) >> 8
                if abs(l1 - l2) >= 10:
                    run += 1 + gap
                    gap = 0
                    if run > best:
                        best = run
                else:
                    gap += 1
                    if gap > 2:
                        run = 0
                        gap = 0
                if best + (n - col - 1) < need:
                    break
                col += 1
                x += step
            if best >= need:
                found_y = (r + 1) / fy
                break
        if found_y is None:
            continue
        out.append((gx, sy + found_y, gw))
        if len(out) >= max_lines:
            break
    return out


class PipWorld:
    """Adapter between the tiny great tit and the live Flurry desktop and snowballs."""
    def __init__(self, scenes, config, paused_fn):
        self.scenes = scenes
        self.config = config
        self.paused_fn = paused_fn
        self.actor = None
        self.on_click = lambda: None
        self.on_grab = lambda: None
        self.on_knocked = lambda: None
        self._line_state = {}

    def scene_at(self, gx, gy):
        for s in self.scenes:
            r = s.geometry()
            if r.left() <= gx < r.right() and r.top() <= gy < r.bottom():
                return s
        if not self.scenes:
            return None
        return min(self.scenes, key=lambda s: abs(s.geometry().center().x() - gx)
                   + abs(s.geometry().center().y() - gy))

    def ref_scene(self, ref):
        if ref is not None:
            return self.scene_at(ref[0], ref[1])
        return self.scenes[0] if self.scenes else None

    def screen_rect(self, gx, gy):
        s = self.scene_at(gx, gy)
        return s.geometry() if s is not None else None

    def cursor(self):
        p = QCursor.pos()
        return float(p.x()), float(p.y())

    def mode(self):
        return int(self.config.get('mode', 0))

    def ground_spawn(self):
        """Snow point where Pip first appears: right of centre on the main screen."""
        if not self.scenes:
            return 0.0, 0.0
        s = self.scenes[0]
        r = s.geometry()
        gx = r.left() + r.width() * 0.72
        gy = self.ground_top(gx, (gx, r.center().y()))
        if gy is None:
            gy = float(r.bottom() - 28)
        return float(gx), float(gy)

    def _perch_line(self, s, key):
        """Return (ridge, global top y, is_bottom) for a perch key, or None."""
        if isinstance(key, tuple):
            if len(key) != 2 or key[0] != 'b':
                return None
            d = s.edges.get(key[1])
            if d is None:
                return None
            return d, float(s.y() + d.y + d.height), True
        d = s.edges.get(0 if key is None else key)
        if d is None:
            return None
        return d, float(s.y() + d.y), False

    def _screen_lines(self, s, force=False):
        """Detect and track horizontal UI lines on a screen (cached ~1 s)."""
        now = time.monotonic()
        entry = self._line_state.get(id(s))
        if entry is not None and not force and now - entry['t'] < 1.5:
            return entry['lines']
        if entry is None:
            entry = {'t': 0.0, 'lines': [], 'next': 1}
            self._line_state[id(s)] = entry
        entry['t'] = now
        try:
            pix = s.screen.grabWindow(0)
            image = pix.toImage() if pix is not None and not pix.isNull() else None
            work_bottom = s.y() + s.floor_y()
            found = detect_horizontal_lines(image, s.x(), s.y(), s.width(), s.height(), work_bottom)
        except Exception:
            found = []
        old = entry['lines']
        used = set()
        updated = []
        for gx, gy, gw in found:
            best = None
            for i, ln in enumerate(old):
                if i in used:
                    continue
                ov = min(ln['x'] + ln['w'], gx + gw) - max(ln['x'], gx)
                if abs(ln['y'] - gy) <= 8.0 and ov >= 0.5 * min(ln['w'], gw):
                    best = i
                    break
            if best is not None:
                used.add(best)
                ln = old[best]
                ln['x'], ln['y'], ln['w'] = gx, gy, gw
                ln['seen'] = now
                updated.append(ln)
            else:
                updated.append({'id': entry['next'], 'x': gx, 'y': gy, 'w': gw, 'seen': now, 'h': 18})
                entry['next'] += 1
        for i, ln in enumerate(old):
            if i not in used and now - ln['seen'] < 3.0:
                updated.append(ln)
        updated.sort(key=lambda ln: -ln['w'])
        entry['lines'] = updated[:14]
        return entry['lines']

    def _line_at(self, s, key):
        if not (isinstance(key, tuple) and key and key[0] == 'h'):
            return None
        for ln in self._screen_lines(s):
            if ln['id'] == key[1]:
                return ln
        return None

    def perches(self, ref):
        s = self.ref_scene(ref)
        if s is None:
            return []
        sx, sy = s.x(), s.y()
        rect = s.geometry()
        out = []
        for key, d in s.edges.items():
            if key == 0:
                continue
            out.append({'key': key, 'x': sx + d.x, 'y': sy + d.y, 'w': d.width, 'h': d.height,
                        'weight': 1.0})
            bottom = sy + d.y + d.height
            if bottom < rect.bottom() - 20.0 and bottom > rect.top() + 30.0:
                out.append({'key': ('b', key), 'x': sx + d.x, 'y': bottom, 'w': d.width,
                            'h': d.height, 'weight': 0.55})
        for ln in self._screen_lines(s):
            out.append({'key': ('h', ln['id']), 'x': ln['x'], 'y': ln['y'], 'w': ln['w'],
                        'h': ln.get('h', 18), 'weight': 0.42})
        return out

    def perch_info(self, key, ref):
        s = self.ref_scene(ref)
        if s is None or key is None:
            return None
        if isinstance(key, tuple) and key and key[0] == 'h':
            ln = self._line_at(s, key)
            if ln is None:
                return None
            return {'x': ln['x'], 'y': ln['y'], 'w': ln['w'], 'h': ln.get('h', 18)}
        hit = self._perch_line(s, key)
        if hit is None:
            return None
        d, line, is_bottom = hit
        return {'x': s.x() + d.x, 'y': line, 'w': d.width, 'h': d.height}

    def _top(self, key, gx, ref):
        s = self.ref_scene(ref)
        if s is None:
            return None
        d = s.edges.get(0 if key is None else key)
        if d is None:
            return None
        lx = gx - s.x()
        if not (d.x <= lx < d.x + d.width):
            if key is None:
                lx = max(d.x, min(d.x + d.width - 1.0, lx))
            else:
                return None
        i = max(0, min(len(d.snow) - 1, d.index(lx)))
        return float(s.y() + d.y - d.snow[i])

    def perch_top(self, key, gx, ref):
        if key is None:
            return None
        if isinstance(key, tuple) and key and key[0] == 'h':
            ln = self._line_at(self.ref_scene(ref), key) if self.ref_scene(ref) is not None else None
            return None if ln is None else float(ln['y'])
        if isinstance(key, tuple):
            s = self.ref_scene(ref)
            hit = self._perch_line(s, key) if s is not None else None
            return None if hit is None else hit[1]
        return self._top(key, gx, ref)

    def ground_top(self, gx, ref):
        return self._top(None, gx, ref)

    def support_line(self, gx, prev_center_y, new_center_y, r, ref):
        s = self.ref_scene((gx, ref[1] if ref is not None else prev_center_y))
        if s is None:
            return None
        lx = gx - s.x()
        best = None
        for key, d in s.edges.items():
            if not (d.x <= lx < d.x + d.width):
                continue
            i = max(0, min(len(d.snow) - 1, d.index(lx)))
            top = float(s.y() + d.y - d.snow[i])
            if top >= prev_center_y + r - 1.5 and top <= new_center_y + r + 0.5:
                if best is None or top < best[0]:
                    best = (top, None if key == 0 else key)
            if key != 0:
                bottom = float(s.y() + d.y + d.height)
                if bottom < s.y() + s.height() - 20.0 and bottom >= prev_center_y + r - 1.5 and bottom <= new_center_y + r + 0.5:
                    if best is None or bottom < best[0]:
                        best = (bottom, ('b', key))
        for ln in self._screen_lines(s):
            if ln['x'] <= gx < ln['x'] + ln['w'] and prev_center_y + r - 1.5 <= ln['y'] <= new_center_y + r + 0.5:
                if best is None or ln['y'] < best[0]:
                    best = (float(ln['y']), ('h', ln['id']))
        return best

    def add_print(self, gx, gy):
        """Tiny footprints, only on snow (window ledges or ground)."""
        s = self.scene_at(gx, gy)
        if s is None:
            return
        lx = gx - s.x()
        gy_local = gy - s.y()
        for key, d in s.edges.items():
            if d.x <= lx < d.x + d.width:
                i = max(0, min(len(d.snow) - 1, d.index(lx)))
                if d.snow[i] > 0.35 and abs(gy_local - (d.y - d.snow[i])) < 4.0:
                    s.add_print(lx, gy_local)
                    return

    def ball_hit_at(self, gx, gy, radius):
        for s in self.scenes:
            r = s.geometry()
            if not (r.left() - 80 <= gx <= r.right() + 80 and r.top() - 80 <= gy <= r.bottom() + 80):
                continue
            sx, sy = s.x(), s.y()
            for b in s.balls:
                if b is s.drag or b.merge_target is not None or b.cooldown > 0:
                    continue
                speed = math.hypot(b.vx, b.vy)
                if not b.thrown and speed < 5.0:
                    continue
                for cx, cy, br in ball_centers(b):
                    bx, by = sx + cx, sy + cy
                    if math.hypot(gx - bx, gy - by) <= radius + br * 0.8:
                        return 1 if gx >= bx else -1
        return 0


def test(scene,fixture):
    assert not scene.truck.isNull()
    if sys.platform=='darwin':
        import objc
        view=objc.objc_object(c_void_p=int(fixture.winId()))
        number=view.window().windowNumber()
    else:
        number=int(fixture.winId())
    assert any(row[0]==number for row in frames(True)), 'native window missing'
    if sys.platform=='darwin':
        from AppKit import NSStatusWindowLevel
        overlay=objc.objc_object(c_void_p=int(scene.winId())).window()
        assert overlay.level()>=NSStatusWindowLevel and overlay.ignoresMouseEvents()
    scene.config['limit_balls']=False
    scene.config['quirky']=True
    scene.reset()
    assert not scene.penguin.isNull()
    scene.edges[1]=Ridge(100,160,300,120)
    scene.edges[2]=Ridge(230,340,350,120)
    scene.edges[1].snow=[7.]*60
    scene.send(1,200)
    for _ in range(45):
        scene.push()
    assert scene.parked and scene.edges[1].snow[:20]==[7.]*20
    scene.config['mode']=9
    for _ in range(80):
        scene.step()
    assert abs(sum(scene.edges[2].snow)-280)<.001
    scene.reset()
    scene.config['mode']=0
    scene.edges[1]=Ridge(100,240,520,120)
    scene.edges[1].snow=[8.]*104
    scene.press(QPointF(130,236))
    scene.move_object(QPointF(270,236))
    for _ in range(30):
        scene.physics()
        if abs(scene.drag.x-270)<1:
            break
    assert scene.drag.radii[0]>15 and scene.edges[1].snow[8]==0
    scene.release(QPointF(270,236))
    scene.balls=[Ball(350,240,[15]),Ball(350,213,[10])]
    for _ in range(20):
        scene.physics()
    assert len(scene.balls)==1 and len(scene.balls[0].radii)==2
    scene.balls.append(Ball(350,195,[6]))
    for _ in range(20):
        scene.physics()
    assert len(scene.balls)==1 and len(scene.balls[0].radii)==3
    scene.balls.append(Ball(305,220,[6],65,0,thrown=True))
    scene.physics()
    assert len(scene.balls)==4
    for _ in range(15):
        scene.step()
    for mode in range(10):
        scene.config['mode']=mode
        scene.flakes=[]
        scene.step()
        assert not scene.grab().isNull()
    scene.reset()
    scene.edges[8]=Ridge(50,200,600,100)
    scene.edges[8].snow=[7.]*120
    bird=Penguin(250,193,8,200,1,slide=35)
    scene.birds=[bird]
    scene.waddle()
    assert bird.x==254 and not scene.glide.isNull()
    scene.grab()
    scene.send(8,230)
    scene.waddle()
    assert bird.vy<0 and bird.support==-1
    scene.press(QPointF(bird.x,bird.y-12))
    scene.move_object(QPointF(400,130))
    scene.release(QPointF(400,130))
    assert bird.vx>0
    from PySide6.QtGui import QMouseEvent, QKeyEvent
    from PySide6.QtCore import QEvent
    def double_click():
        point=scene.truck_box().center()-QPointF(scene.input.origin_offset())
        scene.input.mouseDoubleClickEvent(QMouseEvent(QEvent.MouseButtonDblClick,point,point,Qt.LeftButton,Qt.LeftButton,Qt.NoModifier))
    double_click()
    assert scene.manual
    scene.input.keyPressEvent(QKeyEvent(QEvent.KeyPress,Qt.Key_Right,Qt.NoModifier))
    assert scene.blade[0]==235 and scene.edges[8].snow[37]==0
    scene.keys.clear()
    scene.keys.add(Qt.Key_Left)
    for _ in range(80+scene.height()//30):
        if scene.manual:
            scene.steer()
    assert scene.manual and scene.truck_box().left()==0
    scene.keys.clear()
    scene.edges[9]=Ridge(150,360,400,100)
    scene.press(scene.truck_box().center())
    scene.move_object(QPointF(322,375))
    scene.release(QPointF(322,375))
    assert scene.manual and scene.blade==[322,360]
    for key in (Qt.Key_Down,):
        scene.input.keyPressEvent(QKeyEvent(QEvent.KeyPress,key,Qt.NoModifier))
        assert not scene.keys and scene.blade==[322,360]
    scene.input.keyPressEvent(QKeyEvent(QEvent.KeyPress,Qt.Key_Left,Qt.NoModifier))
    assert scene.blade==[317,360]
    double_click()
    assert not scene.manual and scene.blade
    scene.push()
    assert scene.route==9
    scene.grab()
    scene.input.grab()
    assert to_local(2920,150,300,200,1920,0,2.0)==(500.0,75.0,150,100)
    class BadStore:
        def value(self,key,default,type=None):
            return {'mode':99,'amount':-1,'lights':'bad','behind':None,'penguins':'nope','match':'nope','mascot':None}.get(key,default)
    assert load_config(BadStore())=={'mode':0,'amount':1,'lights':False,'behind':False,'penguins':True,'match':False,'mascot':True,'calm':False,'bird':True,'quirky':False,'limit_balls':True}
    ini_path=Path(tempfile.gettempdir())/f'flurry-test-{os.getpid()}.ini'
    store=QSettings(str(ini_path),QSettings.IniFormat)
    store.clear()
    store.setValue('mode',99);store.setValue('amount',-1);store.setValue('lights',True);store.setValue('behind',False)
    store.sync()
    assert load_config(store)=={'mode':0,'amount':1,'lights':True,'behind':False,'penguins':True,'match':False,'mascot':True,'calm':False,'bird':True,'quirky':False,'limit_balls':True}
    store.clear();store.sync();del store
    try:
        ini_path.unlink()
    except OSError:
        pass
    lock_path=Path(tempfile.gettempdir())/f'flurry-lock-test-{os.getpid()}.lock'
    held=QLockFile(str(lock_path));assert held.tryLock(0)
    assert acquire_lock(lock_path) is None
    held.unlock()
    got=acquire_lock(lock_path);assert got is not None;got.unlock()
    scene.reset();scene.config['mode']=0
    if scene.width()>500 and scene.height()>400:
        scale=1 if sys.platform=='darwin' else scene.screen.devicePixelRatio()
        ox,oy=native_origin(scene.screen)
        scene.sync([(987654,int(ox+100*scale),int(oy+150*scale),int(300*scale),int(120*scale))])
        d=scene.edges.get(987654)
        assert d is not None and abs(d.x-100)<2 and abs(d.y-150)<2 and abs(d.width-300)<=2 and abs(d.height-120)<=2
    scene.reset();scene.drag=None;scene.balls=[];scene.blade=None;scene.config['mode']=0
    scene.edges={0:Ridge(0,scene.height(),scene.width(),0)}
    scene.balls=[Ball(400,400,[15])]
    mask=scene.build_mask()
    assert mask.contains(QPoint(400,385))
    assert not mask.contains(QPoint(383,362))
    scene.balls=[]
    front=Ridge(100,250,120,200)
    back=Ridge(100,300,300,100)
    back.snow=[7.]*len(back.snow)
    scene.edges={1:front,2:back,0:scene.edges[0]}
    mask=scene.build_mask()
    assert not mask.contains(QPoint(150,295))
    assert mask.contains(QPoint(300,295))
    scene.edges={0:scene.edges[0]}
    scene.blade=[500,320];scene.parked=True;scene.route=0
    mask=scene.build_mask()
    shifted=QRegion(scene.truck_box().toAlignedRect())
    assert not shifted.isEmpty() and shifted.subtracted(mask).isEmpty()
    scene.blade=None;scene.balls=[];scene._mask_sig=None
    scene.update_input_mask()
    assert not scene.input.isVisible()
    scene.balls=[Ball(400,400,[15])]
    scene._mask_sig=None
    scene.update_input_mask()
    assert scene.input.isVisible() and scene.input.mask().contains(QPoint(400,385)-scene.input.origin_offset())
    scene.input.hide()
    sig=scene.visual_signature()
    assert sig==scene.visual_signature()
    entry=outlook_from_open_meteo({'current':{'weather_code':71,'precipitation':0.8,'snowfall':0.8,'wind_gusts_10m':10,'temperature_2m':-1.2}})
    assert entry.mode==0 and entry.amount==1 and 'snow' in entry.label.lower() and entry.temperature==-1.2
    entry=outlook_from_open_meteo({'current':{'weather_code':95,'precipitation':12.0,'wind_gusts_10m':30,'temperature_2m':15}})
    assert entry.mode==2 and entry.amount==2
    entry=outlook_from_open_meteo({'current':{'weather_code':61,'precipitation':3.0,'wind_gusts_10m':80}})
    assert entry.mode==2 and entry.amount==2 and entry.label=='Windy rain'
    entry=outlook_from_open_meteo({'current':{'weather_code':0,'precipitation':0}})
    assert entry.mode==9
    entry=outlook_from_open_meteo({'current':{'weather_code':3,'cloud_cover':100,'temperature_2m':5}})
    assert entry.mode==8
    entry=outlook_from_open_meteo({})
    assert entry.mode==8
    places=parse_places({'results':[{'name':'Madrid','latitude':40.4165,'longitude':-3.70256,'country':'Spain','admin1':'Madrid'},{'name':'','latitude':0,'longitude':0},{'name':'Bad','latitude':999,'longitude':0}]})
    assert len(places)==1 and place_text(places[0])=='Madrid, Spain'
    assert parse_place(json.dumps(places[0]))==places[0]
    assert parse_place('not json') is None and parse_place('{"name":"x","latitude":999,"longitude":0}') is None
    assert 'latitude=40.4165' in forecast_url(places[0]).toString() and 'weather_code' in forecast_url(places[0]).toString()
    assert 'name=Madrid' in geocode_url('Madrid').toString()
    scene.reset();scene.config['mode']=0;scene.flakes=[];scene.clumps=[]
    scene.drag=None;scene.balls=[];scene.blade=None
    scene.edges={1:Ridge(60,240,720,120),0:scene.edges[0]}
    scene.edges[1].snow=[8.]*len(scene.edges[1].snow)
    scene.press(QPointF(90,236))
    scene.move_object(QPointF(660,236))
    for _ in range(90):
        scene.physics()
        if abs(scene.drag.x-660)<1:
            break
    assert scene.drag.radii[0]>15
    big=scene.drag
    assert ball_style(big) is ball_style(big)
    scene.release(QPointF(660,236))
    scene.reset();scene.config['mode']=0;scene.flakes=[]
    scene.balls=[];scene.blade=None;scene.drag=None
    scene.edges={1:Ridge(200,150,320,120),2:Ridge(240,380,420,120),0:scene.edges[0]}
    upper=scene.edges[1];lower=scene.edges[2]
    upper.snow=[0.0]*len(upper.snow)
    upper.snow[0]=9.0;upper.snow[-1]=9.0
    lower.snow=[0.0]*len(lower.snow)
    initial=sum(upper.snow)+sum(lower.snow)+sum(scene.edges[0].snow)
    def snow_total():
        return sum(sum(d.snow) for d in scene.edges.values())+sum(c.mass for c in scene.clumps)
    saw_clump=False
    for _ in range(240):
        scene.avalanche()
        scene.update_clumps()
        if scene.clumps:
            saw_clump=True
        assert abs(snow_total()-initial)<1e-3
    assert saw_clump and sum(lower.snow)+sum(scene.edges[0].snow)>0
    scene.reset();scene.config['mode']=0;scene.flakes=[];scene.balls=[];scene.blade=None;scene.drag=None
    scene.edges={1:Ridge(100,400,500,100),0:scene.edges[0]}
    scene.balls=[Ball(300,400,[24])]
    scene.physics()
    scene.balls.append(Ball(300,356,[8]))
    scene.physics()
    assert len(scene.balls)==2 and scene.balls[1].merge_target is scene.balls[0]
    for _ in range(18):
        scene.physics()
    assert len(scene.balls)==1 and scene.balls[0].radii==[24,8]
    scene.balls.append(Ball(300,342,[5]))
    for _ in range(22):
        scene.physics()
    assert len(scene.balls)==1 and scene.balls[0].radii==[24,8,5]
    scene.balls.append(Ball(300,333,[4]))
    for _ in range(22):
        scene.physics()
    assert len(scene.balls)==1 and scene.balls[0].radii==[24,8,5,4]
    scene.balls.append(Ball(300,326,[4]))
    for _ in range(6):
        scene.physics()
    assert all(len(x.radii)<5 for x in scene.balls)
    man=scene.balls[0]
    shapes_a=ball_shapes(man)
    style_a=ball_style(man)
    assert shapes_a==ball_shapes(man) and style_a==ball_style(man)
    assert not scene.grab().isNull()
    scene.edges={1:Ridge(50,400,700,180),0:scene.edges[0]}
    scene.balls=[Ball(150,400,[15,10,6]),Ball(300,400,[12,10]),Ball(470,400,[30,20,10,8])]
    scene.config['mode']=9;scene.flakes=[]
    assert not scene.grab().isNull()
    mask=scene.build_mask()
    for ball in scene.balls:
        for cx,cy,rr in ball_centers(ball):
            assert mask.contains(QPoint(int(cx),int(cy)))
    scene.config['mode']=0
    scene.reset();scene.config['mode']=0;scene.flakes=[];scene.clumps=[];scene.pops=[]
    scene.balls=[];scene.drag=None;scene.blade=None
    scene.edges={0:Ridge(0,scene.height(),scene.width(),0)}
    a=Ball(200,300,[15],11,0);b=Ball(270,300,[10],-9,0)
    scene.balls=[a,b]
    for _ in range(10):
        scene.physics()
    assert a in scene.balls and b in scene.balls and a.x<b.x
    ca,cb=body_circles(a)[0],body_circles(b)[0]
    assert math.hypot(ca[0]-cb[0],ca[1]-cb[1])>=15+10-2.5
    assert b.vx-a.vx>0
    scene.reset();scene.config['mode']=0;scene.flakes=[];scene.clumps=[];scene.pops=[]
    scene.balls=[];scene.drag=None;scene.blade=None
    scene.edges={1:Ridge(120,360,620,120),0:scene.edges[0]}
    left=Ball(200,360,[16]);right=Ball(330,360,[12])
    scene.balls=[left,right]
    for _ in range(4):
        scene.physics()
    scene.press(QPointF(200,344))
    scene.move_object(QPointF(420,344))
    for _ in range(40):
        scene.physics()
        if abs(scene.drag.x-420)<1:
            break
    assert right in scene.balls and right.x>338 and left is scene.drag
    c1,c2=body_circles(left)[0],body_circles(right)[0]
    assert math.hypot(c1[0]-c2[0],c1[1]-c2[1])>=16+12-4
    scene.reset();scene.config['mode']=0;scene.flakes=[];scene.clumps=[];scene.pops=[]
    scene.balls=[];scene.drag=None;scene.blade=None
    scene.edges={1:Ridge(100,500,700,150),0:scene.edges[0]}
    blast=Ball(300,500,[15,10]);scene.balls=[blast]
    scene.physics()
    before=sum(scene.edges[1].snow)+sum(scene.edges[0].snow)
    class FakeClick:
        def position(self): return QPointF(300,485)-QPointF(scene.input.origin_offset())
    scene.input.mouseDoubleClickEvent(FakeClick())
    assert blast not in scene.balls and len(scene.clumps)>=8 and len(scene.flakes)>=8 and scene.pops
    assert not scene.grab().isNull()
    for _ in range(200):
        scene.update_clumps()
    assert sum(scene.edges[1].snow)+sum(scene.edges[0].snow)>before+5
    scene.reset();scene.config['mode']=0;scene.flakes=[];scene.clumps=[];scene.pops=[]
    scene.balls=[];scene.drag=None;scene.blade=None
    scene.edges={0:Ridge(0,scene.height(),scene.width(),0)}
    man=Ball(220,300,[16,11]);scene.balls=[man]
    scene.press(QPointF(220,284))
    scene.move_object(QPointF(460,284))
    scene.physics()
    assert 220<man.x<460 and man.vx>0
    for _ in range(3):
        scene.physics()
    scene.release(QPointF(460,284))
    assert man.thrown and man.vx>4
    rx=man.x
    for _ in range(10):
        scene.physics()
    assert man in scene.balls and man.x>rx+5
    target=Ball(520,400,[14,9]);thrower=Ball(300,400,[12,8],34,0,thrown=True)
    scene.balls=[target,thrower];scene.drag=None
    for _ in range(12):
        scene.physics()
    assert target not in scene.balls and thrower in scene.balls
    # --- weather base: leaves and petals rest as litter, never as snow ---
    for leaf_mode in (3, 4):
        scene.reset(); scene.config['mode']=leaf_mode; scene.config['amount']=2
        wy=max(80, int(scene.height()*0.42))
        scene.edges={1:Ridge(60, wy, max(200, min(640, scene.width()-120)), 120), 0:scene.edges[0]}
        target=scene.edges[1]
        for _ in range(700):
            scene.step()
            group=scene.leaves if leaf_mode==3 else scene.petals
            if target.litter and group:
                break
        group=scene.leaves if leaf_mode==3 else scene.petals
        assert group and not scene.flakes
        for _ in range(120):
            scene.step()
        assert sum(target.snow)==0.0, 'leaves and petals must not become snow'
        assert target.litter, 'leaves and petals should rest on windows'
        assert all(0<=l[0]<=target.width and l[2]==leaf_mode for l in target.litter)
        assert not scene.grab().isNull()
    scene.config['mode']=3; scene.config['amount']=1
    scene.edges={1:Ridge(60,300,360,100), 0:scene.edges[0]}
    scene.edges[1].litter=[[20.0, 0.0, 3, 11]]
    scene.blade=[70,300]; scene.route=1; scene.parked=False; scene.offset=10
    for _ in range(6):
        scene.push()
    assert not scene.edges[1].litter and sum(scene.edges[1].snow)==0.0
    # --- rain: layered drops, splashes, wet rim, no snow added ---
    scene.reset(); scene.config['mode']=1; scene.config['amount']=2
    scene.edges={1:Ridge(80, max(80, int(scene.height()*0.40)), max(200, min(640, scene.width()-160)), 120), 0:scene.edges[0]}
    top=scene.edges[1]
    for _ in range(160):
        scene.step()
    assert scene.rain and all(len(d)==5 and d[2] in (0,1,2) for d in scene.rain)
    assert {d[2] for d in scene.rain}=={0,1,2}, 'rain should use three depth layers'
    assert scene.splashes and scene.wet.get(1,0.0)>0.05
    assert sum(top.snow)==0.0
    assert not scene.grab().isNull()
    assert any(isinstance(k[0],tuple) and k[0][0]=='drop' for k in scene._sprites), 'rain drop sprites should be cached'
    wet_before=scene.wet.get(1,0.0)
    scene.config['mode']=9
    for _ in range(30):
        scene.step()
    assert scene.wet.get(1,0.0)<wet_before and not scene.rain and not scene.splashes
    for _ in range(600):
        scene.step()
    assert not scene.wet, 'wet rims should dry after the rain'
    # --- storm: gust cycle, lightning, flash and debris ---
    scene.reset(); scene.config['mode']=2; scene.config['amount']=1
    scene.edges={1:Ridge(60, max(80, int(scene.height()*0.45)), max(200, min(600, scene.width()-120)), 120), 0:scene.edges[0]}
    shots=[]
    scene.on_lightning=lambda src: shots.append(src)
    scene.step()
    scene.bolt_t=0
    scene.step()
    assert scene.bolt is not None and scene.flash>0.3 and shots==[scene]
    assert len(scene.bolt['pts'])>=6 and scene.bolt['branches']
    assert not scene.grab().isNull()
    for _ in range(12):
        scene.step()
    assert scene.bolt is None and scene.flash==0.0
    assert sum(scene.edges[1].snow)==0.0
    peak=0.0; saw_debris=False
    for _ in range(430):
        scene.step()
        peak=max(peak, scene.wind)
        saw_debris=saw_debris or bool(scene.debris)
    assert peak>0.5, 'storm gust should build'
    assert saw_debris, 'gust should carry leaves'
    assert not scene.grab().isNull()
    scene.on_lightning=None
    scene.reset(); scene.config['mode']=0; scene.config['amount']=1

    # --- great tit: tiny art, outfits, hops, flights, grab, real snowballs and hide option ---
    from tit import TitActor, HIT_RADIUS, render_actor
    class FakeTitWorld:
        def __init__(self):
            self.spawn=(820.0, 880.0)
            self.cur=(800.0, 400.0)
            self.win={'key': 41, 'x': 200.0, 'y': 300.0, 'w': 420.0, 'h': 300.0}
            self.removed=False
            self.prints=[]
            self.clicks=0; self.grabs=0; self.knocks=0
            self.hit=0
            self.ground=880.0
        def ground_spawn(self): return self.spawn
        def cursor(self): return self.cur
        def screen_rect(self, gx, gy): return QRectF(0, 0, 1400, 900)
        def perches(self, ref): return [] if self.removed else [dict(self.win)]
        def perch_info(self, key, ref):
            if self.removed or key != self.win['key']: return None
            return {'x': self.win['x'], 'y': self.win['y'], 'w': self.win['w'], 'h': self.win['h']}
        def perch_top(self, key, gx, ref):
            if self.removed or key != self.win['key']: return None
            if not (self.win['x'] <= gx <= self.win['x'] + self.win['w']): return None
            return self.win['y'] - 5.0
        def ground_top(self, gx, ref): return self.ground
        def support_line(self, gx, prev, new, r, ref):
            if prev + r < self.ground <= new + r + 0.5:
                return (self.ground, None)
            if not self.removed and self.win['x'] <= gx <= self.win['x'] + self.win['w'] and prev + r < self.win['y'] - 5.0 <= new + r + 0.5:
                return (self.win['y'] - 5.0, self.win['key'])
            return None
        def add_print(self, gx, gy): self.prints.append((gx, gy))
        def ball_hit_at(self, gx, gy, r): return self.hit
        def on_click(self): self.clicks += 1
        def on_grab(self): self.grabs += 1
        def on_knocked(self): self.knocks += 1
    fw=FakeTitWorld()
    ta=TitActor(fw)
    assert ta.state=='perch' and ta.surf is None and (ta.bx, ta.by)==fw.spawn
    for _ in range(10): ta.update(0.033)
    assert not render_actor(ta).isNull()
    # small hops along the ground leave tiny footprints
    x0=ta.bx; ta.hit_cd=99.0; ta.fly_cd=99.0; ta.facing=1
    ta._start_hop()
    assert ta.sub=='hop' and abs(ta.hop_to-ta.bx)>=10.0
    for _ in range(20): ta.update(0.033)
    assert ta.sub!='hop' and abs(ta.bx-x0)>=8.0 and fw.prints and ta.state=='perch'
    # flight to a real window edge
    assert ta.start_flight(300.0, 295.0, 41) and ta.state=='fly'
    for _ in range(160):
        ta.update(0.033)
        if ta.state=='perch' and ta.surf==41: break
    assert ta.state=='perch' and ta.surf==41 and 290<ta.bx<310 and abs(ta.by-295.0)<1
    assert fw.prints
    # if the window disappears he flies down to the snow
    fw.removed=True
    ta.update(0.033)
    assert ta.state=='fly' and ta.fly and ta.fly['key'] is None, (ta.state, ta.fly)
    for _ in range(220):
        ta.update(0.033)
        if ta.state=='perch': break
    assert ta.state=='perch' and ta.surf is None and abs(ta.by-fw.ground)<1
    fw.removed=False
    # calm mode: no automatic flights
    ta.set_env(0, calm=True); ta.fly_cd=0.0; ta.sub_t=0.01
    saw_fly=False
    for _ in range(600):
        ta.update(0.033)
        if ta.state=='fly': saw_fly=True
    assert not saw_fly and ta.state=='perch'
    ta.set_env(0, calm=False)
    # grab, drag and throw by the user: lands, gets stunned and wakes up
    ta.bx, ta.by, ta.surf = 500.0, fw.ground, None
    ta.state='perch'; ta.sub='idle'; ta.sub_t=99.0; ta.hit_cd=99.0; ta.fly_cd=99.0
    assert ta.grab(500.0, 820.0) and ta.state=='held' and fw.grabs==1
    ta.move_held(500.0, 820.0); ta.update(0.033)
    ta.move_held(560.0, 780.0); ta.move_held(640.0, 720.0)
    time.sleep(0.02)
    ta.move_held(700.0, 700.0)
    ta.drag_t=0.4; ta.drag_dist=40.0
    assert ta.release_held() and ta.state=='tossed'
    for _ in range(300):
        ta.update(0.033)
        if ta.state=='perch': break
    assert ta.state=='perch' and ta.surf is None and abs(ta.by-fw.ground)<1
    # short click opens the panel and leaves him where he was
    assert ta.grab(ta.bx, ta.by-14.0); ta.update(0.033)
    clicks=fw.clicks
    ta.drag_t=0.05; ta.drag_dist=2.0
    assert not ta.release_held() and ta.state=='perch' and ta.surf is None and fw.clicks==clicks+1
    # a real snowball knocks him off; he gets up again
    fw.hit=1; ta.hit_cd=0.0
    ta.update(0.033)
    assert ta.state=='tossed' and fw.knocks==1
    fw.hit=0
    for _ in range(300):
        ta.update(0.033)
        if ta.state=='perch': break
    assert ta.state=='perch' and ta.surf is None
    # tiny art renders in every outfit, from behind and while held/stunned
    for mode in range(10):
        t2=TitActor(fw); t2.set_env(mode, cold=(mode==0)); t2.hit_cd=99.0; t2.fly_cd=99.0; t2.sub_t=0.25
        t2.update(0.033)
        assert not render_actor(t2, 96, 96).isNull()
    t2=TitActor(fw); t2.hit_cd=99.0
    assert t2.start_flight(600.0, 700.0, None)
    for _ in range(6): t2.update(0.033)
    assert t2.state=='fly' and not render_actor(t2).isNull()
    t2.state='stunned'; t2.st=0.2; t2.rot=1.2; t2.tx, t2.ty = 900.0, 800.0
    assert not render_actor(t2).isNull()
    t2=TitActor(fw); assert t2.grab(820.0, 820.0); t2.hx, t2.hy = 900.0, 680.0
    assert not render_actor(t2).isNull()
    # compact speech notice for weather announcements
    t2.say('Snow!', 2.0)
    assert t2.notice and t2.notice['text']=='Snow!'
    for _ in range(80): t2.update(0.033)
    assert t2.notice is None
    assert not pip_avatar(48).isNull()
    # PipWorld: real windows, snow footprints and real snowballs that hit the bird
    scene.reset(); scene.config['mode']=0; scene.flakes=[]; scene.clumps=[]; scene.pops=[]; scene.prints=[]
    scene.balls=[]; scene.drag=None; scene.blade=None
    scene.edges={1:Ridge(100,520,640,120),0:scene.edges[0]}
    scene.edges[1].snow=[0.0]*len(scene.edges[1].snow)
    scene.edges[0].snow=[6.0]*len(scene.edges[0].snow)
    scene._mask_sig=None; scene._visual_sig=None
    pw=PipWorld([scene],scene.config,lambda: False)
    assert not hasattr(pw, 'throw_ball') and not hasattr(pw, 'throw_at_bird') and not hasattr(pw, 'perch')
    ox,oy=scene.x(),scene.y()
    ref=(ox+300.0, oy+540.0)
    assert any(p['key']==1 and p['w']==640 for p in pw.perches(ref))
    info=pw.perch_info(1, ref)
    assert info and info['x']==ox+100 and info['y']==oy+520 and pw.perch_info(None, ref) is None
    assert abs(pw.perch_top(1, ox+150.0, ref)-(oy+520.0))<0.01
    scene.edges[2]=Ridge(120,180,300,100)
    bottom_info=pw.perch_info(('b',2), ref)
    assert bottom_info and bottom_info['x']==ox+120 and abs(bottom_info['y']-(oy+280.0))<0.01
    assert abs(pw.perch_top(('b',2), ox+150.0, ref)-(oy+280.0))<0.01
    assert any(p['key']==('b',2) for p in pw.perches(ref))
    ty_bottom=pw.perch_top(('b',2), ox+240.0, ref)
    ta=TitActor(pw); ta.set_env(0, calm=True); ta.hit_cd=99.0; ta.fly_cd=99.0
    assert ta.start_flight(ox+240.0, ty_bottom, ('b',2))
    for _ in range(160):
        ta.update(0.033)
        if ta.state=='perch': break
    assert ta.state=='perch' and ta.surf==('b',2) and abs(ta.by-ty_bottom)<0.5
    scene.edges.pop(2, None)
    probe=QImage(800,400,QImage.Format_RGB32); probe.fill(QColor('#1e2430'))
    qp=QPainter(probe)
    qp.setPen(QPen(QColor('#4a5568'),1)); qp.drawLine(200,300,600,300); qp.drawLine(200,340,600,340)
    qp.setPen(QPen(QColor('#dde5f2'),1)); qp.drawLine(40,120,760,120)
    for x in range(60,700,60):
        qp.drawLine(x,200,x+30,200)
    qp.end()
    found=detect_horizontal_lines(probe,1000,500,800,400,880)
    assert len(found)==3, found
    ys=sorted(gy for _,gy,_ in found)
    assert abs(ys[0]-620)<10 and abs(ys[1]-800)<10 and abs(ys[2]-840)<10, ys
    assert any(abs(gx-1040)<8 and abs(gw-720)<16 for gx,gy,gw in found), found
    assert all(abs(gy-700)>12 for _,gy,_ in found), found
    pw._line_state[id(scene)]={'t':time.monotonic(),'next':8,'lines':[{'id':7,'x':ox+40.0,'y':oy+333.0,'w':220.0,'seen':time.monotonic(),'h':18}]}
    assert pw.perch_info(('h',7), ref)=={'x':ox+40.0,'y':oy+333.0,'w':220.0,'h':18}
    assert abs(pw.perch_top(('h',7), ox+60.0, ref)-(oy+333.0))<0.01
    assert any(p['key']==('h',7) for p in pw.perches(ref))
    ty_line=pw.perch_top(('h',7), ox+90.0, ref)
    ta=TitActor(pw); ta.set_env(0, calm=True); ta.hit_cd=99.0; ta.fly_cd=99.0
    assert ta.start_flight(ox+90.0, ty_line, ('h',7))
    for _ in range(160):
        ta.update(0.033)
        if ta.state=='perch': break
    assert ta.state=='perch' and ta.surf==('h',7) and abs(ta.by-ty_line)<0.5
    pw._line_state.pop(id(scene), None)
    gx, gy = pw.ground_spawn()
    assert abs(gx-(ox+scene.width()*0.72))<1 and abs(gy-(oy+pw.ground_top(gx, ref)))<1
    scene.prints=[]
    pw.add_print(ox+150.0, oy+515.0)
    assert not scene.prints
    # A window directly above Pip must not hide the snow under his feet.
    scene.edges[1].x=int(gx-ox)-100
    pw.add_print(gx, gy)
    assert len(scene.prints)==1 and not scene.grab().isNull()
    for _ in range(430): scene.step()
    assert not scene.prints
    scene.balls=[Ball(300.0, 300.0, [10.0], -14.0, 0.0, thrown=True)]
    assert pw.ball_hit_at(ox+300.0, oy+300.0, HIT_RADIUS)==1
    scene.balls[0].cooldown=1.0
    assert pw.ball_hit_at(ox+300.0, oy+300.0, HIT_RADIUS)==0
    scene.balls[0].cooldown=0.0; scene.balls[0].thrown=False; scene.balls[0].vx=0.0; scene.balls[0].vy=0.0
    assert pw.ball_hit_at(ox+300.0, oy+300.0, HIT_RADIUS)==0
    scene.balls=[]; scene.prints=[]
    assert DEFAULTS['bird'] is True
    scene.reset()
    scene.edges[7]=Ridge(270,scene.floor_y()-50,160,90)
    scene.send(0,200)
    scene.drive(True)
    scene.keys={Qt.Key_Right}
    scene.balls=[Ball(245,scene.floor_y(),[15])]
    def up(repeat=False):
        scene.input.keyPressEvent(QKeyEvent(QEvent.KeyPress,Qt.Key_Up,Qt.NoModifier,"",repeat))
    up()
    for _ in range(24):
        scene.push()
        up(True)
        if scene.route==-1:
            up()
    assert scene.route==7 and len(scene.balls)==1 and scene.manual
    scene.drive(False)
    scene.reset()
    scene.edges.pop(7,None)
    scene.edges[8]=Ridge(210,145,230,90)
    scene.edges[9]=Ridge(150,270,390,90)
    for direction,key in [(1,Qt.Key_Right),(-1,Qt.Key_Left)]:
        scene.send(8,438 if direction>0 else 212)
        scene.drive(True)
        scene.facing=direction
        scene.keys={key}
        scene.push()
        assert scene.route==-1 and scene.blade[1]>145
        for _ in range(50):
            if scene.route==-1:
                scene.push()
        assert scene.manual and scene.route==9 and scene.blade[1]==270
        x=scene.blade[0]
        scene.push()
        assert scene.blade[0]==x+direction*5
        for _ in range(30):
            if scene.route==9:
                scene.push()
        assert scene.route==-1
        scene.keys.clear()
        x=scene.blade[0]
        for _ in range(scene.height()//30+40):
            scene.push()
        assert scene.manual and scene.route==0 and scene.blade==[x,scene.floor_y()]
        scene.keys={key}
        scene.push()
        assert scene.blade[0]==x+direction*5
        scene.drive(False)
    scene.reset()
    track=Ridge(0,200,680,100)
    scene.edges[1]=track
    for direction in (1,-1):
        track.snow=[8.]*136
        scene.send(1,150 if direction>0 else 530)
        scene.drive(True)
        scene.facing=direction
        scene.keys={Qt.Key_Right if direction>0 else Qt.Key_Left}
        for _ in range(45):
            scene.steer()
        before=track.snow[:]
        i=track.index(scene.blade[0])
        assert all(before[i+direction*j]>8 for j in range(1,6))
        assert abs(sum(before)-1088)<.001 and max(before)<=MAX_PILE
        scene.drive(False)
        assert before==track.snow
        scene.push()
        assert max(track.snow)<=MAX_PILE
    scene.reset()
    scene.balls=[]
    floor=scene.edges[0]
    floor.snow=[14.]*len(floor.snow)
    scene.send(0,120)
    for _ in range(40):
        scene.push()
    assert 14<max(floor.snow)<=MAX_PILE and min(floor.snow[24:64])==0
    assert abs(sum(floor.snow)-14*len(floor.snow))<.001,(sum(floor.snow),len(floor.snow),scene.blade,floor.snow[20:35])
    scene.reset()
    scene.config.update(mode=0,lights=False,behind=False)
    front=Ridge(50,100,250,200)
    back=Ridge(150,160,300,150)
    for ridge in (front,back):
        ridge.snow=[11.0]*len(ridge.snow)
    scene.edges={1:front,2:back,0:scene.edges[0]}
    def sample(x,y):
        return scene.grab(QRect(x,y,1,1)).toImage().pixelColor(0,0)
    assert sample(200,158).alpha()==0 and sample(200,149).alpha()==0
    assert sample(350,155).alpha()==255
    scene.config['lights']=True
    assert sample(70,107).alpha()>0
    origin=scene.screen.geometry().topLeft()
    scene.sync_notifications([(origin.x()+55,origin.y()+85,120,70)])
    assert sample(70,107).alpha()==0 and sample(90,95).alpha()==0
    assert not scene.build_mask().contains(QPoint(90,95))
    assert sample(350,155).alpha()==255
    scene.sync_notifications([(origin.x(),origin.y(),scene.width(),scene.height())])
    assert scene.banner_active and scene.notifications.isEmpty()
    assert sample(70,107).alpha()>0 and scene.build_mask().contains(QPoint(90,95))
    if sys.platform=="darwin":
        assert overlay.level()<23
    scene.sync_notifications([])
    if sys.platform=="darwin":
        assert overlay.level()==NSStatusWindowLevel
    assert sample(70,107).alpha()>0 and scene.build_mask().contains(QPoint(90,95))
    scene.config['lights']=False
    # A change across a cache seam, including clearing a strip, must match a cold render.
    for depth in (3.5,0,11):
        back.snow[30:35]=[depth]*5
        warm=scene.grab(QRect(300,130,100,60)).toImage()
        back._cap=None
        assert warm==scene.grab(QRect(300,130,100,60)).toImage()
    scene.ledge_hits=0
    scene.flakes=[[200,88,0,0,2,0]]
    scene._step_snow(False)
    assert not scene.flakes and max(front.snow)==11 and max(back.snow)==11
    front.snow=[0.]*len(front.snow)
    back.snow=[0.]*len(back.snow)
    scene.flakes=[[200,99,0,0,2,0]]
    scene._step_snow(False)
    assert not scene.flakes and any(front.snow) and not any(back.snow)
    scene.ledge_hits=0
    scene.flakes=[[200,99,0,0,2,0] for _ in range(100)]
    scene._step_snow(False)
    assert len(scene.flakes)==5 and all(f[6]==1 for f in scene.flakes)
    scene.ledge_hits=19
    for _ in range(45):
        scene._step_snow(False)
    assert len(scene.flakes)==5 and not any(back.snow) and scene.ledge_hits==19
    lower=Ridge(120,340,380,100)
    scene.edges={1:front,2:back,3:lower,0:scene.edges[0]}
    for _ in range(110):
        scene._step_snow(False)
    assert not scene.flakes and any(lower.snow) and not any(back.snow)
    scene.flakes=[[350,159,0,0,2,0]]
    scene.ledge_hits=0
    scene._step_snow(False)
    assert not scene.flakes and any(back.snow) and not any(back.snow[:30])
    scene.side_countdown=1
    scene.snow_credit=12
    scene._step_snow()
    assert any(x<0 and y>=0 for x,y,*_ in scene.flakes)
    assert sum(f[1]<0 for f in scene.flakes)>=11
    assert len(set(f[2] for f in scene.flakes))>1
    scene.flakes=[[-4,10,0,0,2,0],[scene.width()+5,10,0,0,2,0]]
    for _ in range(20):
        scene.tick+=1
        scene._step_snow(False)
    assert len(scene.flakes)==1 and 0<scene.flakes[0][0]<scene.flakes[0][1]
    scene.reset()
    Path('passed.txt').write_text('Menu, ten previews, controls, truck, penguin slide, dodge, throw, double-click, edge stops, manual jump, automatic mode, native window, plow, snow transfer, rolling, stacking, impact, drawing, mask, settings, lock, coordinates, weather, Pip, great tit, hops, flight, footprints, snowball reactions, hide Pip, unlimited balls, snow drip, varied snowmen, collisions, explosion, throw, settling, weather base, rain and storm passed')


def main():
    if sys.platform=='darwin':
        QApplication.setAttribute(Qt.AA_DontUseNativeMenuBar)
    app=QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    lock=None
    if not TEST:
        lock=acquire_lock()
        if lock is None:
            QMessageBox.information(None,'Flurry','Flurry is already running. Use its tray icon.')
            return 0
    if sys.platform.startswith('linux') and not TEST and (app.platformName()!='xcb' or os.getenv('XDG_SESSION_TYPE')=='wayland'):
        if lock:
            lock.unlock()
        QMessageBox.information(None,'Flurry','Please sign into an X11 session with compositing enabled.')
        return 1
    if sys.platform.startswith('linux') and not TEST:
        from Xlib import display
        connection=display.Display()
        owner=connection.get_selection_owner(connection.intern_atom('_NET_WM_CM_S%d' % connection.get_default_screen()))
        connection.close()
        if not owner:
            if lock:
                lock.unlock()
            QMessageBox.information(None,'Flurry','Enable desktop compositing before starting Flurry.')
            return 1
    settings=QSettings('Flurry','Desktop')
    config=dict(DEFAULTS) if TEST else load_config(settings)
    place=None if TEST else parse_place(settings.value('place',''))
    if config.get('match') and place is None and not TEST:
        config['match']=False
        settings.setValue('match',False)
    service=WeatherService(app)
    actor=None
    tit=None
    weather_now={'temperature': None}
    live_timer=QTimer()
    retry_timer=QTimer()
    retry_timer.setSingleShot(True)
    scenes=[Scene(s,config) for s in app.screens()]
    for scene in scenes:
        scene.show()
    world=PipWorld(scenes,config,lambda: pause.isChecked())
    if TEST:
        def fail(kind, value, tb):
            Path('passed.txt').write_text(''.join(traceback.format_exception(kind,value,tb)))
            os._exit(1)
        sys.excepthook=fail
        fixture=QWidget()
        fixture.setWindowTitle('Flurry test window')
        fixture.resize(360,200)
        fixture.show()
        def verify():
            timer.stop()
            try:
                test(scenes[0],fixture)
                s=scenes[0]
                s.drag=None
                config['limit_balls']=True
                s.edges={1:Ridge(60,240,600,120),0:s.edges[0]}
                ridge=s.edges[1]
                ridge.snow=[7.]*len(ridge.snow)
                s.brush_snow(QPoint(92,237),QPoint(93,237))
                assert 0<ridge.snow[6]<7
                s.flakes=[]
                ridge.snow=[7.]*len(ridge.snow)
                s.update_input_mask()
                from PySide6.QtGui import QMouseEvent
                from PySide6.QtCore import QEvent
                def mouse(kind,x,y):
                    pt=QPointF(x,y)-QPointF(s.input.origin_offset())
                    release=kind==QEvent.MouseButtonRelease
                    btn=Qt.NoButton if kind==QEvent.MouseMove else Qt.LeftButton
                    e=QMouseEvent(kind,pt,pt,btn,Qt.NoButton if release else Qt.LeftButton,Qt.NoModifier)
                    QApplication.sendEvent(s.input,e)
                if sys.platform=="darwin":
                    status.button().performClick_(None)
                    app.processEvents()
                    assert menu.isVisible()
                for _ in range(2):
                    mouse(QEvent.MouseButtonPress,90,236)
                    mouse(QEvent.MouseButtonRelease,90,236)
                    app.processEvents()
                    assert not menu.isVisible()
                mouse(QEvent.MouseButtonPress,90,236)
                mouse(QEvent.MouseMove,480,236)
                for _ in range(30):
                    s.physics()
                assert s.drag.radii==[15] and not menu.isVisible(), (s.drag.radii,s.drag.x,s.drag_goal,menu.isVisible(),sum(ridge.snow))
                assert abs(sum(ridge.snow)-660)<.01
                mouse(QEvent.MouseButtonRelease,480,236)
                switches['limit_balls'].click()
                assert not config['limit_balls']
                switches['limit_balls'].click()
                assert config['limit_balls']
                s.balls=[]
                original=s.input.geometry()
                s.input.setGeometry(s.geometry().adjusted(0,24,0,0))
                floor=s.edges[0]
                floor.snow=[10.]*len(floor.snow)
                s.update_input_mask()
                fy=int(floor.y)-4
                local=s.input.mapFromGlobal(s.mapToGlobal(QPoint(120,fy)))
                assert s.input.rect().contains(local) and s.input.mask().contains(local)
                mouse(QEvent.MouseButtonPress,120,fy)
                mouse(QEvent.MouseMove,280,fy)
                for _ in range(30):
                    s.physics()
                ball=s.drag
                assert ball.radii[0]>3
                mouse(QEvent.MouseButtonRelease,280,fy)
                ball.y=floor.y
                ball.vx=ball.vy=0
                s.update_input_mask()
                cx,cy=int(ball.x),int(ball.y-ball.radii[0])
                assert s.input.mask().contains(QPoint(cx,cy)-s.input.origin_offset())
                mouse(QEvent.MouseButtonPress,cx,cy)
                assert s.drag is ball
                mouse(QEvent.MouseMove,cx+50,cy-80)
                s.physics()
                assert ball.y<floor.y
                mouse(QEvent.MouseButtonRelease,cx+50,cy-80)
                s.balls=[]
                floor.snow=[8.]*len(floor.snow)
                start=QPoint(160,int(floor.y)-8)
                for _ in range(8):
                    s.brush_snow(QPoint(158,fy),QPoint(160,fy))
                assert s.build_mask().contains(start)
                # No Qt press, move, release or intermediate physics tick.
                s.floor_press(start,False)
                s.floor_press(start,True)
                assert isinstance(s.drag,Ball)
                s.floor_press(QPoint(260,fy),False)
                assert s.drag is None and len(s.balls)==1 and s.balls[0].radii[0]>3
                s.balls=[]
                s.floor_press(QPoint(160,fy-80),True)
                s.floor_press(start,True)
                s.floor_press(start,False)
                assert s.drag is None and not s.balls
                mouse(QEvent.MouseButtonPress,300,fy)
                mouse(QEvent.MouseButtonRelease,375,fy)
                assert len(s.balls)==1 and s.balls[0].radii[0]>3
                if sys.platform=="darwin":
                    import objc
                    from AppKit import NSEvent, NSLeftMouseDown, NSLeftMouseDragged, NSLeftMouseUp
                    s.balls=[]
                    s.update_input_mask()
                    app.processEvents()
                    view=objc.objc_object(c_void_p=int(s.input.winId()))
                    win=view.window()
                    # Deliver native events only to this test window, using bottom-left coordinates.
                    for kind,x in ((NSLeftMouseDown,400),(NSLeftMouseDragged,470),(NSLeftMouseUp,470)):
                        local=s.input.mapFromGlobal(s.mapToGlobal(QPoint(x,fy)))
                        point=(local.x(),s.input.height()-local.y())
                        event=NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                            kind,point,0,time.monotonic(),win.windowNumber(),None,1,1,1.0)
                        win.sendEvent_(event)
                    app.processEvents()
                    assert len(s.balls)==1 and s.balls[0].radii[0]>3 and not s.drag
                s.input.setGeometry(original)
                s.balls=[]
                s.send(0,350)
                s.facing=-1
                s.update_input_mask()
                assert s.input.mask().contains(QPoint(410,s.floor_y()-30)-s.input.origin_offset())
                mouse(QEvent.MouseButtonPress,410,s.floor_y()-30)
                mouse(QEvent.MouseMove,270,238)
                mouse(QEvent.MouseButtonRelease,270,238)
                assert s.route==1 and s.blade==[270,240] and not menu.isVisible()
                s.reset()
                s.balls=[Ball(200,350,[15,10,6])]
                style_btn.click()
                assert not config['quirky'] and s.balls[0].classic
                assert not s._can_stack(Ball(200,s.balls[0].top(),[4]),s.balls[0])
                assert not s._can_stack(Ball(200,300,[15]),Ball(200,318,[10]))
                assert s._can_stack(Ball(200,300,[8]),Ball(200,318,[10]))
                assert not s.grab().isNull()
                style_btn.click()
                assert config['quirky'] and not s.balls[0].classic
                assert s._can_stack(Ball(200,s.balls[0].top(),[4]),s.balls[0])
                style_btn.click()
                if sys.platform=="darwin":
                    assert status.button().image().isTemplate()
                    for visible in (True,False,True):
                        status.button().performClick_(None)
                        app.processEvents()
                        assert menu.isVisible()==visible
                        if visible:
                            import objc
                            def level(w):
                                return objc.objc_object(c_void_p=int(w.winId())).window().level()
                            assert level(menu)>level(s)
                else:
                    menu.popup(QPoint(10,10))
                pause.click()
                assert pause.isChecked()
                for n in range(10):
                    picker.click()
                    assert not options.isHidden()
                    choose(n)
                    assert weather.text()==MODES[n] and not banner.pixmap().isNull()
                amounts.button(2).click()
                assert config['amount']==2
                switches['lights'].click()
                assert config['lights']
                choose(0)
                panel.grab().save('panel.png')
                picker.click()
                panel.grab().save('picker.png')
                choose(0)
                truck.click()
                assert not pause.isChecked() and scenes[0].blade
                print('Menu, ten previews, controls and truck passed')
            except Exception:
                import traceback
                Path('passed.txt').write_text(traceback.format_exc())
                traceback.print_exc()
                app.exit(1)
            else:
                app.exit(0)
        QTimer.singleShot(900,verify)
    icon=QIcon(str(ROOT/'Icon.png' if getattr(sys,'frozen',False) else ROOT/'Artwork/Icon.png'))
    tray=QSystemTrayIcon(icon)
    if sys.platform=="darwin":
        # A regular tool window avoids QMenu's native popup during a status click.
        class MacPanel(QWidget):
            def __init__(self):
                # Tool panels can reappear when a click on the overlay activates Flurry.
                super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
                self.setFixedSize(336,700)

            def popup(self,pos):
                area=(app.screenAt(pos) or app.primaryScreen()).availableGeometry()
                self.move(max(area.left(),min(pos.x(),area.right()+1-self.width())),
                          max(area.top(),min(pos.y(),area.bottom()+1-self.height())))
                self.show()
                self.raise_()
                above_weather(self)
                self.activateWindow()

            def changeEvent(self,event):
                super().changeEvent(event)
                if event.type()==event.Type.ActivationChange and not self.isActiveWindow():
                    self.hide()

            def hideEvent(self,event):
                options.hide()
                super().hideEvent(event)
        menu=MacPanel()
        for scene in scenes:
            scene.input.dismiss_panel=menu.hide
        app.applicationStateChanged.connect(
            lambda state: menu.hide() if state!=Qt.ApplicationActive else None)
    else:
        menu=QMenu()
    menu.setStyleSheet("""
        QMenu, QWidget#panel {background:#101d31; color:#f2f7ff; border:0; padding:0}
        QLabel, QPushButton {font-size:13px; color:#edf5ff; background:transparent; border:none}
        QPushButton {border-radius:8px; padding:5px 8px; font-weight:500}
        QPushButton:hover, QPushButton:focus {background:#304968}
        QPushButton#main {background:#96e1fa; color:#102940; font-weight:600; font-size:14px}
        QPushButton#main:hover {background:#c1efff}
        QPushButton#secondary {background:#20334c}
        QPushButton#secondary:hover {background:#314b6c}
        QPushButton#segment {color:#bacee5; font-size:12px}
        QPushButton#segment:checked {background:#365676; color:white; font-weight:600}
        QPushButton#switch {text-align:left; padding-left:0px}
        QPushButton#subtle {color:#b9cde5; font-size:12px}
        QPushButton#weather {background:rgba(80,125,179,110);font-size:12px;color:white}
        QPushButton#weather:hover {background:#386696}
    """)
    panel=QWidget(menu) if sys.platform=="darwin" else QWidget()
    panel.setObjectName('panel')
    panel.setFixedSize(336,700)
    if sys.platform!="darwin":
        holder=QWidgetAction(menu)
        holder.setDefaultWidget(panel)
        menu.addAction(holder)

    def label(text,x,y,w,h,style='',parent=panel):
        widget=QLabel(text,parent)
        widget.setGeometry(x,y,w,h)
        widget.setStyleSheet(style)
        return widget

    def button(text,x,y,w,h,kind='',parent=panel):
        widget=QPushButton(text,parent)
        widget.setObjectName(kind)
        widget.setGeometry(x,y,w,h)
        widget.setCursor(Qt.PointingHandCursor)
        return widget

    def divider(y):
        label('',16,y,304,1,'background:#263951')
    label('',16,14,30,30).setPixmap(icon.pixmap(30,30))
    label('Flurry',51,13,135,32,'font-size:20px; font-weight:700')
    pause=button('Ⅱ   Pause',231,14,89,29,'secondary')
    pause.setCheckable(True)
    tray_ready=False

    def toggle(value):
        pause.setText('▶  Resume' if value else 'Ⅱ   Pause')
        for s in scenes:
            if s.manual: s.drive(False)
            s.setVisible(not value)
            s.input.hide()
        if value:
            live_timer.stop()
            retry_timer.stop()
        else:
            for s in scenes:
                s._mask_sig=None
                s.update()
            if config.get('match'):
                live_timer.start(REFRESH_MS)
                refresh_live()
        refresh_pip()
    pause.toggled.connect(toggle)

    def change(k,value):
        config[k]=value
        if not TEST:
            settings.setValue(k,value)
        if k=='limit_balls' and value:
            for scene in scenes:
                for ball in scene.balls:
                    if len(ball.radii)==1 and ball.radii[0]>15:
                        ball.radii[0]=15
                        ball._style_key=None
                scene.update()
        if k=='mode':
            weather_now['temperature']=None
            for s in scenes:
                s.reset()
        elif k in ('lights','behind','penguins'):
            for s in scenes:
                s.update()
        refresh_pip()

    banner=label('',16,57,304,104)
    banner.setScaledContents(True)
    weather=label('',31,69,178,38,'font-size:25px; font-weight:700; color:white')
    picker=button('Weather  ▾',31,116,100,29,'weather')
    options=QWidget(panel)
    options.setGeometry(0,51,336,649)
    options.setStyleSheet('QWidget#weatherOptions {background:#101d31}')
    options.setObjectName('weatherOptions')
    options.hide()
    skies=ROOT/'Skies' if getattr(sys,'frozen',False) else ROOT/'Resources/Skies'

    def show_weather(i):
        weather.setText(MODES[i])
        banner.setPixmap(QPixmap(str(skies/f'Sky{i}.png')))
        options.hide()

    def choose(i,manual=True):
        if i!=config['mode']:
            if manual and config.get('match'):
                stop_matching()
            change('mode',i)
            if manual:
                pip_say(MODE_LINES.get(i, MODES[i]), 7.0)
        show_weather(i)
        refresh_pip()

    show_weather(config['mode'])
    picker.clicked.connect(options.show)
    button('‹   Back',14,0,80,30,'subtle',options).clicked.connect(options.hide)
    for i,name in enumerate(MODES):
        x=16+(i%2)*156
        y=36+(i//2)*78
        tile=button(name,x,y,148,70,'secondary',options)
        tile.setStyleSheet('padding-top:42px;font-size:12px')
        preview=label('',x+5,y+4,138,41,parent=options)
        preview.setAttribute(Qt.WA_TransparentForMouseEvents)
        preview.setScaledContents(True)
        preview.setPixmap(QPixmap(str(skies/f'Sky{i}.png')))
        tile.clicked.connect(lambda checked,n=i:choose(n))
    label('INTENSITY',18,172,200,20,'font-size:10px;font-weight:700;letter-spacing:1px;color:#99b6d6')
    label('',16,198,304,36,'background:#1b2e46;border-radius:10px')
    amounts=QButtonGroup(panel)
    for i,title in enumerate(['Light','Cozy','Heavy']):
        segment=button(title,19+i*100,201,98,30,'segment')
        segment.setCheckable(True)
        amounts.addButton(segment,i)
        segment.setChecked(config['amount']==i)
    amounts.idClicked.connect(lambda n:change('amount',n))

    class Switch(QPushButton):
        def paintEvent(self,event):
            super().paintEvent(event)
            p=QPainter(self)
            p.setPen(Qt.NoPen)
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QColor('#60d4ed' if self.isChecked() else '#40536b'))
            p.drawRoundedRect(QRectF(266,self.height()/2-10,36,20),10,10)
            p.setBrush(QColor('#102039' if self.isChecked() else '#e4ecf7'))
            p.drawEllipse(QPointF(292 if self.isChecked() else 276,self.height()/2),7,7)
            p.end()
    switches={}
    for i,(k,title) in enumerate([('penguins','Penguins'),('lights','Window lights'),('behind','Flakes behind windows'),('limit_balls','Limit snowballs to 30')]):
        control=Switch(title,panel)
        control.setObjectName('switch')
        control.setCursor(Qt.PointingHandCursor)
        control.setGeometry(16,245+30*i,304,30)
        control.setCheckable(True)
        control.setChecked(config[k])
        control.toggled.connect(lambda on,key=k:change(key,on))
        switches[k]=control
    for i,(k,title) in enumerate([('mascot','Pip notices'),('calm','Calm mode'),('bird','Pip on desktop')]):
        control=Switch(title,panel)
        control.setObjectName('switch')
        control.setCursor(Qt.PointingHandCursor)
        control.setGeometry(16,590+34*i,304,32)
        control.setCheckable(True)
        control.setChecked(bool(config.get(k, True)))
        switches[k]=control
    divider(366)
    truck=button('  Send snowplow',16,380,304,40,'main')
    truck.setIcon(QIcon(scenes[0].truck))
    truck.setIconSize(QSize(46,24))
    def send():
        if not persistent:
            menu.hide()
        if pause.isChecked():
            pause.click()
        for scene in scenes:
            scene.send()
    truck.clicked.connect(send)
    button('Clear drifts',16,427,112,29,'secondary').clicked.connect(lambda:[s.reset() for s in scenes])
    button('Clear balls && snowmen',135,427,185,29,'secondary').clicked.connect(lambda:[s.balls.clear() for s in scenes])
    button('Quit Flurry',225,461,95,28,'subtle').clicked.connect(app.quit)
    style_btn=button('',16,460,201,30,'secondary')
    style_btn.setToolTip('Classic: three decreasing balls. Quirky: two to four balls with random outfits.')
    def snowman_style(quirky):
        change('quirky',quirky)
        style_btn.setText('Snowmen   ·   '+('Quirky' if quirky else 'Classic')+'   ↔')
        for s in scenes:
            for ball in s.balls:
                ball.classic=not quirky
                if not quirky:
                    ball.merge_target=None
            s._mask_sig=None
            s.update()
    style_btn.setText('Snowmen   ·   '+('Quirky' if config['quirky'] else 'Classic')+'   ↔')
    style_btn.clicked.connect(lambda:snowman_style(not config['quirky']))
    divider(492)
    label('PIP & LIVE WEATHER',18,501,300,16,'font-size:10px;font-weight:700;letter-spacing:1px;color:#99b6d6')
    live_btn=button('Match real weather',16,521,148,32,'secondary')
    live_btn.setCheckable(True)
    live_btn.setChecked(bool(config.get('match')))
    city_btn=button('Set city...',170,521,150,32,'secondary')
    status_label=label('Live: off',16,558,304,26,'font-size:11px;color:#99b6d6')
    status_label.setWordWrap(True)
    weather_toggle=live_btn
    status_action=status_label
    mascot_action=switches['mascot']
    calm_action=switches['calm']
    bird_action=switches['bird']
    lights=switches['lights']
    behind=switches['behind']
    place_action=city_btn

    def update_place_label():
        name=place.get('name','') if place else ''
        if not name:
            place_action.setText('Set city...')
        elif len(name)>12:
            place_action.setText(f'City: {name[:10]}...')
        else:
            place_action.setText(f'City: {name}...')
    update_place_label()
    if config.get('match') and place:
        status_action.setText(f"Live: waiting for {place_text(place)}")

    def save_place(p):
        nonlocal place
        place=p
        settings.setValue('place',json.dumps(p) if p else '')
        update_place_label()
        refresh_pip()

    def stop_matching():
        config['match']=False
        if not TEST:
            settings.setValue('match',False)
        live_timer.stop()
        retry_timer.stop()
        status_action.setText('Live: off')
        tray.setToolTip('Flurry')
        weather_now['temperature']=None
        weather_toggle.blockSignals(True)
        weather_toggle.setChecked(False)
        weather_toggle.blockSignals(False)
        refresh_pip()

    def refresh_live():
        if not config.get('match') or place is None or pause.isChecked():
            return
        retry_timer.stop()
        status_action.setText(f"Live: updating for {place_text(place)}")
        service.set_place(place)
        service.refresh()
        refresh_pip()

    def apply_outlook(outlook):
        if not config.get('match') or pause.isChecked():
            return
        old_mode=config['mode']
        config['mode']=outlook.mode
        config['amount']=outlook.amount
        if not TEST:
            settings.setValue('mode',outlook.mode)
            settings.setValue('amount',outlook.amount)
        choose(outlook.mode,False)
        button_amount=amounts.button(outlook.amount)
        if button_amount is not None:
            button_amount.setChecked(True)
        weather_now['temperature']=outlook.temperature
        if old_mode!=outlook.mode:
            for s in scenes:
                s.reset()
        city=place.get('name','') if place else ''
        temp=f", {round(outlook.temperature)}\u00b0C" if outlook.temperature is not None else ''
        where=f" \u00b7 {city}" if city else ''
        status_action.setText(f"Live: {outlook.label}{temp}{where}")
        tray.setToolTip(f"Flurry - {outlook.label}{where}")
        previous=settings.value('wx_label','')
        if not TEST and config.get('mascot',True) and outlook.label!=previous:
            settings.setValue('wx_label',outlook.label)
            in_city=f" in {city}" if city else ''
            if old_mode!=outlook.mode:
                pip_say(f"{outlook.label}{temp}{in_city}. Switched the weather for you.", 9.0)
            else:
                pip_say(f"{outlook.label}{temp}{in_city}. Matches what you see outside.", 9.0)
        refresh_pip()

    def weather_failed(message):
        if not config.get('match'):
            return
        city=f" \u00b7 {place['name']}" if place else ''
        status_action.setText(f"Live: {message}{city}")
        retry_timer.start(RETRY_MS)
        refresh_pip()

    def set_matching(on):
        on=bool(on)
        if on:
            if place is None:
                pick_place()
                if place is None:
                    weather_toggle.blockSignals(True)
                    weather_toggle.setChecked(False)
                    weather_toggle.blockSignals(False)
                    return
            config['match']=True
            if not TEST:
                settings.setValue('match',True)
            if not pause.isChecked():
                live_timer.start(REFRESH_MS)
                refresh_live()
        else:
            stop_matching()
        refresh_pip()

    def pick_place():
        if not persistent:
            menu.hide()
        dialog=PlaceDialog(service,place)
        if dialog.exec()==QDialog.DialogCode.Accepted and dialog.place:
            save_place(dialog.place)
            if config.get('match') and not pause.isChecked():
                refresh_live()

    def set_mascot(on):
        on=bool(on)
        config['mascot']=on
        if not TEST:
            settings.setValue('mascot',on)
        refresh_pip()

    def pip_say(text, seconds=7.0):
        if actor is not None and config.get('mascot', True):
            actor.say(text, seconds)

    def refresh_pip():
        if TEST or not tray_ready:
            return
        mode=config['mode']
        temp=weather_now['temperature'] if config.get('match') else None
        cold=mode==0 or (temp is not None and temp<=3)
        hot=temp is not None and temp>=28
        if actor is not None:
            actor.set_env(mode,cold,hot,bool(config.get('calm', False)),pause.isChecked())

    def show_menu_near(anchor):
        w=panel.width()+2
        h=panel.height()+2
        r=anchor.anchor_rect() if hasattr(anchor,'anchor_rect') else anchor.frameGeometry()
        center=r.center()
        screen=app.screenAt(QPoint(int(center.x()),int(center.y()))) or app.primaryScreen()
        geo=screen.availableGeometry()
        x=int(center.x())-w//2
        y=int(r.top())-h-6
        if y<geo.top():
            y=int(r.bottom())+8
        x=max(geo.left(),min(geo.right()-w+1,x))
        y=max(geo.top(),min(geo.bottom()-h+1,y))
        menu.popup(QPoint(x,y))

    def pip_toggle(anchor=None):
        if TEST or tit is None:
            return
        refresh_pip()
        if persistent:
            menu.show()
            menu.raise_()
            tit.raise_()
            return
        if menu.isVisible():
            menu.hide()
            return
        show_menu_near(tit if anchor is None else anchor)

    def set_bird(on):
        on=bool(on)
        config['bird']=on
        if not TEST:
            settings.setValue('bird',on)
        if bird_action.isChecked()!=on:
            bird_action.blockSignals(True)
            bird_action.setChecked(on)
            bird_action.blockSignals(False)
        if not TEST and actor is not None and tit is not None:
            if on:
                actor.reset_to_ground()
                tit.show()
                tit.follow(True)
                tit.raise_()
            else:
                tit.hide()
        refresh_pip()

    def pip_set_flag(key,on):
        on=bool(on)
        if key=='match':
            if weather_toggle.isChecked()!=on:
                weather_toggle.setChecked(on)
            elif on:
                set_matching(True)
            return
        elif key=='lights':
            lights.setChecked(on)
        elif key=='behind':
            behind.setChecked(on)
        elif key=='penguins':
            switches['penguins'].setChecked(on)
        elif key=='mascot':
            config['mascot']=on
            if not TEST:
                settings.setValue('mascot',on)
            mascot_action.blockSignals(True)
            mascot_action.setChecked(on)
            mascot_action.blockSignals(False)
        elif key=='calm':
            config['calm']=on
            if not TEST:
                settings.setValue('calm',on)
            calm_action.blockSignals(True)
            calm_action.setChecked(on)
            calm_action.blockSignals(False)
        elif key=='pause':
            pause.setChecked(on)
        refresh_pip()

    if not TEST:
        actor=TitActor(world)
        world.actor=actor
        tit=TitWindow(actor)
        world.on_click=lambda: pip_toggle(tit)

    def lightning_from(source, x=None):
        for s in scenes:
            if s is not source and s.config['mode']==2:
                s.trigger_lightning(x)
    for s in scenes:
        s.on_lightning=lightning_from
    service.updated.connect(apply_outlook)
    service.failed.connect(weather_failed)
    weather_toggle.toggled.connect(set_matching)
    place_action.clicked.connect(pick_place)
    mascot_action.toggled.connect(set_mascot)
    calm_action.toggled.connect(lambda on: pip_set_flag('calm', on))
    bird_action.toggled.connect(set_bird)
    tray_ready=True
    options.raise_()
    persistent=False
    if sys.platform=="darwin":
        from AppKit import NSStatusBar, NSSquareStatusItemLength, NSImage, NSObject, NSApp
        class FlurryStatusTarget(NSObject):
            def toggleFlurry_(self,sender):
                # Return to AppKit before showing any Qt window.
                QTimer.singleShot(0,toggle_panel)

        def toggle_panel():
            if menu.isVisible():
                menu.hide()
                return
            NSApp().activateIgnoringOtherApps_(True)
            pos=QCursor.pos()
            area=(app.screenAt(pos) or app.primaryScreen()).availableGeometry()
            menu.popup(QPoint(pos.x()-menu.width()//2,area.top()+4))

        status=NSStatusBar.systemStatusBar().statusItemWithLength_(NSSquareStatusItemLength)
        target=FlurryStatusTarget.alloc().init()
        snowflake=NSImage.imageWithSystemSymbolName_accessibilityDescription_("snowflake","Flurry")
        snowflake.setTemplate_(True)
        status.button().setImage_(snowflake)
        status.button().setToolTip_("Flurry")
        status.button().setTarget_(target)
        status.button().setAction_("toggleFlurry:")
    else:
        menu.aboutToHide.connect(options.hide)
        persistent=not TEST and not tray.isSystemTrayAvailable()
        tray.setContextMenu(menu)
        tray.setToolTip('Flurry')
        tray.show()
        if persistent:
            menu.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
            menu.setWindowTitle('Flurry')
            menu.show()
            menu.aboutToHide.connect(app.quit)
        else:
            def popup(reason):
                if reason==QSystemTrayIcon.Trigger and not menu.isVisible():
                    menu.popup(QCursor.pos())
            tray.activated.connect(popup)
    if not TEST and actor is not None and tit is not None:
        refresh_pip()
        if config.get('bird', True):
            tit.show()
            if not settings.value('pip_welcomed', False, type=bool):
                settings.setValue('pip_welcomed', True)
                QTimer.singleShot(700, lambda: pip_say("Hi! I'm Pip! Click me for weather and controls, or grab me and throw me.", 9.0))
        else:
            tit.hide()
        QTimer.singleShot(600, refresh_pip)
    if not TEST:
        rebuild_timer=QTimer()
        rebuild_timer.setSingleShot(True)
        def rebuild():
            old=list(scenes)
            for s in old:
                s.hide()
                s.input.hide()
                s.close()
            scenes.clear()
            for screen in app.screens():
                s=Scene(screen,config)
                s.input.dismiss_panel=menu.hide
                s.on_lightning=lightning_from
                scenes.append(s)
                if not pause.isChecked():
                    s.show()
            for s in old:
                s.deleteLater()
        rebuild_timer.timeout.connect(rebuild)
        def schedule_rebuild(*_):
            rebuild_timer.start(120)
        def watch_screen(screen):
            screen.geometryChanged.connect(schedule_rebuild)
            screen.logicalDotsPerInchChanged.connect(schedule_rebuild)
            screen.physicalDotsPerInchChanged.connect(schedule_rebuild)
        def rebuild_now(*_):
            rebuild_timer.stop()
            rebuild()
        def screen_added(screen):
            watch_screen(screen)
            rebuild_now()
        app.screenAdded.connect(screen_added)
        app.screenRemoved.connect(rebuild_now)
        app.primaryScreenChanged.connect(rebuild_now)
        for screen in app.screens():
            watch_screen(screen)
    if not TEST and config.get('match'):
        live_timer.start(REFRESH_MS)
        QTimer.singleShot(800,refresh_live)
    def step():
        if pause.isChecked() or not scenes:
            return
        notices=[]
        mac=sys.platform=='darwin'
        if mac and scenes[0].tick%2==0:
            rows=frames(notifications=notices)
        else:
            rows=frames() if scenes[0].tick%4==0 else None
        for s in scenes:
            if rows is not None:
                if mac:
                    s.sync_notifications(notices)
                if s.tick%4==0:
                    s.sync(rows)
            s.step()
    timer=QTimer()
    timer.timeout.connect(step)
    timer.start(33)
    result=app.exec()
    if lock is not None:
        lock.unlock()
    return result


if __name__=='__main__':
    sys.exit(main())
