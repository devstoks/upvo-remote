"""Gera a identidade do UPVO Remote. Marca: um U cujo braço direito sobe em seta."""
import cairosvg, io, sys
from PIL import Image
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
G='<linearGradient id="g" gradientUnits="userSpaceOnUse" x1="18" y1="80" x2="82" y2="20"><stop offset="0" stop-color="#873BFF"/><stop offset="1" stop-color="#B78AFF"/></linearGradient>'
U='M22 36 V56 A20 20 0 0 0 62 56 V26'; H='M46 40 L62 24 L78 40'
def mark(stroke='url(#g)', w=13): return f'<g fill="none" stroke="{stroke}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"><path d="{U}"/><path d="{H}"/></g>'
BG='<radialGradient id="b" cx=".7" cy=".2" r="1"><stop offset="0" stop-color="#241041"/><stop offset=".55" stop-color="#100A19"/><stop offset="1" stop-color="#050407"/></radialGradient>'
def svg(w,h,body): return f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {w} {h}" width="{w}" height="{h}"><defs>{G}{BG}</defs>{body}</svg>'
def png(name,s,w=None,h=None,rgb=False):
    im=Image.open(io.BytesIO(cairosvg.svg2png(s.encode(),output_width=w,output_height=h)))
    (im.convert('RGB') if rgb else im).save(name)
def text(s, weight, size, x, y, fill, track=0):
    f=instantiateVariableFont(TTFont('Outfit.ttf'),{'wght':weight}); gs=f.getGlyphSet(); cm=f.getBestCmap(); k=size/f['head'].unitsPerEm; out=''
    for c in s:
        p=SVGPathPen(gs); gs[cm[ord(c)]].draw(p); out+=f'<path transform="translate({x} {y}) scale({k} {-k})" d="{p.getCommands()}"/>'; x+=gs[cm[ord(c)]].width*k+track
    return f'<g fill="{fill}">{out}</g>', x-track
# centro da marca: x (15.5+84.5)/2=50, y (17.5+82.5)/2=50
png('orbit-mark.png',svg(100,100,mark()),1254)
png('icon-tile.png',svg(1024,1024,f'<rect x="64" y="64" width="896" height="896" rx="194" fill="url(#b)"/><g transform="translate(152 152) scale(7.2)">{mark()}</g>'))
png('icon-full.png',svg(512,512,f'<rect width="512" height="512" fill="url(#b)"/><g transform="translate(41 41) scale(4.3)">{mark()}</g>'))
png('icon-round.png',svg(192,192,f'<circle cx="96" cy="96" r="88" fill="url(#b)"/><g transform="translate(26 26) scale(1.4)">{mark()}</g>'))
png('icon-square.png',svg(192,192,f'<rect x="8" y="8" width="176" height="176" rx="38" fill="url(#b)"/><g transform="translate(26 26) scale(1.4)">{mark()}</g>'))
a,x=text('UPVO',700,330,470,478,'#F6F2FC'); b,x2=text('Remote',300,330,x+75,478,'#B78AFF')
print('fim do texto',x2); s=2172/ (x2+120) if x2+60>2172 else 1; off=(2172-(x2+60)*s)/2
png('orbit-play-wordmark.png',svg(2172,724,f'<g transform="translate({off} {362-362*s}) scale({s})"><g transform="translate(60 182) scale(3.6)">{mark()}</g>{a}{b}</g>'))
png('bitpress-background.png',svg(1586,992,'<rect width="1586" height="992" fill="#050407"/><radialGradient id="p" cx=".82" cy=".05" r=".75"><stop offset="0" stop-color="#873BFF" stop-opacity=".34"/><stop offset="1" stop-color="#873BFF" stop-opacity="0"/></radialGradient><radialGradient id="q" cx=".08" cy="1" r=".6"><stop offset="0" stop-color="#5A1FC0" stop-opacity=".26"/><stop offset="1" stop-color="#5A1FC0" stop-opacity="0"/></radialGradient><rect width="1586" height="992" fill="url(#p)"/><rect width="1586" height="992" fill="url(#q)"/>'),rgb=True)
a,x=text('UPVO',700,62,190,202,'#F6F2FC'); b,x2=text('Remote',300,62,x+14,202,'#B78AFF')
png('banner.png',svg(640,360,f'<rect width="640" height="360" fill="url(#b)"/><g transform="translate({(640-x2-74)/2} 0)"><g transform="translate(74 130) scale(1)">{mark()}</g>{a}{b}</g>'),rgb=True)
