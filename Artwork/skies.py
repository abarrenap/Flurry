"""Generate the vector landscapes used in Flurry's weather picker."""
from pathlib import Path
from random import Random
import sys
out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
palettes=[
    ('254c96','77dffc','e0f9ff'),('244676','5e9dba','89bdd1'),
    ('342575','a585ef','9273bb'),('993d45','ffb36b','ffc16c'),
    ('b05388','ffb5cc','ffe0f0'),('16535f','42bcaa','549e89'),
    ('241952','a177ff','b6bbff'),('496382','90bbcb','b9dbe1'),
    ('3064ad','b3d6f5','d6edff'),('265aab','ffce8b','fff1c8')]
for mode,(dark,sky,snow) in enumerate(palettes):
    rng=Random(76)
    s=f'''<svg xmlns="http://www.w3.org/2000/svg" width="912" height="312" viewBox="0 0 304 104">
    <defs>
    <linearGradient id="sky" x2=".24" y2="1"><stop stop-color="#{dark}"/><stop offset="1" stop-color="#{sky}"/></linearGradient>
    <linearGradient id="shade"><stop stop-color="#08172f" stop-opacity=".96"/><stop offset=".58" stop-color="#0b1c39" stop-opacity=".5"/><stop offset=".85" stop-color="#08132b" stop-opacity="0"/></linearGradient>
    <radialGradient id="halo"><stop stop-color="#ffecab" stop-opacity=".92"/><stop offset="1" stop-color="#ffffdc" stop-opacity="0"/></radialGradient>
    <clipPath id="window"><rect width="304" height="104" rx="14"/></clipPath></defs>
    <g clip-path="url(#window)"><rect width="304" height="104" fill="url(#sky)"/>'''
    if mode not in [1,2,7,8]:
        s+='<circle cx="248" cy="27" r="37" fill="url(#halo)"/><circle cx="248" cy="27" r="12" fill="#fff5c9"/>'
    if mode in [1,2,7,8]:
        for x,y in [(175,21),(262,33),(294,13)]:
            s+=f'<path fill="white" opacity=".45" d="M{x} {y}q2-9 12-6q10-21 25-2q14-3 15 8z"/>'
    if mode==2:s+='<path d="M238 14l-21 24h10l-8 17 26-25h-12z" fill="#fff2b0"/>'
    s+=f'''<path fill="#{dark}" opacity=".57" d="M0 72L127 28L158 50L196 18L233 54L278 27L304 52V104H0Z"/>
    <path fill="#{snow}" opacity=".78" d="M169 41L196 18L218 40L201 32L197 39L189 33ZM254 42L278 27L297 45L280 36L274 40L272 36Z"/>
    <path d="M0 78Q119 40 202 68T304 60V104H0Z" fill="#{dark}"/>'''
    def tree(x,y,h,color):
        return f'<path transform="translate({x} {y}) scale({h/40})" d="M0-40L-8-22H-5L-12-11H-8L-15 0H15L8-11H12L5-22H8Z" fill="{color}"/>'
    for i in range(25):
        s+=tree(rng.randint(115,308),rng.randint(70,80),rng.randint(10,26),'#19345a')
    s+=f'''<path d="M0 84Q140 67 210 77T304 71V104H0Z" fill="#{snow}"/>
    <path d="M212 82L242 88L279 82L243 78Z" fill="#112955" opacity=".38"/>
    <path d="M209 80V64L225 48L244 65V82Z" fill="#352a48"/><path d="M244 65H264V82H244Z" fill="#162844"/>
    <path d="M249 56V42H254V56" fill="#293257"/>
    <path d="M202 68L225 46H249L270 67H242L225 52L207 69Z" fill="#14223a"/>
    <path d="M202 65L224 44H250L270 64H243L225 49L204 68Z" fill="#{snow}"/>
    <path d="M223 82V69H230V82ZM214 69H219V75H214ZM248 69H253V75H248ZM256 69H261V75H256Z" fill="#ffbf52"/>
    <circle cx="226" cy="75" r="15" fill="url(#halo)" opacity=".6"/>
    <path d="M226 81Q260 88 224 104H249Q276 87 229 81Z" fill="#fff" opacity=".5"/>'''
    for x,y,h in [(185,87,42),(164,91,57),(284,87,46),(301,93,64),(143,93,38)]:
        s+=tree(x,y,h,'#0d2243')
    s+='<path d="M0 87Q126 72 224 104H0ZM254 104Q281 91 304 88V104Z" fill="#183662"/>'
    for i in range(75):
        x,y=rng.randint(50,304),rng.randint(0,104)
        if mode in (1,2):s+=f'<path d="M{x} {y}l-3 6" stroke="white" opacity=".45"/>'
        elif mode==6 and i<6:s+=f'<path d="M{x} {y}l23-12" stroke="white" opacity=".74"/>'
        elif mode in (0,3,4,5,6):
            fill={0:'fff',3:'ff9a37',4:'ffcce9',5:'fff57d',6:'fff'}[mode]
            s+=f'<ellipse cx="{x}" cy="{y}" rx="{rng.uniform(.5,1.8)}" ry="{2.4 if mode in (3,4) else 1}" fill="#{fill}" opacity=".84"/>'
    if mode==7:s+='<path d="M135 40H304V56H135ZM140 66H304V74H140Z" fill="white" opacity=".35"/>'
    s+='<rect width="304" height="104" fill="url(#shade)"/></g></svg>'
    (out/f'Sky{mode}.svg').write_text(s)
