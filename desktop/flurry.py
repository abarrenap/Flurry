"""Flurry desktop overlay for Windows and X11. Coordinates are local to a screen."""
import math
import random
import sys
import os
import time
import traceback
from pathlib import Path
from dataclasses import dataclass, field
from PySide6.QtCore import Qt, QPoint, QPointF, QRect, QRectF, QTimer, QSettings, QSize
from PySide6.QtGui import (QColor, QPainter, QIcon, QPixmap, QRegion, QPen,
                            QCursor, QRadialGradient, QPolygonF, QActionGroup)
from PySide6.QtWidgets import QApplication, QWidget, QSystemTrayIcon, QMenu, QMessageBox, QWidgetAction, QPushButton, QLabel, QButtonGroup
from windows import frames

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent))
MODES = ['Snow','Rain','Storm','Leaves','Petals','Fireflies','Meteors','Mist','Clouds','Clear']
rand = random.uniform
TEST = '--test' in sys.argv
FLAGS = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool |
         Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)


@dataclass
class Ridge:
    x: float
    y: float
    width: int
    height: int
    snow: list = field(default_factory=list)

    def __post_init__(self):
        self.edge_mass = {-1:0.,1:0.}
        self.snow = [0.] * math.ceil(self.width/5)

    def index(self, x):
        return min(len(self.snow)-1, max(0, int((x-self.x)/5)))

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

    def parts(self):
        y = self.y
        for r in self.radii:
            yield y-r, r
            y -= 1.8*r

    def top(self):
        return self.y-1.8*sum(self.radii)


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
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setGeometry(scene.geometry())
        self.setCursor(Qt.OpenHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0,0,0,1))
        p.end()

    def keyPressEvent(self,e):
        if self.scene.manual:
            if e.key()==Qt.Key_Escape:
                self.scene.drive(False)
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
            self.scene.press(e.position())

    def mouseDoubleClickEvent(self, e):
        if self.scene.blade and self.scene.truck_box().contains(e.position()):
            self.scene.drive(not self.scene.manual)
            return
        b = self.scene.ball_at(e.position())
        if b:
            self.scene.balls.remove(b)
            self.scene.drag = None

    def mouseMoveEvent(self, e):
        if self.scene.drag:
            self.scene.move_object(e.position())

    def mouseReleaseEvent(self, e):
        self.scene.release(e.position())


class Scene(QWidget):
    def __init__(self, screen, config):
        super().__init__(None, FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setGeometry(screen.geometry())
        self.config = config
        self.input = Input(self)
        self.truck = QPixmap(str(ROOT/'Plow.png' if getattr(sys,'frozen',False) else ROOT/'Resources/Plow.png'))
        self.penguin=QPixmap(str(ROOT/'Penguin.png' if getattr(sys,'frozen',False) else ROOT/'Resources/Penguin.png'))
        self.glide=QPixmap(str(ROOT/'Glide.png' if getattr(sys,'frozen',False) else ROOT/'Resources/Glide.png'))
        self.birds=[]
        self.next_bird=0
        self.keys=set()
        self.manual=False
        self.tick = 0
        self.balls = []
        self.drag = None
        self.last = QPointF()
        self.pointer = None
        self.reset()

    def reset(self):
        if self.manual:
            self.drive(False)
        self.facing=1
        self.birds.clear()
        self.edges = {0:Ridge(0,self.height(),self.width(),0)}
        self.flakes = []
        self.route = 0
        self.blade = None
        self.parked = False
        self.fall = 0
        self.drag = None

    def scatter(self, x, y, mass, speed=0):
        n = min(90,max(1,math.ceil(mass/3)))
        for _ in range(n):
            self.flakes.append([x,y,rand(-1,1)+speed,rand(-3,1),rand(1,3),mass/n])

    def sync(self, rows):
        edges = {}
        g = self.geometry()
        scale = self.devicePixelRatio()
        for key,x,y,w,h in rows:
            x,y = (x-g.x())/scale,(y-g.y())/scale
            w,h = round(w/scale),round(h/scale)
            if w<90 or h<45 or y<1 or y>=self.height() or x+w<=0 or x>=self.width():
                continue
            d = self.edges.get(key)
            if d is None:
                d = Ridge(x,y,w,h)
            elif w != d.width:
                new = Ridge(x,y,w,h)
                new.edge_mass=d.edge_mass
                for i,m in enumerate(d.snow):
                    if m<=0:
                        continue
                    px = d.x+min(i*5+2,d.width-1)
                    if x<=px<x+w:
                        new.snow[new.index(px)] += m
                    else:
                        self.scatter(px,d.y,m)
                d = new
            else:
                if abs(x-d.x)>80 or abs(y-d.y)>90:
                    for i,m in enumerate(d.snow):
                        if m:
                            self.scatter(d.x+i*5,d.y,m)
                            d.snow[i]=0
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

    def below(self,x,y,end, snow=False):
        best=(float('inf'),None)
        for key,d in self.edges.items():
            if d.x<=x<d.x+d.width:
                line=d.surface(x)
                if line>=y-0.01 and line<=end+(d.snow[d.index(x)] if snow else 0) and line<best[0]:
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
            if d.x<=p.x()<d.x+d.width and d.y-22<=p.y()<d.y+d.height:
                return key
        return 0

    def truck_box(self):
        x,y=self.blade
        return QRectF(x-(108 if self.facing>0 else 8),y-58,116,58)

    def drive(self,enabled):
        self.manual=enabled
        self.keys.clear()
        if enabled:
            self.parked=False
            self.blade[0]=max(108,min(self.width()-8,self.blade[0]))
            self.blade[1]=max(58,min(self.height(),self.blade[1]))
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

    def steer(self):
        dx=int(Qt.Key_Right in self.keys)-int(Qt.Key_Left in self.keys)
        if self.drag=="truck":
            return
        if self.route not in self.edges:
            self.fall_truck()
            return
        if not dx:
            return
        if dx and dx!=self.facing:
            self.blade[0]+=100*dx
            self.facing=dx
        self.blade[0]+=dx*5
        left=108 if self.facing>0 else 8
        self.blade[0]=max(left,min(self.width()-116+left,self.blade[0]))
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
        if not distance:
            if d.height:
                mass+=d.edge_mass[dx]
                d.edge_mass[dx]=0
                if mass:
                    edge=d.x+d.width+1 if dx>0 else d.x-1
                    self.scatter(max(0,min(self.width()-1,edge)),d.y+1,mass,dx*1.3)
            return
        for step in range(1,distance+1):
            if mass<=0:
                break
            j=i+dx*step
            moved=min(mass,max(0,max(22,47-step*1.6)-d.snow[j]))
            d.snow[j]+=moved
            mass-=moved
        if d.height:
            d.edge_mass[dx]+=mass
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
                    b.y=max(40,min(self.height(),b.y+b.vy))
                    if b.y<=40:
                        b.vy=abs(b.vy)*.4

    def fall_truck(self):
        x,y=self.blade
        self.fall=min(32,self.fall+1.6)
        line,key=min(((d.y,k) for k,d in self.edges.items()
                      if k and y<d.y<self.height() and d.x<=x<d.x+d.width),
                     default=(self.height(),0))
        if y+self.fall<line:
            self.blade[1]+=self.fall
            return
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
            self.sweep_blade(d,x,y,1)
        if self.blade and not self.parked:
            self.blade[0]+=5
            self.offset=self.blade[0]-d.x

    def ball_at(self,p):
        return next((b for b in reversed(self.balls) if abs(p.x()-b.x)<=b.radii[0]+4 and b.top()-10<=p.y()<=b.y+3),None)

    def press(self,p):
        self.last=QPointF(p)
        self.samples=[(time.monotonic(),QPointF(p))]
        self.drag=next((b for b in reversed(self.birds) if b.box().contains(p)),None)
        if self.drag:
            self.drag.support=-1
            self.drag.slide=0
            return
        self.drag=self.ball_at(p)
        if self.drag:
            self.drag.support=-1
            self.drag.vx=self.drag.vy=0
        elif self.blade and self.truck_box().contains(p):
            self.drag='truck'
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

    def move_object(self,p):
        if self.drag=='truck':
            if (p-self.truck_press).manhattanLength()>4:
                self.last=QPointF(p)
                self.truck_moved=True
                point=self.truck_origin+p-self.truck_press
                self.blade=[point.x(),point.y()]
            return
        b=self.drag
        if not b:
            return
        delta=p-self.last
        if not isinstance(b,Penguin) and len(b.radii)==1 and self.config['mode']==0:
            mass=((b.radii[0]-3)/12)**2*900
            for k in range(0,int(delta.manhattanLength())+1,4):
                x=b.x+delta.x()*k/max(1,delta.manhattanLength())
                y=b.y+delta.y()*k/max(1,delta.manhattanLength())
                for d in self.edges.values():
                    if d.x<=x<d.x+d.width:
                        i=d.index(x)
                        if d.y-d.snow[i]-14<=y<=d.y+14:
                            take=min(900-mass,d.snow[i]*5)
                            d.snow[i]-=take/5
                            mass+=take
                            break
            b.radii[0]=3+12*math.sqrt(mass/900)
        b.x+=delta.x()
        b.y+=delta.y()
        self.last=QPointF(p)
        self.samples.append((time.monotonic(),QPointF(p)))
        self.samples=self.samples[-25:]

    def release(self,p):
        b=self.drag
        self.drag=None
        if isinstance(b,Penguin):
            now=time.monotonic()
            b.vx=b.vy=0
            b.y=max(40,min(self.height(),b.y))
            for t,old in self.samples:
                if now-t<.09:
                    v=(p-old)/max(.4,(now-t)*30)
                    factor=min(1,48/max(1,math.hypot(v.x(),v.y())))
                    b.vx,b.vy=v.x()*factor,v.y()*factor
                    break
            return
        if b=='truck':
            if not self.truck_moved:
                return
            if self.manual:
                self.route=self.target(p)
                self.fall=0
                d=self.edges[self.route]
                left=108 if self.facing>0 else 8
                self.blade=[max(left,min(self.width()-116+left,p.x())),d.y]
                self.offset=self.blade[0]-d.x
                self.input.activateWindow()
                self.input.setFocus()
                return
            self.send(self.target(p),max(0,min(self.width()-1,p.x())))
        elif b:
            if b.radii[0]<=3:
                self.balls.remove(b)
                return
            now=time.monotonic()
            for t,old in self.samples:
                if now-t<=.085 and len(b.radii)==1:
                    vel=(p-old)/max(.4,(now-t)*30)
                    speed=math.hypot(vel.x(),vel.y())
                    if speed>3:
                        vel*=min(1,80/speed)
                        b.vx,b.vy,b.thrown=vel.x(),vel.y(),True
                    break

    def physics(self):
        for b in self.balls[:]:
            if b is self.drag or b not in self.balls:
                continue
            if b.support in self.edges and b.support!=0:
                d=self.edges[b.support]
                if b.offset<d.width:
                    b.x=d.x+b.offset
                    b.y=d.surface(b.x)
                    continue
            b.support=-1
            b.cooldown=max(0,b.cooldown-1)
            b.vy=min(75,b.vy+1.55)
            r=b.radii[0]
            steps=max(1,math.ceil(math.hypot(b.vx,b.vy)/5))
            for _ in range(steps):
                b.x+=b.vx/steps
                if b.x<r or b.x>self.width()-r:
                    b.vx*=-.4
                    b.x=max(r,min(self.width()-r,b.x))
                y=b.y+b.vy/steps
                if y<2*r:
                    y=2*r
                    b.vy=abs(b.vy)*.3
                line,key=self.below(b.x,b.y,y)
                collision=False
                for other in self.balls[:]:
                    if other is b or other is self.drag or b.cooldown or other.cooldown:
                        continue
                    if b.thrown and len(other.radii)==3 and any(math.hypot(b.x-other.x,y-r-cy)<r+rr for cy,rr in other.parts()):
                        power=min(42,math.hypot(b.vx,b.vy)*.68)
                        self.balls.remove(other)
                        for i,(cy,rr) in enumerate(other.parts()):
                            vx=power*[.8,-.4,.35][i]*(-1 if b.vx<0 else 1)
                            self.balls.append(Ball(other.x,cy+rr,[rr],vx,-power*(.4+i*.3),cooldown=25))
                        b.vx*=-.32
                        b.vy=-power*.25
                        b.thrown=False
                        b.cooldown=25
                        collision=True
                        break
                    if len(other.radii)+len(b.radii)<=3 and other.radii[-1]>r and abs(b.x-other.x)<12 and b.vy>=0 and b.y-6<=other.top()<=y+5:
                        other.radii.extend(b.radii)
                        self.balls.remove(b)
                        collision=True
                        break
                if collision:
                    break
                if key is not None and b.vy>=0:
                    b.y=line
                    b.vx*=.55
                    if len(b.radii)==1 and b.vy>7:
                        b.vy=-min(11,b.vy*.29)
                    else:
                        if len(b.radii)==3 and b.vy>5:
                            d=self.edges[key]
                            i=d.index(b.x)
                            for j in range(max(0,i-3),min(len(d.snow),i+4)):
                                if d.snow[j]:
                                    self.scatter(d.x+j*5,line-3,d.snow[j],j-i)
                                    d.snow[j]=0
                        b.vy=0
                        if abs(b.vx)<.8:
                            b.vx=0
                            b.support=key
                            b.offset=b.x-self.edges[key].x
                            b.thrown=False
                    break
                b.y=min(self.height(),y)

    def step(self):
        self.tick+=1
        position=self.mapFromGlobal(QCursor.pos())
        if self.pointer is not None and not self.drag and not TEST:
            dx=position.x()-self.pointer.x()
            if abs(dx)>10 and self.rect().contains(position):
                for d in self.edges.values():
                    if d.x<=position.x()<d.x+d.width and abs(d.y-position.y())<22:
                        i=d.index(position.x())
                        if position.y()<d.y-d.snow[i]:
                            for j in range(max(0,i-5),min(len(d.snow),i+6)):
                                if d.snow[j]>0:
                                    self.scatter(d.x+j*5,d.y-d.snow[j],d.snow[j],max(-6,min(6,dx/8)))
                                    d.snow[j]=0
                        break
        self.pointer=position
        self.push()
        self.physics()
        self.waddle()
        mode=self.config['mode']
        count=int(self.width()*self.height()/4100*[.45,1,2.4][self.config['amount']]*[1,1,1.5,.4,.5,.3,.06,.06,.04,0][mode])
        fresh=not self.flakes
        for _ in range(count-len(self.flakes)):
            self.flakes.append([rand(0,self.width()),rand(0,self.height()) if fresh else -5,0,0,rand(1,3.5),0])
        keep=[]
        for f in self.flakes:
            x,y,vx,vy,r,mass=f
            wave=math.sin(self.tick*.045+r*8)
            if mass:
                vy=min(26,vy+.85)
                x=max(0,min(self.width()-1,x+vx))
                end=y+vy
                vx*=.97
            else:
                x=(x+wave*.7+[.45,-1,-5,1,.6,.35,-14,.45,.25,0][mode])%self.width()
                end=y+[.85,6,9,.85,.7,0,8,0,0,0][mode]*r+(wave if mode==5 else 0)
            if end>y and (mass or mode in (0,3,4)):
                line,key=self.below(x,y,end,True)
                if key is not None:
                    d=self.edges[key]
                    i=d.index(x)
                    if mass:
                        indices=range(max(0,i-15),min(len(d.snow),i+16))
                        j=min(indices,key=lambda j:d.snow[j]+abs(i-j))
                        d.snow[j]+=mass
                    else:
                        for j in range(max(0,i-2),min(len(d.snow),i+3)):
                            d.snow[j]=max(d.snow[j],min(11 if key else 22,d.snow[j]+r*.14*(3-abs(i-j))))
                    continue
            if end<=self.height()+6:
                keep.append([x,end,vx,vy,r,mass])
        self.flakes=keep
        self.update()
        if not self.drag:
            mask=QRegion()
            if mode==0:
                for d in self.edges.values():
                    for i,h in enumerate(d.snow):
                        if h>=1:
                            mask|=QRegion(int(d.x+i*5),int(d.y-h),5,math.ceil(h))
            for b in self.balls:
                mask|=QRegion(int(b.x-b.radii[0]-3),int(b.top()-10),int(2*b.radii[0]+6),int(b.y-b.top()+13))
            for bird in self.birds:
                mask|=QRegion(bird.box().toAlignedRect())
            if self.blade:
                mask|=QRegion(self.truck_box().toRect())
            if mask.isEmpty():
                self.input.hide()
            else:
                self.input.setMask(mask)
                if not self.input.isVisible():
                    self.input.show()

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
        for key,d in self.edges.items():
            p.setClipRegion(region)
            if any(d.snow):
                upper=[]
                lower=[]
                for i,h in enumerate(d.snow):
                    x=d.x+i*5
                    y=d.surface(x)
                    hs=d.snow[max(0,i-2):i+3]
                    upper.append(QPointF(x,y-sum(hs)/len(hs)))
                    lower.append(QPointF(x,y))
                p.setPen(Qt.NoPen)
                p.setBrush(color)
                p.drawPolygon(QPolygonF(upper+lower[::-1]))
            if key and self.config['lights']:
                for j in range(12,d.width,26):
                    dot(d.x+j,d.y+6+3*math.sin(j),3.7,QColor(['#ff4054','#ffd22d','#31ffaa','#5aefff'][(j//26)%4]))
            if key:
                region-=QRegion(int(d.x),int(d.y),d.width,d.height)
        p.restore()
        if self.config.get('behind'):
            p.setClipRegion(region)
        for x,y,vx,vy,r,m in self.flakes:
            if mode in (1,2,6):
                p.setPen(QPen(QColor(220,237,255,170),1.3))
                p.drawLine(QPointF(x,y),QPointF(x+(32 if mode==6 else 5),y-6*r))
            elif mode in (7,8):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255,255,255,14))
                p.drawEllipse(QPointF(x,y),r*65,r*15)
            else:
                dot(x,y,r,color)
        p.setClipping(False)
        for b in self.balls:
            for cy,r in b.parts():
                grad=QRadialGradient(QPointF(b.x-r*.3,cy-r*.4),r*1.5)
                grad.setColorAt(0,Qt.white)
                grad.setColorAt(.55,QColor('#f6fcff'))
                grad.setColorAt(1,QColor('#82bfe6'))
                dot(b.x,cy,r,grad)
            if len(b.radii)==3:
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
        p.end()


def test(scene,fixture):
    assert not scene.truck.isNull()
    assert any(row[0]==int(fixture.winId()) for row in frames(True)), 'native window missing'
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
    assert scene.drag.radii[0]==15
    scene.release(QPointF(270,236))
    scene.balls=[Ball(350,240,[15]),Ball(350,213,[10])]
    scene.physics()
    scene.balls.append(Ball(350,195,[6]))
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
        point=scene.truck_box().center()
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
    for key in (Qt.Key_Up,Qt.Key_Down):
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
    scene.reset()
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
        assert scene.manual and scene.route==0 and scene.blade==[x,scene.height()]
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
        assert abs(sum(before)-1088)<.001 and max(before)<=47
        scene.drive(False)
        assert before==track.snow
        scene.push()
        assert max(track.snow)<=47
    Path('passed.txt').write_text('Penguin slide, dodge, throw, double-click, edge stops, automatic mode, native window, plow, snow transfer, rolling, stacking, impact and drawing passed')


def main():
    app=QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if sys.platform.startswith('linux') and not TEST and (app.platformName()!='xcb' or os.getenv('XDG_SESSION_TYPE')=='wayland'):
        QMessageBox.information(None,'Flurry','Please sign into an X11 session with compositing enabled.')
        return 1
    if sys.platform.startswith('linux') and not TEST:
        from Xlib import display
        connection=display.Display()
        owner=connection.get_selection_owner(connection.intern_atom('_NET_WM_CM_S%d' % connection.get_default_screen()))
        connection.close()
        if not owner:
            QMessageBox.information(None,'Flurry','Enable desktop compositing before starting Flurry.')
            return 1
    settings=QSettings('Flurry','Desktop')
    config={'mode':0,'amount':1,'lights':False,'behind':False,'penguins':True}
    if not TEST:
        for k,v in config.items():
            config[k]=settings.value(k,v,type=type(v))
    scenes=[Scene(s,config) for s in app.screens()]
    for scene in scenes:
        scene.show()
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
            try:
                test(scenes[0],fixture)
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
    panel=QWidget()
    panel.setObjectName('panel')
    panel.setFixedSize(336,492)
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
    def toggle(value):
        pause.setText('▶  Resume' if value else 'Ⅱ   Pause')
        for s in scenes:
            if s.manual: s.drive(False)
            s.setVisible(not value)
            s.input.hide()
    pause.toggled.connect(toggle)
    def change(k,value):
        config[k]=value
        if not TEST:
            settings.setValue(k,value)
        if k=='mode':
            for s in scenes:
                s.reset()
    banner=label('',16,57,304,104)
    banner.setScaledContents(True)
    weather=label('',31,69,178,38,'font-size:25px; font-weight:700; color:white')
    picker=button('Weather  ▾',31,116,100,29,'weather')
    options=QWidget(panel)
    options.setGeometry(0,51,336,441)
    options.setStyleSheet('QWidget#weatherOptions {background:#101d31}')
    options.setObjectName('weatherOptions')
    options.hide()
    def choose(i):
        if i!=config['mode']:
            change('mode',i)
        weather.setText(MODES[i])
        banner.setPixmap(QPixmap(str(skies/f'Sky{i}.png')))
        options.hide()
    skies=ROOT/'Skies' if getattr(sys,'frozen',False) else ROOT/'Resources/Skies'
    choose(config['mode'])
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
            p.drawRoundedRect(QRectF(266,9,36,20),10,10)
            p.setBrush(QColor('#102039' if self.isChecked() else '#e4ecf7'))
            p.drawEllipse(QPointF(292 if self.isChecked() else 276,19),7,7)
            p.end()
    switches={}
    for i,(k,title) in enumerate([('penguins','Penguins'),('lights','Window lights'),('behind','Flakes behind windows')]):
        control=Switch(title,panel)
        control.setObjectName('switch')
        control.setCursor(Qt.PointingHandCursor)
        control.setGeometry(16,246+38*i,304,38)
        control.setCheckable(True)
        control.setChecked(config[k])
        control.toggled.connect(lambda on,key=k:change(key,on))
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
    label('←  →   Double-click to drive',17,462,204,25,'font-size:11px;color:#99b6d6')
    options.raise_()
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
    def step():
        if pause.isChecked():
            return
        rows=frames() if scenes[0].tick%4==0 else None
        for s in scenes:
            if rows is not None:
                s.sync(rows)
            s.step()
    timer=QTimer()
    timer.timeout.connect(step)
    timer.start(33)
    return app.exec()


if __name__=='__main__':
    sys.exit(main())
