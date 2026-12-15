import Cocoa
typealias F = CGFloat
func rand(_ a:F,_ b:F)->F { F.random(in:a...b) }
let modes = ["Snow","Rain","Storm","Leaves","Petals","Fireflies","Meteors","Mist","Clouds","Clear"]
let prefs = UserDefaults.standard
var mode = prefs.integer(forKey:"weather"), intensity = prefs.integer(forKey:"amount")
var lights = prefs.bool(forKey:"lights"), behind = prefs.bool(forKey:"behind"), paused = false
struct Particle {
    var x:F,y:F,r:F = rand(1,3.8),vx:F = 0,vy:F = 0
}
struct ThrowMotion {
    var samples:[(TimeInterval,CGPoint)]=[]
    mutating func record(_ point:CGPoint,_ time:TimeInterval){
        samples.append((time,point))
        while samples.count>2 && samples[1].0<time-0.065 {samples.removeFirst()}
    }
    func velocity(_ point:CGPoint,_ time:TimeInterval)->CGPoint {
        guard let last=samples.last,time-last.0<0.085,
              let first=samples.first(where:{time-$0.0<=0.115}),time>first.0 else{return .zero}
        let dx=point.x-first.1.x,dy=point.y-first.1.y
        let distance=hypot(dx,dy)
        let speed=distance/max(0.012,time-first.0)
        guard speed>85 else{return .zero}
        let scale=min(speed/30,80)/distance
        return CGPoint(x:dx*scale,y:dy*scale)
    }
}
final class Ridge {
    var rect:CGRect
    var h:[F] = []
    // Any snow compacted against a full ledge belongs to that edge, never the truck.
    var edgeMass:[Int:F]=[:]
    init(_ frame:CGRect){rect=frame; resize()}
    var radius:F {rect.height<=1 ? 0 : min(20,rect.height/2)}
    func surface(_ x:F)->F {
        let r=radius
        let dx=max(0,r-min(x-rect.minX,rect.maxX-x))
        return rect.minY+r-sqrt(max(0,r*r-dx*dx))
    }
    func resize(){
        let n = Int(rect.width/5)+2
        h = Array(h.prefix(n)) + Array(repeating:0,count:max(0,n-h.count))
    }
}
final class Penguin {
    var x:F,y:F,offset:F,face:F
    var support:Int?, vx:F=0,vy:F=0,slide=0,cool=0
    init(_ x:F,_ y:F,_ id:Int,_ left:F){
        self.x=x;self.y=y;support=id;offset=x-left;face=Bool.random() ? 1:-1
    }
    var box:CGRect {slide>0 ? CGRect(x:x-25,y:y-27,width:50,height:29):CGRect(x:x-22,y:y-41,width:44,height:43)}
}
final class Overlay:NSWindow {
    override var canBecomeKey:Bool {(contentView as? Weather)?.driver != nil}
    override func resignKey(){
        super.resignKey()
        (contentView as? Weather)?.keys.removeAll()
    }
}
final class Weather:NSView {
    let glide=NSImage(named:"Glide")
    let penguin=NSImage(named:"Penguin")
    var birds:[Penguin]=[],heldBird:Penguin?,nextBird=0
    var driver:CGPoint?,keys=Set<UInt16>(),face:F=1,grabStart=CGPoint.zero
    var truckMoved=false
    override var acceptsFirstResponder:Bool {true}
    func drive(_ on:Bool){
        if on {
            let r=truckRect
            guard !r.isNull else{return}
            driver=CGPoint(x:max(108,min(width-8,r.minX+108)),y:max(58,min(height,r.maxY)))
            face=1;parked=false;grab=nil;descent=0
            if airborne != nil {airborne=driver}
            NSApp.activate(ignoringOtherApps:true)
            window?.makeKeyAndOrderFront(nil)
            window?.makeFirstResponder(self)
        } else if var pt=driver {
            if face<0 {pt.x+=100}
            driver=nil;airborne=nil;keys.removeAll()
            window?.resignKey()
            face=1
            if pt.x < -5 || pt.x>width+108 || pt.y<=0 || pt.y>=height+58 {
                plow = -100;crumbs=[];route=0
            } else {
                let x=max(0,min(width-1,pt.x))
                let id=order.first { id in
                    guard let d=ridges[id] else{return false}
                    return x>=d.rect.minX && x<=d.rect.maxX && abs(d.rect.minY-pt.y)<12
                }
                if let id {dispatch(id,at:x)}
                else {route=0;plow=x;airborne=CGPoint(x:x,y:min(height,pt.y));descent=0}
            }
        }
    }
    override func keyDown(with event:NSEvent){
        guard driver != nil else{return}
        if event.keyCode==53 {drive(false)}
        else if (123...124).contains(event.keyCode) {
            keys.insert(event.keyCode)
            if !event.isARepeat {steer()}
        }
    }
    override func keyUp(with event:NSEvent){keys.remove(event.keyCode)}
    func steer(){
        guard var p=driver,grab==nil else{return}
        if let position=airborne {fallTruck(position);return}
        if route != 0 && ridges[route] == nil {
            startManualFall(p);return
        }
        let dx:F=(keys.contains(124) ? 1:0)-(keys.contains(123) ? 1:0)
        guard dx != 0 else{return}
        if dx != 0 && dx != face {face=dx;p.x+=100*dx}
        p.x+=5*dx
        p.x=max(face>0 ? 108:8,min(width-(face>0 ? 8:108),p.x))
        driver=p
        guard let d=ridges[route] else{return}
        if route != 0 && (p.x<d.rect.minX || p.x>=d.rect.maxX) {
            startManualFall(p);return
        }
        plow=p.x-d.rect.minX
        sweepBlade(d,Int(plow/5),Int(dx),crush())
        crumbs=crumbs.compactMap{f in
            var a=f;a.x+=a.vx;a.y+=a.vy;a.vy+=1.2
            return a.y<p.y ? a:nil
        }
    }
    func waddle(){
        guard prefs.object(forKey:"penguins") == nil || prefs.bool(forKey:"penguins") || CommandLine.arguments.contains("--test") else {
            birds=[];heldBird=nil;return
        }
        if birds.count<3 && (birds.isEmpty || tick>=nextBird) {
            let choices=order.filter{ id in
                guard let r=ridges[id]?.rect else{return false}
                return r.minY>=44 && min(width,r.maxX)-max(0,r.minX)>90
            }
            let windows=choices.filter{$0 != 0}
            if let id=(birds.isEmpty && !windows.isEmpty ? windows:choices).randomElement(),let r=ridges[id]?.rect {
                let x=rand(max(0,r.minX)+25,min(width,r.maxX)-25)
                birds.append(Penguin(x,r.minY,id,r.minX))
                nextBird=tick+Int.random(in:130...320)
            }
        }
        for b in birds where b !== heldBird {
            b.cool=max(0,b.cool-1)
            if let id=b.support,let d=ridges[id] {
                let lo=max(0,d.rect.minX)+19,hi=min(width,d.rect.maxX)-19
                if lo>hi || d.rect.minY<42 {b.support=nil;continue}
                b.x=max(lo,min(hi,d.rect.minX+b.offset))
                let depth=d.h[Int((b.x-d.rect.minX)/5)]
                b.slide=depth>0.3 ? max(0,b.slide-1):0
                if depth>1 && b.slide==0 && rand(0,1)<0.018 {b.slide=Int.random(in:30...65)}
                if (b.x<=lo && b.face<0) || (b.x>=hi && b.face>0) {b.face *= -1;b.slide=0}
                b.x+=b.face*(1.05+2.95*min(1,F(b.slide)/10));b.offset=b.x-d.rect.minX
                let target=d.surface(b.x)-min(20,depth)
                if b.slide>0 && abs(target-b.y)<12 {b.y+=(target-b.y)*0.32} else {b.y=target}
                if b.cool==0 && !truckRect.isNull && truckRect.insetBy(dx:-54,dy:-26).contains(CGPoint(x:b.x,y:b.y-10)){
                    b.support=nil;b.slide=0;b.cool=40;b.vx = -face*6;b.vy = -15
                }
            } else {
                b.support=nil;b.slide=0;b.vy=min(32,b.vy+1)
                b.x+=b.vx;b.vx*=0.98
                if b.x<18 || b.x>width-18 {b.vx *= -0.65;b.x=max(18,min(width-18,b.x))}
                if b.vx != 0 {b.face=b.vx>0 ? 1:-1}
                var end=b.y+b.vy
                for id in order {
                    guard let d=ridges[id],b.x>=d.rect.minX,b.x<d.rect.maxX else{continue}
                    let line=d.surface(b.x)
                    if line>=42 && b.y<=line && line<=end {
                        end=line;b.support=id;b.offset=b.x-d.rect.minX
                    }
                }
                b.y=max(40,min(height,end))
                if b.y<=40 {b.vy=abs(b.vy)*0.4}
            }
        }
    }
    func drawBirds(_ c:CGContext){
        for b in birds {
            c.saveGState()
            let beat=sin(F(tick)*0.52+b.offset*0.025)
            c.translateBy(x:b.x,y:b.y);c.scaleBy(x:b.face,y:1)
            if b.slide>0 {
                c.setFillColor(NSColor(calibratedRed:0.91,green:0.98,blue:1,alpha:0.78).cgColor)
                for i in 0..<4 {
                    let t=(F(tick)*0.085+F(i)*0.25).truncatingRemainder(dividingBy:1)
                    let r=1.5-t
                    c.fillEllipse(in:CGRect(x:-13-t*17-r,y:-2-5*sin(.pi*t)-r,width:2*r,height:2*r))
                }
                glide?.draw(in:CGRect(x:-25,y:-26,width:50,height:28),from:.zero,operation:.sourceOver,fraction:1,respectFlipped:true,hints:nil)
                c.restoreGState()
                continue
            } else if b.support != nil {
                c.translateBy(x:0,y:-abs(beat)*2);c.rotate(by:beat*0.12)
            } else {c.rotate(by:max(-0.6,min(0.6,b.vy*0.026)))}
            penguin?.draw(in:CGRect(x:-18,y:-40,width:36,height:40),from:.zero,operation:.sourceOver,fraction:1,respectFlipped:true,hints:nil)
            c.restoreGState()
        }
    }

    override var isFlipped:Bool {true}
    var flakes:[Particle]=[], ridges:[Int:Ridge]=[:], order:[Int]=[]
    var origin = CGPoint.zero, pointer = CGPoint.zero
    var rolling=false, amount:F=0, cursor=CGPoint.zero
    let capacity:F=900
    var radius:F {3+12*sqrt(min(1,amount/capacity))}
    var motion=ThrowMotion()
    var pickup:((CGPoint,F,CGPoint)->Void)?
    var localMouse:CGPoint {CGPoint(x:NSEvent.mouseLocation.x-origin.x,y:(NSScreen.screens.first?.frame.height ?? height)-NSEvent.mouseLocation.y-origin.y)}
    func snow(at p:CGPoint, slack:F=0)->Ridge? {
        guard mode==0 && !behind && bounds.contains(p) else{return nil}
        for id in [0]+order.dropLast() {
            guard let d=ridges[id],p.x>=d.rect.minX,p.x<d.rect.maxX else{continue}
            let i=Int((p.x-d.rect.minX)/5)
            let base=d.surface(p.x)
            if d.h[i]>0.3 && p.y>=base-d.h[i]-slack && p.y<=base+slack {return d}
            if id != 0 && d.rect.contains(p) && p.y>=base {return nil}
        }
        return nil
    }
    func sweep(_ p:CGPoint){
        amount=collect(from:cursor,to:p,initial:amount)
        cursor=p
    }
    func collect(from cursor:CGPoint,to p:CGPoint,initial:F)->F {
        var amount=initial
        let n=max(1,min(500,Int(hypot(p.x-cursor.x,p.y-cursor.y)/4)))
        for k in 1...n where amount<capacity {
            let t=F(k)/F(n)
            let q=CGPoint(x:cursor.x+(p.x-cursor.x)*t,y:cursor.y+(p.y-cursor.y)*t)
            guard let d=snow(at:q,slack:14) else{continue}
            let i=Int((q.x-d.rect.minX)/5)
            let take=min(d.h[i]*5,capacity-amount)
            amount+=take;d.h[i]-=take/5
        }
        return amount
    }
    var parked=false
    struct Clump {
        var x:F,y:F,vx:F,vy:F,mass:F
        let source:Int
    }
    var falling:[Clump]=[]
    func spill(_ mass:F,from d:Ridge,left:Bool=false){
        guard mass>0 else{return}
        let count=min(160,max(1,Int(ceil(mass/3))))
        for _ in 0..<count {
            let x=max(1,min(width-1,(left ? d.rect.minX-rand(0,6):d.rect.maxX+rand(0,6))))
            falling.append(Clump(x:x,y:min(height-1,d.rect.minY-rand(0,14)),vx:(left ? -1:1)*rand(0.1,2.4),vy:rand(-2,1),mass:mass/F(count),source:route))
        }
    }
    func settle(){
        guard !falling.isEmpty else{return}
        falling=falling.compactMap { old in
            var a=old
            a.vy=min(26,a.vy+0.85);a.y+=a.vy
            a.x=max(1,min(width-1,a.x+a.vx));a.vx*=0.97
            guard a.vy>0 else{return a}
            var landing:(Ridge,Int)?
            var best=F.infinity
            for id in order where id != a.source {
                guard let d=ridges[id],a.x>=d.rect.minX,a.x<d.rect.maxX else{continue}
                let i=Int((a.x-d.rect.minX)/5)
                let y=d.surface(a.x)
                guard y>old.y || id==0 else{continue}
                let top=y-d.h[i]
                if a.y>=top && top<best {best=top;landing=(d,i)}
            }
            guard let (d,i)=landing else{return a}
            // Split each clump across the nearest low samples without losing volume.
            var remaining=a.mass
            while remaining>0 {
                var j=i
                var score=d.h[i]
                for k in d.h.indices where abs(k-i)<=50 {
                    let cost=d.h[k]+F(abs(k-i))*1.55
                    if cost<score {score=cost;j=k}
                }
                let part=min(remaining,2)
                d.h[j]+=part;remaining-=part
            }
            return nil
        }
    }
    var airborne:CGPoint?
    var descent:F=0
    var firstPass=false
    func loseSupport(){
        guard driver==nil,route != 0,grab==nil,airborne==nil,let ridge=ridges[route] else{return}
        let bladeX=ridge.rect.minX+(parked ? ridge.rect.width:plow)
        airborne=CGPoint(x:min(width,max(0,bladeX)),y:ridge.rect.minY)
        descent=0;parked=false;crumbs=[]
    }
    func startManualFall(_ point:CGPoint){
        airborne=point;descent=0;crumbs=[];parked=false
        fallTruck(point)
    }
    func fallTruck(_ position:CGPoint){
        descent=min(32,descent+1.6)
        var landing=height
        var id=0
        for key in order where key != 0 {
            guard let r=ridges[key]?.rect,r.minY>position.y,r.minY<landing,
                  r.minX<=position.x,r.maxX>=position.x else{continue}
            landing=r.minY;id=key
        }
        if position.y+descent<landing {
            airborne=CGPoint(x:position.x,y:position.y+descent)
            if driver != nil {driver=airborne}
            return
        }
        dispatch(id,at:position.x)
        if driver != nil {driver=CGPoint(x:position.x,y:landing)}
    }
    var route=0
    var grab:CGPoint?
    var truckRect:CGRect {
        if grab==nil,let p=driver {return CGRect(x:p.x-(face>0 ? 108:8),y:p.y-58,width:116,height:58)}
        if let g=grab {
            return CGRect(x:cursor.x-g.x,y:cursor.y-g.y,width:116,height:58)
        }
        if let a=airborne {return CGRect(x:a.x-108,y:a.y-58,width:116,height:58)}
        guard plow >= -40,let d=ridges[route] else{return .null}
        return CGRect(x:d.rect.minX+plow-108,y:d.rect.minY-58,width:116,height:58)
    }
    func dispatch(_ id:Int,at x:F?=nil){
        parked=false;route=id;plow = id==0 ? -30:-5;grab=nil;crumbs=[]
        airborne=nil;descent=0;firstPass=false
        if let x,let d=ridges[id] {
            plow=max(0,min(d.rect.width,x-d.rect.minX))
            firstPass=true
        }
    }
    func destination(_ p:CGPoint)->Int {
        for id in order where id != 0 {
            guard let r=ridges[id]?.rect else{continue}
            if p.x>=r.minX && p.x<=r.maxX && p.y>=r.minY-22 && p.y<=r.maxY {return id}
        }
        return 0
    }
    func takeTruck(_ p:CGPoint)->Bool {
        let r=truckRect
        guard r.insetBy(dx:-5,dy:-3).contains(p) else{return false}
        keys.removeAll();grabStart=p;truckMoved=false
        grab=CGPoint(x:p.x-r.minX,y:p.y-r.minY)
        cursor=p;crumbs=[]
        return true
    }
    func releaseTruck(_ p:CGPoint){
        let manual=driver != nil
        dispatch(destination(p),at:p.x)
        if manual,let d=ridges[route] {
            let left:F=face>0 ? 108:8
            driver=CGPoint(x:max(left,min(width-116+left,p.x)),y:d.rect.minY)
            window?.makeKeyAndOrderFront(nil);window?.makeFirstResponder(self)
        }
        window?.ignoresMouseEvents=true
    }
    override func acceptsFirstMouse(for event:NSEvent?)->Bool {true}
    override func mouseDown(with event:NSEvent){
        let p=localMouse
        if truckRect.insetBy(dx:-5,dy:-3).contains(p) {
            if event.clickCount==2 {drive(driver==nil)}
            else if driver != nil {_=takeTruck(p);NSApp.activate(ignoringOtherApps:true);window?.makeKeyAndOrderFront(nil);window?.makeFirstResponder(self)}
            else {_=takeTruck(p)}
            return
        }
        if let b=birds.last(where:{$0.box.contains(p)}) {
            heldBird=b;b.support=nil;b.slide=0;cursor=p
            motion=ThrowMotion();motion.record(NSEvent.mouseLocation,event.timestamp);return
        }
        motion=ThrowMotion();motion.record(NSEvent.mouseLocation,event.timestamp)
        cursor=localMouse;rolling=true;amount=0
    }
    override func mouseDragged(with event:NSEvent){if let b=heldBird {
        let p=localMouse;b.x+=p.x-cursor.x;b.y+=p.y-cursor.y;cursor=p
        motion.record(NSEvent.mouseLocation,event.timestamp);return
    }
    if grab != nil {cursor=localMouse;truckMoved=truckMoved || hypot(cursor.x-grabStart.x,cursor.y-grabStart.y)>4;needsDisplay=true;return};if rolling {motion.record(NSEvent.mouseLocation,event.timestamp);sweep(localMouse)}}
    override func mouseUp(with event:NSEvent){
        if let b=heldBird {
            let v=motion.velocity(NSEvent.mouseLocation,event.timestamp)
            let scale=min(1,48/max(1,hypot(v.x,v.y)))
            b.vx=v.x*scale;b.vy = -v.y*scale;b.y=min(height,max(40,b.y))
            heldBird=nil;return
        }
        if grab != nil {if truckMoved {releaseTruck(localMouse)} else {grab=nil};return}
        if rolling && amount>0 {pickup?(NSEvent.mouseLocation,radius,motion.velocity(NSEvent.mouseLocation,event.timestamp))}
        rolling=false;amount=0;window?.ignoresMouseEvents=true
    }
    weak var yard:SnowYard?
    var crumbs:[Particle]=[]
    func crush()->F {
        guard let yard,let screen=window?.frame else{return 0}
        let blade=CGRect(x:screen.minX+(face>0 ? truckRect.maxX-23:truckRect.minX),y:screen.maxY-truckRect.maxY,width:23,height:30)
        var load:F=0
        for panel in yard.piles {
            guard let body=panel.contentView as? StackView,!body.held,(body.support ?? 0)==route,
                  panel.frame.intersects(blade),screen.contains(CGPoint(x:panel.frame.midX,y:panel.frame.midY)) else{continue}
            let x=panel.frame.midX
            let y=panel.frame.minY+body.centers[0]
            let dx=x-min(blade.maxX,max(blade.minX,x))
            let dy=y-min(blade.maxY,max(blade.minY,y))
            guard hypot(dx,dy)<=body.sizes[0] else{continue}
            for (r,center) in zip(body.sizes,body.centers) {
                load += F.pi*r*r/5
                for _ in 0..<max(4,Int(r)) {
                    crumbs.append(Particle(x:x-screen.minX+rand(-r,r),
                        y:screen.maxY-panel.frame.minY-center+rand(-r,r),
                        r:rand(1,3),vx:rand(4,7),vy:rand(-5,0)))
                }
            }
            yard.remove(panel)
        }
        return load
    }
    // Use the same tapered ridge in both driving modes and mirror it for reverse.
    func sweepBlade(_ d:Ridge,_ i:Int,_ dir:Int,_ extra:F) {
        guard d.h.indices.contains(i) else{return}
        var mass=d.h[i]+extra
        d.h[i]=0
        let last=Int(ceil(d.rect.width/5))-1
        let distance=dir>0 ? last-i:i
        if distance<=0 {
            if dir>0 && i<d.h.count-1 {
                for j in (i+1)..<d.h.count {mass+=d.h[j];d.h[j]=0}
            }
            if route != 0 {
                mass+=d.edgeMass.removeValue(forKey:dir) ?? 0
                spill(mass,from:d,left:dir<0)
                if driver==nil {parked=true;plow=d.rect.width;crumbs=[]}
            }
            return
        }
        for step in 1...distance {
            if mass<=0 {break}
            let j=i+dir*step
            let cap=max(22,47-F(step)*1.6)
            let moved=min(mass,max(0,cap-d.h[j]))
            d.h[j]+=moved;mass-=moved
        }
        if route != 0 && mass>0 {d.edgeMass[dir,default:0]+=mass}
        for step in 1..<min(30,distance) {
            let j=i+dir*step
            let delta=max(0,(d.h[j]-d.h[j+dir]-3)*0.5)
            d.h[j]-=delta;d.h[j+dir]+=delta
        }
    }
    func push(){
        if driver != nil {steer();return}
        guard plow >= -40,grab==nil else{return}
        if let a=airborne {fallTruck(a);return}
        guard let d=ridges[route] else{return}
        if parked {plow=d.rect.width;return}
        if firstPass {firstPass=false} else {plow+=5}
        crumbs=crumbs.compactMap { f in
            var a=f
            a.x+=a.vx;a.y+=a.vy;a.vy+=1.2
            return a.y<d.rect.minY ? a:nil
        }
        let crushed:F = plow>=0 ? crush():0
        let i=Int(floor(plow/5))
        if route != 0 && plow>=d.rect.width {
            sweepBlade(d,min(i,d.h.count-1),1,crushed)
        } else {
            sweepBlade(d,i,1,crushed)
        }
        if plow>d.rect.width+120 {route=0;plow = -100;crumbs=[]}
    }
    let truck = NSImage(named:"Plow")
    var tick=0, plow:F = -100
    var width:F { bounds.width }
    var height:F { bounds.height }
    func reset(){
        if driver != nil {drive(false)}
        birds=[];heldBird=nil
        ridges = [0:Ridge(CGRect(x:0,y:height,width:width,height:1))]
        airborne=nil;firstPass=false;parked=false;falling=[];route=0;grab=nil;order=[0]; flakes=[]; crumbs=[]; plow = -100
    }
    func resizeSnow(_ d:Ridge,to rect:CGRect,id:Int){
        let old=d.rect, snow=d.h, prior=Ridge(d.rect)
        d.rect=rect
        d.h=Array(repeating:0,count:Int(rect.width/5)+2)
        // Keep the overlap anchored on screen. Split samples cut by either edge.
        for (i,mass) in snow.enumerated() where mass>0 {
            let a=old.minX+min(F(i)*5,old.width-1)
            let b=min(old.maxX,a+5)
            let left=max(a,rect.minX),right=min(b,rect.maxX)
            let supported=max(0,right-left)/(b-a)
            if supported>0 {
                let j=Int(((left+right)/2-rect.minX)/5)
                d.h[j]+=mass*supported
            }
            if supported<1 {
                let x=a<rect.minX ? (a+min(b,rect.minX))/2 : (max(a,rect.maxX)+b)/2
                let loose=mass*(1-supported)
                let n=max(1,min(20,Int(ceil(loose/2))))
                for _ in 0..<n {
                    falling.append(Clump(x:x,y:prior.surface(x)-rand(0,min(mass,30)),vx:rand(-0.25,0.25),vy:rand(0,1.5),mass:loose/F(n),source:id))
                }
            }
        }
    }
    func sync(_ windows:[[String:Any]]){
        var ids:[Int]=[]
        for info in windows {
            guard !behind, info[kCGWindowLayer as String] as? Int == 0,
                  let id=info[kCGWindowNumber as String] as? Int,
                  let dict=info[kCGWindowBounds as String] as? NSDictionary,
                  let frame=CGRect(dictionaryRepresentation:dict),
                  frame.width>90, frame.height>45 else {continue}
            let rect=frame.offsetBy(dx:-origin.x,dy:-origin.y)
            guard bounds.intersects(rect) else {continue}
            if let d=ridges[id] {
                if route==id,airborne==nil,grab==nil,var point=driver {
                    if rect.width==d.rect.width {point.x+=rect.minX-d.rect.minX}
                    point.y=rect.minY
                    driver=point
                    if point.x<rect.minX || point.x>rect.maxX {startManualFall(point)}
                }
                let dx=rect.minX-d.rect.minX
                if rect.width != d.rect.width && rect.minX<d.rect.maxX && rect.maxX>d.rect.minX {
                    resizeSnow(d,to:rect,id:id)
                } else {
                    if abs(dx)>75 || abs(rect.minY-d.rect.minY)>85 {scatter(d,nil,dx)}
                    if rect.width != d.rect.width {d.rect=rect;d.resize()}
                    d.rect=rect
                }
            } else {ridges[id]=Ridge(rect)}
            ids.append(id)
        }
        if !ids.contains(route) {loseSupport()}
        order=ids+[0]
        ridges=ridges.filter{order.contains($0.key)}
    }
    func scatter(_ d:Ridge,_ center:F?=nil,_ speed:F=0){
        for i in d.h.indices where d.h[i]>0 {
            let x=d.rect.minX+F(i)*5
            if let center,abs(center-x)>36 {continue}
            if flakes.count<4000 {
                for _ in 0...Int(d.h[i]/5){
                    flakes.append(Particle(x:x,y:d.rect.minY-d.h[i],vx:rand(-5,5)+max(-9,min(9,speed/12)),vy:rand(-12,-3)))
                }
            }
            d.h[i]=0
        }
    }
    func step(){
        tick+=1
        let p=localMouse
        let overTruck=truckRect.insetBy(dx:-5,dy:-3).contains(p)
        let overBird=birds.contains{$0.box.contains(p)}
        if heldBird==nil && !rolling && grab==nil {
            window?.ignoresMouseEvents = NSEvent.pressedMouseButtons != 0 || (!overBird && !overTruck && snow(at:p)==nil)
        }
        let dx=p.x-pointer.x
        if grab==nil && !overTruck && !rolling && NSEvent.pressedMouseButtons==0 && bounds.contains(p) && tick>1 && snow(at:p)==nil {
            for d in ridges.values where abs(d.rect.minY-p.y)<24 && abs(dx)>8 {scatter(d,p.x,dx)}
        }
        pointer=p
        push();settle();waddle()
        let count=Int(width * height / 3500 * [0.4,1,2.4][intensity] * [1,1.3,2,0.35,0.45,0.25,0.05,0.08,0.04,0][mode])
        let ledges=order.compactMap{ridges[$0]}.sorted{$0.rect.minY<$1.rect.minY}
        if flakes.count<count {
            let initial=flakes.isEmpty; for _ in flakes.count..<count {flakes.append(Particle(x:rand(0,width),y:initial ? rand(-10,height) : -4))}
        }
        flakes=flakes.compactMap{ f in
            var a=f
            let wave=sin(F(tick)*0.043+a.r*7)
            let speed:F=[0.78,6,9,0.85,0.65,0,10,0,0,0][mode]
            a.x += a.vx + wave*0.65 + [0.3,-1,-6,1,0.6,0.4,-17,0.55,0.25,0][mode]
            a.y += a.vy + speed*a.r + (mode==5 ? cos(F(tick)*0.03+a.r*12):0)
            a.vx *= 0.966; a.vy=min(0,a.vy+0.32)
            if a.x<0 {a.x+=width};if a.x>width {a.x-=width}
            if [0,3,4].contains(mode) && a.y>f.y {
                for d in ledges {
                    let i=Int((a.x-d.rect.minX)/5)
                    guard d.rect.minX<=a.x,a.x<d.rect.maxX,i>=0,i<d.h.count else {continue}
                    let top=d.surface(a.x)
                    if f.y<=top && a.y>=top-d.h[i] {
                        for j in max(0,i-2)...min(d.h.count-1,i+2) {
                            let limit:F = mode == 0 ? (top==height ? 22:11) : (top==height ? 32:16)
                            let rate:F = mode == 0 ? 0.14 : 0.32
                            d.h[j]=min(max(limit,d.h[j]),d.h[j]+a.r*rate*F(3-abs(j-i)))
                        }
                        return nil
                    }
                }
            }
            return a.y>height+5 ? nil:a
        }
        needsDisplay=true
    }
    override func draw(_ dirty:NSRect){
        let c=NSGraphicsContext.current!.cgContext
        c.clear(bounds)
        let color:NSColor = mode==3 ? .systemOrange : mode==4 ? .systemPink : mode==5 ? .systemYellow : .white
        c.saveGState()
        for id in [0]+order.dropLast() {
            guard let d=ridges[id] else {continue}
            let x=d.rect.minX,y=d.rect.minY
            if lights && id != 0 {
                for i in 0..<Int(d.rect.width/26) {
                    let bulb=CGRect(x:x+10+F(i)*26,y:y+3+4*sin(F(i)),width:6,height:8)
                    let tint=[NSColor.systemRed,.systemYellow,.systemTeal,.systemGreen][i%4]
                    c.setFillColor(tint.withAlphaComponent(0.25+0.12*sin(F(tick)/9+F(i))).cgColor)
                    c.fillEllipse(in:bulb.insetBy(dx:-5,dy:-5))
                    c.setFillColor(tint.cgColor);c.fillEllipse(in:bulb)
                }
            }
            if mode == 0 && d.h.contains(where: { $0 > 0 }) {
                // Smooth the height samples and join them into one continuous crest.
                let path=CGMutablePath()
                var edge:[CGPoint]=[]
                var previous=CGPoint(x:x,y:d.surface(x))
                path.move(to:previous)
                let n=Int(ceil(d.rect.width/5))
                for i in 0...n {
                    let px=min(x+F(i)*5,d.rect.maxX)
                    var sum:F=0
                    for k in -3...3 {
                        let j=max(0,min(i+k,d.h.count-1))
                        sum += d.h[j]*F(4-abs(k))
                    }
                    let taper:F = id==0 ? 1:min(1,min(px-x,d.rect.maxX-px)/12)
                    let base=d.surface(px)
                    edge.append(CGPoint(x:px,y:base))
                    let point=CGPoint(x:px,y:base-taper*sum/16)
                    let mid=CGPoint(x:(previous.x+point.x)/2,y:(previous.y+point.y)/2)
                    path.addQuadCurve(to:mid,control:previous)
                    previous=point
                }
                path.addLine(to:previous)
                for q in edge.reversed(){path.addLine(to:q)}
                path.closeSubpath()
                c.saveGState()
                c.setFillColor(color.cgColor)
                c.setShadow(offset:CGSize(width:0,height:-0.6),blur:1,color:NSColor.systemBlue.withAlphaComponent(0.18).cgColor)
                c.addPath(path);c.fillPath()
                c.restoreGState()
            } else if mode != 0 {
                for i in d.h.indices where d.h[i]>0 {
                    let b=CGRect(x:x+F(i)*5-2,y:y-d.h[i],width:10,height:d.h[i]+2)
                    c.setFillColor(NSColor.systemBlue.withAlphaComponent(0.35).cgColor);c.fillEllipse(in:b.offsetBy(dx:0,dy:1))
                    c.setFillColor(color.cgColor);c.fillEllipse(in:b)
                }
            }
            if id != 0 {
                c.beginPath();c.addRect(bounds);c.addPath(CGPath(roundedRect:d.rect,cornerWidth:d.radius,cornerHeight:d.radius,transform:nil));c.clip(using:.evenOdd)
            }
        }
        c.restoreGState()
        for a in flakes {
            let r=a.r
            c.setFillColor(color.withAlphaComponent(mode>=7 ? 0.05 : r/4).cgColor)
            if [1,2,6].contains(mode){
                c.setStrokeColor(color.withAlphaComponent(r/6).cgColor)
                c.move(to:CGPoint(x:a.x,y:a.y)); c.addLine(to:CGPoint(x:a.x+(mode==6 ? 40:mode==2 ? 8:2),y:a.y-r*6));c.strokePath()
            } else {
                let w=r*(mode>=7 ? 65:mode==3 || mode==4 ? 2:1)
                let h=r*(mode>=7 ? 15:1)
                c.fillEllipse(in:CGRect(x:a.x-w,y:a.y-h,width:w*2,height:h*2))
                if mode==5 {c.setFillColor(color.withAlphaComponent(0.15).cgColor);c.fillEllipse(in:CGRect(x:a.x-8,y:a.y-8,width:16,height:16))}
            }
        }
        c.setFillColor(color.cgColor)
        for a in falling {
            let r=min(4,1+sqrt(a.mass))
            c.fillEllipse(in:CGRect(x:a.x-r,y:a.y-r,width:2*r,height:2*r))
        }
        if rolling && amount>0 {
            let r=radius
            let ball=NSBezierPath(ovalIn:CGRect(x:cursor.x-r,y:cursor.y-2*r,width:2*r,height:2*r))
            NSGradient(colors:[.white,.white,NSColor(calibratedRed:0.66,green:0.83,blue:0.96,alpha:1)])?.draw(in:ball,relativeCenterPosition:CGPoint(x:-0.3,y:-0.4))
        }
        drawBirds(c)
        if plow >= -40 || driver != nil, let truck {
            c.saveGState()
            c.setShadow(offset:CGSize(width:0,height:-1),blur:3,color:NSColor.black.withAlphaComponent(0.7).cgColor)
            c.setFillColor(NSColor.white.cgColor)
            for a in crumbs {
                c.fillEllipse(in:CGRect(x:a.x-a.r,y:a.y-a.r,width:a.r*2,height:a.r*2))
            }
            if grab != nil,let target=ridges[destination(cursor)] {
                c.setStrokeColor(NSColor.systemCyan.cgColor);c.setLineWidth(3)
                c.move(to:CGPoint(x:cursor.x,y:target.rect.minY-2))
                c.addLine(to:CGPoint(x:face>0 ? target.rect.maxX:target.rect.minX,y:target.rect.minY-2));c.strokePath()
            }
            if driver != nil {
                if face<0 {c.translateBy(x:truckRect.midX*2,y:0);c.scaleBy(x:-1,y:1)}
            }
            if !truckRect.isNull {truck.draw(in:truckRect,from:.zero,operation:.sourceOver,fraction:1,respectFlipped:true,hints:nil)}
            c.restoreGState()
        }
    }
}
final class StackView:NSView {
    var sizes:[F]=[]
    var count:Int {sizes.count}
    var centers:[F] {
        var y:F=1
        return sizes.map { r in
            let center=y+r
            y+=1.8*r
            return center
        }
    }
    var fullHeight:F {ceil(centers.last! + sizes.last! * (count==3 ? 2.25:1) + 1)}
    var start=CGPoint.zero
    weak var yard:SnowYard?
    var motion=ThrowMotion(), vx:F=0
    var thrown=false,cooldown=0
    var held=false, speed:F=0, support:Int?, offset:F=0
    var drop:()->Void = {}
    override func acceptsFirstMouse(for event:NSEvent?)->Bool {true}
    override func mouseDown(with event:NSEvent){
        if event.clickCount>=2,let w=window as? NSPanel {yard?.remove(w);return}
        held=true;thrown=false;cooldown=0;vx=0;speed=0;support=nil
        start=NSEvent.mouseLocation
        motion=ThrowMotion();motion.record(start,event.timestamp)
        window?.orderFrontRegardless()
    }
    override func mouseDragged(with event:NSEvent){
        guard held,let w=window as? NSPanel else{return}
        let old=CGPoint(x:w.frame.midX,y:w.frame.minY)
        let p=NSEvent.mouseLocation
        w.setFrameOrigin(CGPoint(x:w.frame.minX+p.x-start.x,y:w.frame.minY+p.y-start.y))
        yard?.grow(w,from:old)
        motion.record(p,event.timestamp);start=p
    }
    override func mouseUp(with event:NSEvent){if held {
        held=false
        let velocity=motion.velocity(NSEvent.mouseLocation,event.timestamp)
        if count==1 {thrown=velocity != .zero;vx=velocity.x;speed = -velocity.y}
        if vx==0 && speed==0 {drop()}
    }}
    override func draw(_ dirty:NSRect){
        NSGraphicsContext.current?.cgContext.clear(bounds)
        let ink=NSColor(calibratedRed:0.09,green:0.16,blue:0.25,alpha:1)
        let red=NSColor(calibratedRed:0.88,green:0.05,blue:0.17,alpha:1)
        func oval(_ x:F,_ y:F,_ r:F,_ color:NSColor){
            color.setFill(); NSBezierPath(ovalIn:CGRect(x:x-r,y:y-r,width:r*2,height:r*2)).fill()
        }
        func band(_ x:F,_ y:F,_ w:F,_ h:F,_ color:NSColor){
            color.setFill();NSBezierPath(roundedRect:CGRect(x:x,y:y,width:w,height:h),xRadius:5,yRadius:5).fill()
        }
        for i in 0..<count {
            let r=sizes[i], y=centers[i]
            let circle=NSBezierPath(ovalIn:CGRect(x:bounds.midX-r,y:y-r,width:r*2,height:r*2))
            NSGradient(colors:[.white,.white,NSColor(calibratedRed:0.68,green:0.85,blue:0.96,alpha:1)])?.draw(in:circle,relativeCenterPosition:CGPoint(x:-0.32,y:0.42))
            NSColor.white.withAlphaComponent(0.8).setStroke();circle.lineWidth=0.4;circle.stroke()
        }
        guard count==3 else{return}
        for i in 0...1 {
            let r=sizes[i]
            for offset:F in [-0.29,0.22] {oval(bounds.midX,centers[i]+r*offset,r*0.115,ink)}
        }
        let c=NSGraphicsContext.current!.cgContext
        c.saveGState()
        defer {c.restoreGState()}
        c.translateBy(x:bounds.midX,y:centers[2])
        c.scaleBy(x:sizes[2]/24,y:sizes[2]/24)
        c.translateBy(x:-39,y:-141)
        for x:F in [30,48]{oval(x,146,3,ink);oval(x-0.7,147,0.9,.white)}
        for i in -2...2 {oval(39+F(i)*4,130+F(i*i),1.25,ink)}
        let nose=NSBezierPath();nose.move(to:CGPoint(x:38,y:143));nose.line(to:CGPoint(x:55,y:137));nose.line(to:CGPoint(x:38,y:136));nose.close()
        NSColor.systemOrange.setFill();nose.fill()
        band(51,86,12,36,red);band(51,92,12,3,.white)
        band(14,115,50,12,red);band(21,115,4,12,.white)
        let cap=NSBezierPath();cap.move(to:CGPoint(x:16,y:158))
        cap.curve(to:CGPoint(x:69,y:170),controlPoint1:CGPoint(x:24,y:195),controlPoint2:CGPoint(x:58,y:201))
        cap.line(to:CGPoint(x:54,y:177));cap.line(to:CGPoint(x:62,y:158));cap.close()
        red.setFill();cap.fill();band(13,154,52,10,.white);oval(68,169,8,.white)
    }
}
final class SnowYard {
    var piles:[NSPanel]=[]
    func clear(){piles.forEach{$0.orderOut(nil)};piles=[]}
    var views:[Weather]=[]
    func remove(_ panel:NSPanel){
        panel.orderOut(nil)
        piles.removeAll{$0===panel}
    }
    func grow(_ panel:NSPanel,from old:CGPoint){
        let s=panel.contentView as! StackView
        guard s.count==1,s.sizes[0]<15 else{return}
        for v in views {
            guard let frame=v.window?.frame,frame.contains(CGPoint(x:panel.frame.midX,y:panel.frame.midY)) else{continue}
            let start=CGPoint(x:old.x-frame.minX,y:min(v.height-1,frame.maxY-old.y))
            let end=CGPoint(x:panel.frame.midX-frame.minX,y:min(v.height-1,frame.maxY-panel.frame.minY))
            let mass=v.capacity*pow((s.sizes[0]-3)/12,2)
            let total=v.collect(from:start,to:end,initial:mass)
            if total>mass {
                s.sizes[0]=3+12*sqrt(total/v.capacity)
                var f=panel.frame;f.size.height=s.fullHeight
                panel.setFrame(f,display:true);s.needsDisplay=true;panel.invalidateShadow()
            }
            break
        }
    }
    // Sweep the entire flight segment so fast throws cannot skip a small head.
    func hit(_ p:NSPanel,_ ball:StackView,from a:CGPoint,to b:CGPoint)->Bool {
        let dx=b.x-a.x,dy=b.y-a.y
        let length2=dx*dx+dy*dy
        guard length2>0 else{return false}
        var earliest:F=2
        var target:NSPanel?
        var part=0
        for q in piles where q !== p {
            guard let body=q.contentView as? StackView,body.count==3,!body.held else{continue}
            for (i,y) in body.centers.enumerated() {
                let x0=a.x-q.frame.midX,y0=a.y-q.frame.minY-y
                let r=body.sizes[i]+ball.sizes[0]
                let c=x0*x0+y0*y0-r*r
                let dot=x0*dx+y0*dy
                let disc=dot*dot-length2*c
                guard disc>=0,dot<0 || c<=0 else{continue}
                let t=max(0,(-dot-sqrt(disc))/length2)
                if t<=1 && t<earliest {earliest=t;target=q;part=i}
            }
        }
        guard let q=target,let body=q.contentView as? StackView else{return false}
        let origin=q.frame,centers=body.centers,sizes=body.sizes
        let speed=hypot(ball.vx,ball.speed)
        let power=min(42,speed*0.68)
        let direction:F=ball.vx<0 ? -1:1
        let forward=ball.vx/max(1,speed)
        remove(q)
        for i in 0..<3 {
            let weight=sqrt(sizes[0]/sizes[i])
            let kick=power*min(1.55,weight)*(i==part ? 1.15:0.88)
            let spread:F=[0.6,-0.46,0.12][i]
            let vx=kick*(0.52*forward+direction*spread)
            let vy=kick*(0.36+0.29*F(i))-0.16*ball.speed+1
            let point=CGPoint(x:origin.midX,y:origin.minY+centers[i]-sizes[i]-1)
            create(point,sizes[i],CGPoint(x:vx,y:vy),fragment:true)
        }
        p.setFrameOrigin(CGPoint(x:a.x+dx*earliest-16,y:a.y+dy*earliest-ball.centers[0]))
        ball.vx *= -0.32;ball.speed = -max(2,power*0.23)
        ball.thrown=false;ball.cooldown=25
        return true
    }
    func advance(){
        for p in piles {
            guard let s=p.contentView as? StackView,!s.held else{continue}
            guard p.isVisible else{continue}
            if s.cooldown>0 {s.cooldown-=1}
            let start=CGPoint(x:p.frame.midX,y:p.frame.minY+s.centers[0])
            if let id=s.support {
                if let v=views.first(where:{$0.ridges[id] != nil}),let d=v.ridges[id],let frame=v.window?.frame,s.offset<d.rect.width {
                    let x=d.rect.minX+s.offset
                    let y=frame.maxY-d.surface(x)
                    if y+p.frame.height<=frame.maxY {
                        let pos=CGPoint(x:frame.minX+x-p.frame.width/2,y:y)
                        if pos != p.frame.origin {p.setFrameOrigin(pos)}
                        continue
                    }
                }
                s.support=nil
            }
            guard let v=views.first(where:{$0.window?.frame.contains(CGPoint(x:p.frame.midX,y:p.frame.midY))==true}) ?? views.first,
                  let frame=v.window?.frame else{continue}
            if s.vx != 0 {
                let left=frame.minX, right=frame.maxX-p.frame.width
                let nx=p.frame.minX+s.vx
                if nx<left || nx>right {s.vx *= -0.32}
                p.setFrameOrigin(CGPoint(x:max(left,min(right,nx)),y:p.frame.minY))
                s.vx *= 0.988
                if abs(s.vx)<0.45 {s.vx=0}
            }
            let x=p.frame.midX-frame.minX
            var stop=frame.minY
            var target:Int?
            for id in v.order where id != 0 {
                guard let d=v.ridges[id] else{continue}
                if d.rect.contains(CGPoint(x:x,y:frame.maxY-p.frame.minY)) && frame.maxY-p.frame.minY>d.surface(x)+1 {break}
                guard x>=d.rect.minX,x<d.rect.maxX else{continue}
                let y=frame.maxY-d.surface(x)
                if y<=p.frame.minY+1 && y>stop && y+p.frame.height<=frame.maxY {stop=y;target=id}
            }
            s.speed=min(80,s.speed+1.55)
            if p.frame.minY-s.speed>frame.maxY-p.frame.height {
                p.setFrameOrigin(CGPoint(x:p.frame.minX,y:frame.maxY-p.frame.height))
                s.speed=abs(s.speed)*0.25
            }
            let next=max(stop,p.frame.minY-s.speed)
            if s.thrown && s.count==1 && hit(p,s,from:start,to:CGPoint(x:p.frame.midX,y:next+s.centers[0])) {continue}
            if s.cooldown==0,let q=piles.filter({ q in
                guard q !== p,let base=q.contentView as? StackView,!base.held,base.cooldown==0,base.count+s.count<=3 else{return false}
                return abs(q.frame.midX-p.frame.midX)<12 && q.frame.maxY-3<=p.frame.minY+1 && q.frame.maxY-3>=next
            }).max(by:{$0.frame.maxY<$1.frame.maxY}) {
                p.setFrameOrigin(CGPoint(x:p.frame.minX,y:q.frame.maxY-3))
                land(p);continue
            }
            if next != p.frame.minY {p.setFrameOrigin(CGPoint(x:p.frame.minX,y:next))}
            if next==stop {
                if s.speed>5,mode==0,let ridge=v.ridges[target ?? 0] {
                    if s.count==3 {
                        // Compress the footprint and throw loose powder to either side.
                        for i in ridge.h.indices where ridge.h[i]>0 {
                            let px=ridge.rect.minX+F(i)*5
                            let delta=px-x
                            guard abs(delta)<s.sizes[0]+4 else{continue}
                            let depth=ridge.h[i]
                            ridge.h[i] *= 0.18
                            for _ in 0..<min(6,Int(depth/2)+1) {
                                let power=min(10,s.speed*0.32)
                                v.flakes.append(Particle(x:px,y:ridge.surface(px)-depth,r:rand(0.7,2),vx:(delta<0 ? -1:1)*rand(1,power),vy: -rand(3,power+3)))
                            }
                        }
                    }
                }
                s.vx *= 0.54
                if abs(s.vx)<0.8 {s.vx=0}
                if s.count==1 && s.speed>7 {
                    s.speed = -min(11,s.speed*0.29)
                    continue
                }
                s.speed=0
                if s.vx != 0 {continue}
                s.thrown=false;s.support=target
                if let id=target,let d=v.ridges[id]{s.offset=x-d.rect.minX}
            }
        }
    }
    func create(_ at:CGPoint,_ radius:F,_ velocity:CGPoint = .zero,fragment:Bool=false){
            let p=NSPanel(contentRect:CGRect(x:at.x-16,y:at.y,width:32,height:ceil(2*radius+2)),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
            p.isOpaque=false;p.backgroundColor = .clear;p.hasShadow=true;p.hidesOnDeactivate=false
            p.level=NSWindow.Level(rawValue:NSWindow.Level.statusBar.rawValue+1)
            p.collectionBehavior=[.canJoinAllSpaces,.fullScreenAuxiliary,.stationary,.ignoresCycle]
            let v=StackView(frame:CGRect(origin:.zero,size:p.frame.size))
            v.sizes=[radius];v.yard=self;v.vx=velocity.x;v.speed = -velocity.y
            v.thrown = !fragment && velocity != .zero;v.cooldown=fragment ? 25:0
            v.drop = { [weak self,weak p] in if let p {self?.land(p)} }
            v.toolTip="Drag onto a larger snowball"
            p.contentView=v;piles.append(p);p.orderFrontRegardless()
            if !fragment && velocity == .zero {land(p)}
    }
    func land(_ p:NSPanel){
        let v=p.contentView as! StackView
        let b=(p.screen ?? NSScreen.main)!.frame
        func fit(_ panel:NSPanel){
            let f=panel.frame
            panel.setFrameOrigin(CGPoint(x:max(b.minX,min(f.minX,b.maxX-f.width)),y:max(b.minY,min(f.minY,b.maxY-f.height))))
        }
        for q in piles where q !== p {
            let base=q.contentView as! StackView
            guard !base.held,base.cooldown==0,base.count+v.count<=3,abs(p.frame.midX-q.frame.midX)<12,
                  p.frame.minY>q.frame.minY+2,
                  abs(p.frame.minY-q.frame.maxY+3)<10 else {continue}
            guard base.sizes.last! > v.sizes[0] else {
                let shift:F = q.frame.maxX+33 <= b.maxX ? 32:-32
                p.setFrameOrigin(CGPoint(x:q.frame.minX+shift,y:q.frame.minY))
                fit(p);return
            }
            base.thrown=false
            base.sizes.append(contentsOf:v.sizes)
            p.orderOut(nil);piles.removeAll{$0===p}
            var f=q.frame;f.size.height=base.fullHeight
            q.setFrame(f,display:true);fit(q);base.needsDisplay=true
            if base.count==3 {base.toolTip="Drag to move your snowman"}
            q.invalidateShadow();q.orderFrontRegardless();return
        }
        fit(p)
    }
}
import SwiftUI

struct FlurryPanel:View {
    let owner:Controller
    init(owner:Controller,pickerOpen:Bool=false){
        self.owner=owner
        self._choosing=State(initialValue:pickerOpen)
    }
    @State private var choosing:Bool
    @State private var weather=mode
    @State private var strength=intensity
    @State private var stopped=paused
    @State private var birds=prefs.bool(forKey:"penguins")
    @State private var bulbs=lights
    @State private var back=behind
    let sky=Color(red:0.59,green:0.88,blue:0.98)
    let secondary=Color(red:0.61,green:0.73,blue:0.85)
    let card=Color(red:0.125,green:0.2,blue:0.30)
    let ink=Color(red:0.063,green:0.114,blue:0.192)
    func scene(_ n:Int)->Image {
        guard let url=Bundle.main.url(forResource:"Sky\(n)",withExtension:"png",subdirectory:"Skies"),
              let img=NSImage(contentsOf:url) else{return Image(systemName:"cloud")}
        return Image(nsImage:img)
    }
    func pill(_ name:String,_ symbol:String,action:@escaping ()->Void)->some View {
        Button(action:action){
            Label(name,systemImage:symbol)
                .font(.system(size:12,weight:.medium))
                .frame(maxWidth:.infinity,minHeight:31)
                .background(card,in:RoundedRectangle(cornerRadius:9))
        }
    }
    func setting(_ name:String,_ symbol:String,_ binding:Binding<Bool>,_ tag:Int)->some View {
        Button {
            withAnimation(.easeOut(duration:0.14)){binding.wrappedValue.toggle()}
            owner.choose(tag)
        } label:{
            HStack(spacing:10){
                Image(systemName:symbol).foregroundStyle(sky).frame(width:19)
                Text(name).font(.system(size:13,weight:.medium))
                Spacer()
                Capsule().fill(binding.wrappedValue ? sky:secondary.opacity(0.35))
                    .frame(width:36,height:20)
                    .overlay(alignment:binding.wrappedValue ? .trailing:.leading){
                        Circle().fill(binding.wrappedValue ? ink:Color.white).frame(width:14,height:14).padding(3)
                    }
            }.frame(height:37).contentShape(Rectangle())
        }.accessibilityValue(binding.wrappedValue ? "On":"Off")
    }
    var header:some View {
        HStack(spacing:7){
            Image(nsImage:NSApp.applicationIconImage).resizable().frame(width:34,height:34)
            Text("Flurry").font(.system(size:21,weight:.bold,design:.rounded))
            Spacer()
            pill(stopped ? "Resume":"Pause",stopped ? "play.fill":"pause.fill"){
                stopped.toggle();owner.choose(13)
            }.frame(width:94)
        }
    }
    var picker:some View {
        VStack(spacing:8){
            HStack {
                Button {choosing=false} label:{Label("Back",systemImage:"chevron.left").foregroundStyle(sky)}
                Spacer()
                Text("Weather").font(.headline)
            }.frame(height:28)
            LazyVGrid(columns:[GridItem(.flexible()),GridItem(.flexible())],spacing:7){
                ForEach(modes.indices,id:\.self){ i in
                    Button {
                        if weather != i {weather=i;owner.choose(i)}
                        choosing=false
                    } label:{
                        VStack(spacing:3){
                            scene(i).resizable().frame(height:43)
                            HStack(spacing:4){
                                Text(modes[i])
                                if weather==i {Image(systemName:"checkmark.circle.fill").foregroundStyle(sky)}
                            }.font(.system(size:12,weight:.medium))
                        }.padding(5).background(card,in:RoundedRectangle(cornerRadius:10))
                    }
                }
            }
        }
    }
    var controls:some View {
        VStack(spacing:0){
            ZStack(alignment:.leading){
                scene(weather).resizable().frame(width:304,height:104)
                VStack(alignment:.leading,spacing:9){
                    Text(modes[weather]).font(.system(size:26,weight:.bold,design:.rounded))
                    Button {choosing=true} label:{
                        HStack(spacing:7){
                            Text("Weather")
                            Image(systemName:"chevron.down").font(.system(size:10,weight:.bold))
                        }.font(.system(size:12,weight:.medium)).padding(.horizontal,11).frame(height:27)
                            .background(.white.opacity(0.15),in:Capsule())
                    }
                }.padding(.leading,16)
            }
            Text("INTENSITY").tracking(1.2).font(.system(size:10,weight:.bold)).foregroundStyle(secondary)
                .frame(maxWidth:.infinity,alignment:.leading).padding(.top,16).padding(.bottom,7)
            HStack(spacing:2){
                ForEach(0..<3,id:\.self){i in
                    Button {strength=i;owner.choose(10+i)} label:{
                        Text(["Light","Cozy","Heavy"][i]).font(.system(size:12,weight:.semibold))
                            .frame(maxWidth:.infinity,minHeight:29)
                            .foregroundStyle(strength==i ? Color.white:secondary)
                            .background(strength==i ? sky.opacity(0.22):Color.clear,in:RoundedRectangle(cornerRadius:8))
                            .contentShape(Rectangle())
                    }
                }
            }.padding(3).background(card,in:RoundedRectangle(cornerRadius:10))
            VStack(spacing:0){
                setting("Penguins","pawprint.fill",$birds,23)
                setting("Window lights","lightbulb.fill",$bulbs,14)
                setting("Behind windows","macwindow.on.rectangle",$back,15)
            }.padding(.vertical,9)
            Rectangle().fill(secondary.opacity(0.18)).frame(height:1)
            Button {
                if stopped {stopped=false;owner.choose(13)}
                owner.choose(17);owner.popover.performClose(nil)
            } label:{
                HStack(spacing:8){
                    Image(nsImage:NSImage(named:"Plow")!).resizable().frame(width:48,height:24)
                    Text("Send snowplow").font(.system(size:14,weight:.bold,design:.rounded))
                }.foregroundStyle(ink).frame(maxWidth:.infinity,minHeight:40)
                    .background(sky,in:RoundedRectangle(cornerRadius:11))
            }.padding(.top,13)
            HStack(spacing:7){
                pill("Clear drifts","wind"){owner.choose(18)}.frame(width:111)
                pill("Clear balls & snowmen","trash"){owner.choose(22)}
            }.padding(.top,8)
            HStack {
                Text("Double-click the plow to drive  ← →").foregroundStyle(secondary).font(.system(size:11))
                Spacer()
                Button("Quit Flurry"){owner.choose(20)}.font(.system(size:12,weight:.medium)).keyboardShortcut("q")
            }.padding(.top,13)
        }
    }
    var body:some View {
        VStack(spacing:11){
            header
            if choosing {picker} else {controls}
            Spacer(minLength:0)
        }.padding(.horizontal,16).padding(.top,12)
        .frame(width:336,height:492,alignment:.top)
        .foregroundStyle(.white).background(ink).buttonStyle(.plain)
        .environment(\.colorScheme,.dark)
    }
}
final class Controller:NSObject,NSApplicationDelegate {
    let yard=SnowYard()
    let item=NSStatusBar.system.statusItem(withLength:NSStatusItem.variableLength)
    var panels:[NSWindow]=[]
    var views:[Weather]{panels.compactMap{$0.contentView as? Weather}}
    var frame=0
    func applicationDidFinishLaunching(_ notification:Notification){
        if CommandLine.arguments.contains("--test"){mode=0;behind=false}
        prefs.register(defaults:["amount":1,"penguins":true])
        item.button?.image=NSImage(systemSymbolName:"snowflake",accessibilityDescription:"Flurry")
        rebuild(); menu()
        RunLoop.main.add(Timer(timeInterval:1/30.0,repeats:true){[weak self] _ in self?.update()},forMode:.common)
    }
    func applicationDidChangeScreenParameters(_ notification:Notification){rebuild()}
    func rebuild(){
        panels.forEach{$0.orderOut(nil)};panels=[]
        for screen in NSScreen.screens {
            let b=screen.frame
            let w=Overlay(contentRect:b,styleMask:.borderless,backing:.buffered,defer:false)
            w.isOpaque=false;w.backgroundColor = .clear;w.hasShadow=false;w.ignoresMouseEvents=true
            w.collectionBehavior=[.canJoinAllSpaces,.fullScreenAuxiliary,.stationary,.ignoresCycle]
            w.level=behind ? NSWindow.Level(rawValue:Int(CGWindowLevelForKey(.desktopIconWindow))+1):.statusBar
            let v=Weather(frame:NSRect(origin:.zero,size:b.size))
            v.yard=yard
            v.pickup = { [weak self] point,r,velocity in self?.yard.create(point,r,velocity) }
            v.origin=CGPoint(x:b.minX,y:NSScreen.screens[0].frame.height-b.maxY)
            w.contentView=v;v.reset();panels.append(w)
            if !paused {w.orderFrontRegardless()}
        }
        yard.views=views
        yard.piles.forEach{if paused {$0.orderOut(nil)} else {$0.orderFrontRegardless()}}
        frame=0
    }
    func update(){
        if paused {return}
        if frame%3==0 && !behind {
            let list=CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements],kCGNullWindowID) as? [[String:Any]] ?? []
            views.forEach{$0.sync(list)}
        }
        frame+=1;views.forEach{$0.step()};yard.advance()
        if CommandLine.arguments.contains("--test") && frame==1 {
            for v in views {precondition(v.truck?.isValid == true); v.plow = -30;v.ridges[0]!.h=Array(repeating:8,count:v.ridges[0]!.h.count)}
        }
        if CommandLine.arguments.contains("--test") && frame==45 {
            let v=views[0], ground=v.ridges[0]!
            precondition(ground.h[26]<8)
            precondition(ground.h.max()!>15)
            for _ in 0...Int(v.width/5)+40 {v.push()}
            precondition(v.plow == -100)
            print("Plow exited safely")
            let area=v.window!.frame
            ground.h=Array(repeating:0,count:ground.h.count)
            yard.create(CGPoint(x:area.minX+100,y:area.minY),10)
            yard.create(CGPoint(x:area.minX+300,y:area.minY),15)
            let figure=yard.piles[1]
            for r:F in [10,6] {yard.create(CGPoint(x:figure.frame.midX,y:figure.frame.maxY-3),r)}
            yard.create(CGPoint(x:area.minX+300,y:area.minY+110),9)
            precondition(yard.piles.count==3)
            v.plow = -30
            for _ in 0..<26 {v.push()}
            let firstLoad=ground.h.reduce(0,+)
            precondition(yard.piles.count==2 && firstLoad>60)
            for _ in 0..<40 {v.push()}
            precondition(yard.piles.count==1 && ground.h.reduce(0,+)>firstLoad+200 && !v.crumbs.isEmpty)
            for _ in 0..<Int(v.width/5)+40 {v.push()}
            precondition(ground.h.reduce(0,+)==0 && yard.piles.count==1 && v.crumbs.isEmpty)
            print("Plow collected ball and snowman, cleared snow, spared raised ball")
            yard.clear()
            ground.h=Array(repeating:8,count:ground.h.count)
            let ledge=Ridge(CGRect(x:100,y:180,width:320,height:200))
            ledge.h=Array(repeating:7,count:ledge.h.count)
            v.ridges[70]=ledge;v.order=[70,0];v.plow=160
            precondition(v.takeTruck(CGPoint(x:100,y:v.height-25)))
            v.push();precondition(v.plow==160)
            v.releaseTruck(CGPoint(x:200,y:220))
            precondition(v.route==70 && v.plow==100)
            for _ in 0..<20 {v.push()}
            let before=v.truckRect
            ledge.rect.origin.x+=25;ledge.rect.origin.y+=10
            precondition(v.truckRect.minX==before.minX+25 && v.truckRect.minY==before.minY+10)
            for _ in 0..<80 {v.push();precondition(v.parked || v.falling.isEmpty)}
            precondition(ledge.h.prefix(20).allSatisfy{$0==7} && ledge.h.dropFirst(20).allSatisfy{$0==0} && ground.h.allSatisfy{$0==8} && v.parked)
            let lower=Ridge(CGRect(x:380,y:390,width:260,height:120))
            v.ridges[71]=lower;v.order=[70,71,0]
            for _ in 0..<100 {v.settle();v.push()}
            let mass=F(ledge.h.count-20)*7
            precondition(abs(lower.h.reduce(0,+)-mass)<0.001 && v.parked && v.falling.isEmpty)
            precondition(v.takeTruck(CGPoint(x:v.truckRect.midX,y:v.truckRect.midY)))
            v.releaseTruck(CGPoint(x:380,y:400))
            for _ in 0..<Int(v.height/20)+120 {v.push();v.settle()}
            precondition(v.parked && v.route==71 && v.falling.isEmpty)
            precondition(abs(ground.h.reduce(0,+)-F(ground.h.count)*8-mass)<0.001)
            print("Snow conserved across two windows and floor, parking and re-drag passed")
            v.releaseTruck(CGPoint(x:243,y:v.height-1))
            v.push()
            precondition(v.route==0 && v.plow==243 && ground.h[47]==8 && ground.h[48]==0)
            v.dispatch(70,at:ledge.rect.maxX);v.push()
            precondition(v.parked)
            let anchor=v.truckRect.minX
            let info:[String:Any]=[kCGWindowNumber as String:71,kCGWindowLayer as String:0,kCGWindowBounds as String:lower.rect.offsetBy(dx:v.origin.x,dy:v.origin.y).dictionaryRepresentation]
            v.sync([info])
            precondition(v.airborne != nil)
            for _ in 0..<50 where v.airborne != nil {v.push()}
            precondition(v.route==71 && v.airborne==nil && v.truckRect.minX==anchor)
            v.push();v.push()
            precondition(v.truckRect.minX==anchor+5)
            v.sync([])
            for _ in 0..<Int(v.height/30)+40 where v.airborne != nil {v.push()}
            precondition(v.route==0 && v.airborne==nil && v.truckRect.minX==anchor+5)
            v.push();v.push()
            precondition(v.truckRect.minX==anchor+10)
            print("Drop at cursor, parked fall to window, moving fall to ground and restart passed")
            v.dispatch(0);v.ridges[71]=nil
            ground.h=Array(repeating:8,count:ground.h.count)
            v.ridges[70]=nil;v.order=[0]
            let top=Ridge(CGRect(x:100,y:100,width:400,height:120))
            top.h=Array(repeating:5,count:top.h.count)
            let below=Ridge(CGRect(x:60,y:300,width:180,height:100))
            v.ridges[80]=top;v.ridges[81]=below;v.order=[80,81,0]
            let initial=ground.h.reduce(0,+)
            v.resizeSnow(top,to:CGRect(x:201,y:100,width:299,height:120),id:80)
            precondition(!v.falling.isEmpty && v.falling.allSatisfy{$0.x<201})
            for _ in 0..<60 {v.settle()}
            precondition(abs(below.h.reduce(0,+)-101)<0.001)
            v.resizeSnow(top,to:CGRect(x:201,y:100,width:199,height:120),id:80)
            precondition(!v.falling.isEmpty && v.falling.allSatisfy{$0.x>=400})
            for _ in 0..<Int(v.height/20)+60 {v.settle()}
            let deposited=ground.h.reduce(0,+)-initial
            precondition(deposited>0 && abs(deposited+below.h.reduce(0,+)+top.h.reduce(0,+)-410)<0.001)
            v.ridges=[0:ground];v.order=[0]
            ground.h=Array(repeating:8,count:ground.h.count)
            print("Left and right resize, landing and mass conservation passed")
            let b=NSScreen.screens[0].visibleFrame
            for i in 0...2 {
                v.cursor=CGPoint(x:200+F(i)*150,y:v.height-2);v.amount=0
                v.sweep(CGPoint(x:v.cursor.x+[130,60,15][i],y:v.height-2))
                precondition(v.amount>0); print("Collected",v.amount)
                v.pickup?(CGPoint(x:b.midX+F(i)*100,y:b.minY+30),v.radius,.zero)
            }
            let balls=yard.piles
            let radii=balls.map{($0.contentView as! StackView).sizes[0]}
            print("Radii",radii)
            precondition(radii[0]==15 && radii[0]>radii[1] && radii[1]>radii[2])
            balls[0].setFrameOrigin(CGPoint(x:balls[1].frame.minX,y:balls[1].frame.maxY-3))
            yard.land(balls[0])
            precondition(yard.piles.count==3)
            balls[0].setFrameOrigin(CGPoint(x:b.midX,y:b.minY+30))
            for i in 1...2 {
                let f=balls[0].frame
                balls[i].setFrameOrigin(CGPoint(x:f.minX+5,y:f.maxY-3))
                yard.land(balls[i])
                precondition(yard.piles.count==3-i)
            }
            let snow=balls[0].contentView as! StackView
            precondition(snow.count==3)
            snow.display()
            print("Snowman assembled",snow.bounds)
            let panel=balls[0]
            let shelf=Ridge(CGRect(x:100,y:300,width:400,height:150))
            shelf.h=Array(repeating:8,count:shelf.h.count)
            v.ridges=[101:shelf,0:ground];v.order=[101,0]
            let screen=v.window!.frame
            panel.setFrameOrigin(CGPoint(x:screen.minX+180,y:screen.maxY-100))
            for _ in 0..<25 {yard.advance()}
            precondition(snow.support==101 && shelf.h[19]<2)
            let old=panel.frame.origin
            shelf.rect.origin.x+=42;shelf.rect.origin.y+=20
            yard.advance()
            precondition(panel.frame.minX==old.x+42 && panel.frame.minY==old.y-20)
            v.ridges[101]=nil;v.order=[0]
            for _ in 0..<Int(v.height/30)+40 {yard.advance()}
            precondition(panel.frame.minY==screen.minY)
            func doubleClick(_ w:NSPanel){
                let event=NSEvent.mouseEvent(with:.leftMouseDown,location:NSPoint(x:16,y:5),modifierFlags:[],timestamp:0,windowNumber:w.windowNumber,context:nil,eventNumber:2,clickCount:2,pressure:1)!
                w.contentView!.mouseDown(with:event)
                precondition(yard.piles.isEmpty)
            }
            doubleClick(panel)
            yard.create(CGPoint(x:screen.minX+100,y:screen.minY),5)
            let single=yard.piles[0]
            yard.grow(single,from:CGPoint(x:screen.minX+60,y:screen.minY))
            precondition((single.contentView as! StackView).sizes[0]>5)
            doubleClick(single)
            var gesture=ThrowMotion()
            gesture.record(.zero,0);gesture.record(CGPoint(x:30,y:15),0.05)
            let launch=gesture.velocity(CGPoint(x:30,y:15),0.05)
            precondition(launch==CGPoint(x:20,y:10) && gesture.velocity(CGPoint(x:30,y:15),0.2) == .zero)
            for onWindow in [true,false] {
                shelf.rect.origin=CGPoint(x:100,y:300);shelf.rect.size.width=800
                if onWindow {v.ridges[101]=shelf;v.order=[101,0]}
                else {v.ridges[101]=nil;v.order=[0]}
                let floorY=onWindow ? screen.maxY-300:screen.minY
                let initial=CGPoint(x:screen.minX+150,y:floorY+100)
                yard.create(initial,15,launch)
                let w=yard.piles[0]
                yard.advance()
                precondition(w.frame.midX>initial.x && w.frame.minY>initial.y)
                var rebound=false
                for _ in 0..<60 {
                    let before=w.frame.minY
                    yard.advance()
                    if before==floorY && w.frame.minY>before {rebound=true}
                }
                precondition(rebound && w.frame.minY==floorY)
                yard.remove(w)
            }
            var previous:F=0
            for speed:F in [10,76] {
                let x=screen.midX
                yard.create(CGPoint(x:x,y:screen.minY),15)
                let man=yard.piles[0]
                for r:F in [10,6] {yard.create(CGPoint(x:x,y:man.frame.maxY-3),r)}
                precondition(yard.piles.count==1)
                yard.create(CGPoint(x:x-speed/2-9,y:screen.minY+43),4,CGPoint(x:speed,y:1.55))
                yard.advance()
                precondition(yard.piles.count==4)
                let parts=yard.piles.suffix(3).map{$0.contentView as! StackView}
                precondition(parts.map{$0.sizes[0]} == [15,10,6])
                let energy=parts.map{hypot($0.vx,$0.speed)}.reduce(0,+)
                precondition(energy>previous);previous=energy
                for _ in 0..<10 {yard.advance()}
                precondition(yard.piles.count==4)
                print("Impact",speed,"combined speed",energy)
                yard.clear()
            }
            precondition(v.penguin?.isValid==true)
            let ice=Ridge(CGRect(x:50,y:200,width:600,height:120))
            ice.h=Array(repeating:7,count:ice.h.count)
            v.ridges[8]=ice;v.order=[8,0]
            let bird=Penguin(250,193,8,50);bird.face=1;bird.slide=30;v.birds=[bird]
            v.waddle();precondition(bird.x==254 && v.glide?.isValid==true);v.display()
            v.dispatch(8,at:230);v.waddle();precondition(bird.vy<0 && bird.support==nil)
            v.drive(true)
            let right=NSEvent.keyEvent(with:.keyDown,location:.zero,modifierFlags:[],timestamp:0,windowNumber:v.window!.windowNumber,context:nil,characters:"",charactersIgnoringModifiers:"",isARepeat:false,keyCode:124)!
            v.keyDown(with:right)
            precondition(v.driver?.x==235 && ice.h[37]==0)
            for _ in 0..<Int(v.width/5)+2 {v.steer()}
            precondition(v.driver != nil && v.truckRect.maxX==v.width)
            v.keys=[123]
            for _ in 0..<Int(v.width/5)+2 {v.steer()}
            precondition(v.truckRect.minX==0)
            let second=Ridge(CGRect(x:150,y:360,width:400,height:100))
            v.ridges[9]=second;v.order=[8,9,0]
            precondition(v.takeTruck(CGPoint(x:v.truckRect.midX,y:v.truckRect.midY)))
            v.releaseTruck(CGPoint(x:322,y:375))
            precondition(v.driver==CGPoint(x:322,y:360))
            for key:UInt16 in [125,126] {
                v.keyDown(with:NSEvent.keyEvent(with:.keyDown,location:.zero,modifierFlags:[],timestamp:0,windowNumber:v.window!.windowNumber,context:nil,characters:"",charactersIgnoringModifiers:"",isARepeat:false,keyCode:key)!)
                precondition(v.driver==CGPoint(x:322,y:360) && v.keys.isEmpty)
            }
            v.keys=[123];v.steer();precondition(v.driver==CGPoint(x:317,y:360))
            v.drive(false);precondition(v.driver==nil && v.route==9)
            print("Manual drag, horizontal-only driving and slide image passed")
            let upper=Ridge(CGRect(x:210,y:145,width:230,height:90))
            let middle=Ridge(CGRect(x:150,y:270,width:390,height:90))
            v.ridges=[8:upper,9:middle,0:ground];v.order=[8,9,0]
            for dir in [1,-1] {
                v.dispatch(8,at:dir>0 ? 438:212);v.drive(true)
                v.face=F(dir);v.keys=[dir>0 ? 124:123];v.push()
                precondition(v.airborne != nil && v.driver!.y>145)
                for _ in 0..<50 where v.airborne != nil {v.push()}
                precondition(v.route==9 && v.driver?.y==270 && v.face==F(dir))
                let x=v.driver!.x
                v.push();precondition(v.driver!.x==x+5*F(dir))
                for _ in 0..<30 where v.airborne==nil {v.push()}
                precondition(v.airborne != nil)
                v.keys.removeAll()
                let fallingX=v.driver!.x
                for _ in 0..<Int(v.height/30)+40 {v.push()}
                precondition(v.route==0 && v.driver==CGPoint(x:fallingX,y:v.height))
                v.keys=[dir>0 ? 124:123];v.push()
                precondition(v.driver!.x==fallingX+5*F(dir))
                v.drive(false)
            }
            print("Manual falls both ways, held arrows, released arrows and ground control passed")
            let track=Ridge(CGRect(x:0,y:200,width:680,height:100))
            v.ridges=[8:track,0:ground];v.order=[8,0]
            for dir in [1,-1] {
                track.h=Array(repeating:8,count:track.h.count)
                let total=track.h.reduce(0,+)
                v.dispatch(8,at:dir>0 ? 150:530)
                v.drive(true);v.face=F(dir);v.keys=[dir>0 ? 124:123]
                for _ in 0..<45 {v.steer()}
                let before=track.h
                let pos=Int(v.plow/5)
                precondition((1...5).allSatisfy{before[pos+dir*$0]>8})
                precondition(abs(before.reduce(0,+)-total)<0.001 && before.max()!<=47)
                v.drive(false);precondition(track.h==before)
                v.push();precondition(track.h.max()!<=47)
            }
            track.h=Array(repeating:20,count:track.h.count)
            v.dispatch(8,at:150);v.drive(true);v.keys=[124]
            for _ in 0..<92 {v.steer()}
            let compressed=track.h
            precondition((track.edgeMass[1] ?? 0)>0)
            v.drive(false);precondition(track.h==compressed)
            for _ in 0..<20 {v.push()}
            precondition(v.parked && track.edgeMass.isEmpty)
            print("Bidirectional drifts, full ledge and seamless automatic handoff passed")
            print("Penguins, dodge, manual truck, edge stops and automatic mode passed")
            print("Throw, window and floor bounce, snow impact passed")
            print("Gravity, window tracking, growth and removal passed")
            yard.clear()
            print("Screens",views.count,"ledges",views.map{$0.order.count-1},"particles",views.map{$0.flakes.count})
            if CommandLine.arguments.contains("--preview") {
                MainActor.assumeIsolated {
                for open in [false,true] {
                let renderer=ImageRenderer(content:FlurryPanel(owner:self,pickerOpen:open))
                renderer.scale=2
                let bitmap=NSBitmapImageRep(cgImage:renderer.cgImage!)
                try! bitmap.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:open ? "picker.png":"panel.png"))
                }
                showPanel()
                precondition(popover.isShown)
                popover.performClose(nil)
                }
            }
            NSApp.terminate(nil)
        }
    }
    let popover=NSPopover()
    func menu(){
        popover.behavior = .transient
        popover.contentSize=NSSize(width:336,height:492)
        item.button?.target=self
        item.button?.action=#selector(showPanel)
        item.button?.sendAction(on:[.leftMouseUp,.rightMouseUp])
    }
    @objc func showPanel(){
        if popover.isShown {popover.performClose(nil);return}
        guard let button=item.button else{return}
        popover.contentViewController=NSHostingController(rootView:FlurryPanel(owner:self))
        popover.show(relativeTo:button.bounds,of:button,preferredEdge:.minY)
        popover.contentViewController?.view.window?.level = .popUpMenu
    }
    func choose(_ tag:Int){
        switch tag {
        case 0...9: mode=tag;prefs.set(mode,forKey:"weather");rebuild()
        case 10...12: intensity=tag-10;prefs.set(intensity,forKey:"amount");views.forEach{$0.flakes=[]}
        case 13: paused.toggle();rebuild()
        case 14: lights.toggle();prefs.set(lights,forKey:"lights")
        case 15: behind.toggle();prefs.set(behind,forKey:"behind");rebuild()
        case 17: views.forEach{$0.drive(false);$0.dispatch(0)}
        case 23: prefs.set(!prefs.bool(forKey:"penguins"),forKey:"penguins")
        case 22: yard.clear()
        case 18: views.forEach{$0.reset()}
        default:NSApp.terminate(nil)
        }
    }
}
let app=NSApplication.shared
app.setActivationPolicy(.accessory)
let controller=Controller()
app.delegate=controller
app.run()
