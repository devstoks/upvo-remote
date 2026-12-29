"""Gera a identidade do Upvo remote.

Marca: um controle de cabeça para baixo. As empunhaduras são o U e os analógicos, os olhos.
Fundo: paisagem própria (serras e lago ao anoitecer), já desfocada para os painéis de vidro.
"""
import cairosvg, io
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
# corpo + olhos vazados (evenodd). Caixa: x 12..88, y 14..84, centro 50,49
BODY='M13 26 C14 14 27 12 32 22 L39 39 C41 44 44 46 50 46 C56 46 59 44 61 39 L68 22 C73 12 86 14 87 26 L88 57 C89 75 79 84 65 84 H35 C21 84 11 75 12 57 Z'
EYE='M{0} 64 a7.5 7.5 0 1 0 15 0 a7.5 7.5 0 1 0 -15 0 Z'
MARK=BODY+' '+EYE.format(24.5)+' '+EYE.format(60.5)
DEFS='''<defs><linearGradient id="w" gradientUnits="userSpaceOnUse" x1="0" y1="14" x2="0" y2="84"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#C0A0FF"/></linearGradient>
<linearGradient id="t" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7A3BF0"/><stop offset=".5" stop-color="#3A1880"/><stop offset="1" stop-color="#10081F"/></linearGradient>
<radialGradient id="h" cx=".5" cy=".05" r=".8"><stop offset="0" stop-color="#D9C2FF" stop-opacity=".5"/><stop offset="1" stop-color="#D9C2FF" stop-opacity="0"/></radialGradient></defs>'''
def mark(fill='url(#w)'): return f'<path fill-rule="evenodd" fill="{fill}" d="{MARK}"/>'
def svg(w,h,body): return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">{DEFS}{body}</svg>'
def png(name,s,w,h=None): Image.open(io.BytesIO(cairosvg.svg2png(s.encode(),output_width=w,output_height=h))).save(name)
def tile(shape,size,scale):
    k=size*scale/100
    return ''.join(shape.format(f) for f in('url(#t)','url(#h)'))+f'<g transform="translate({size/2-50*k} {size/2-49*k}) scale({k})">{mark()}</g>'
def text(s,weight,size,x,y,fill):
    f=instantiateVariableFont(TTFont('Outfit.ttf'),{'wght':weight}); gs=f.getGlyphSet(); cm=f.getBestCmap(); k=size/f['head'].unitsPerEm; out=''
    for c in s:
        p=SVGPathPen(gs); gs[cm[ord(c)]].draw(p); out+=f'<path transform="translate({x} {y}) scale({k} {-k})" d="{p.getCommands()}"/>'; x+=gs[cm[ord(c)]].width*k
    return f'<g fill="{fill}">{out}</g>',x
def landscape(w,h,seed=7):
    """Céu violeta, névoa, serras em camadas e o reflexo no lago."""
    rng=np.random.default_rng(seed); top,mid,hor=map(np.array,((24,13,48),(66,34,126),(158,116,226)))
    H=int(h*.62); y=np.linspace(0,1,H)[:,None]
    sky=np.where(y<.55,top+(mid-top)*(y/.55),mid+(hor-mid)*np.clip((y-.55)/.45,0,1)**1.3)
    im=Image.fromarray(np.repeat(sky[:,None,:],w,1).clip(0,255).astype('uint8'))
    haze=Image.new('RGB',(w,H),(176,136,238))
    for n,(base,amp,col,fog) in enumerate(((.60,.20,(112,76,184),.30),(.74,.20,(74,44,138),.24),(.88,.17,(40,22,82),.14))):
        x=np.arange(w); r=np.zeros(w)
        for o in range(1,7):
            pts=rng.uniform(-1,1,int(3*2**o*w/1600)+3); r+=np.interp(x,np.linspace(0,w,len(pts)),pts)/2.15**o
        r=H*(base-amp*r/np.abs(r).max()*1.0)
        layer=Image.new('RGB',(w,H),col); g=Image.linear_gradient('L').resize((w,H)).point(lambda v:int(max(0,v-90)*1.5*fog*1.2))
        layer=Image.composite(haze,layer,g); m=Image.new('L',(w,H)); ImageDraw.Draw(m).polygon([(0,H),*zip(x.tolist(),r.tolist()),(w,H)],fill=255)
        im.paste(layer,(0,0),m)
    out=Image.new('RGB',(w,h)); out.paste(im,(0,0)); ref=im.transpose(Image.FLIP_TOP_BOTTOM).crop((0,0,w,h-H))
    ref=Image.blend(ref,Image.new('RGB',ref.size,(12,6,26)),.45); out.paste(ref,(0,H))
    out=out.filter(ImageFilter.GaussianBlur(min(w,h)*.016)); a=np.asarray(out).astype('f4')
    yy=np.linspace(0,1,h)[:,None,None]; a*=(1-.55*np.clip((yy-.55)/.45,0,1))*.85
    return Image.fromarray(a.clip(0,255).astype('uint8'))
if __name__=='__main__':
    png('orbit-mark.png',svg(100,100,f'<g transform="translate(0 1)">{mark()}</g>'),1024)
    png('icon-tile.png',svg(1024,1024,f'<g transform="translate(64 64)">{tile("<rect width=%s896%s height=%s896%s rx=%s206%s fill=%s{}%s/>".replace("%s",chr(34)),896,.72)}</g>'),1024)
    png('icon-full.png',svg(512,512,tile('<rect width="512" height="512" fill="{}"/>',512,.68)),512)
    png('icon-round.png',svg(192,192,f'<g transform="translate(8 8)">{tile("<circle cx=%s88%s cy=%s88%s r=%s88%s fill=%s{}%s/>".replace("%s",chr(34)),176,.64)}</g>'),192)
    png('icon-square.png',svg(192,192,f'<g transform="translate(8 8)">{tile("<rect width=%s176%s height=%s176%s rx=%s40%s fill=%s{}%s/>".replace("%s",chr(34)),176,.72)}</g>'),192)
    a,x=text('Upvo',600,300,410,460,'#F6F2FC'); b,x2=text('remote',300,300,x+62,460,'#CDB4FF')
    s=1960/x2; png('orbit-play-wordmark.png',svg(2172,724,f'<g transform="translate({(2172-x2*s)/2} {362-355*s}) scale({s})"><g transform="translate(0 193) scale(3.3)">{mark()}</g>{a}{b}</g>'),2172,724)
    a,x=text('Upvo',600,64,196,202,'#F6F2FC'); b,x2=text('remote',300,64,x+13,202,'#CDB4FF')
    png('banner.png',svg(640,360,f'<rect width="640" height="360" fill="url(#t)"/><g transform="translate({(640-x2-100)/2} 0)"><g transform="translate(100 140) scale(.82)">{mark()}</g>{a}{b}</g>'),640)
    landscape(1586,992).save('bitpress-background.png'); landscape(900,1950,11).resize((720,1560)).save('background-phone.webp',quality=82)
    # Peças do app nativo: a fonte em pesos fixos (o Qt não escolhe peso em fonte variável em todo sistema) e os ícones de linha.
    import os
    os.makedirs('fonts',exist_ok=True); os.makedirs('icons',exist_ok=True)
    for name,wght in (('Light',300),('Regular',400),('SemiBold',600)):
        f=instantiateVariableFont(TTFont('Outfit.ttf'),{'wght':wght}); family='Outfit' if name=='Regular' else 'Outfit '+name
        for r in list(f['name'].names):
            if r.nameID in (16,17,21,22,25): f['name'].removeNames(nameID=r.nameID)
        for i,v in ((1,family),(2,'Regular'),(3,f'Upvo;{family}'),(4,family),(6,'Outfit-'+name)): f['name'].setName(v,i,3,1,0x409); f['name'].setName(v,i,1,0,0)
        f['OS/2'].usWeightClass=wght if name!='SemiBold' else 600; f.save(f'fonts/Outfit-{name}.ttf')
    LINE={'screen':'<rect x="3" y="4.5" width="18" height="12.5" rx="3"/><path d="M8.500 20.500h7"/>',
     'screen-off':'<path d="M8.500 4.500H18a3 3 0 0 1 3 3V14a3 3 0 0 1-.4 1.500M17 17H6a3 3 0 0 1-3-3V7.500a3 3 0 0 1 1.200-2.400M8.500 20.500h7M3.500 3.500l17 17"/>',
     'pad-off':'<path d="M11 7h6a5 5 0 0 1 4.900 6l-.5 2.600M15 15H9l-1.700 2a2.600 2.600 0 0 1-4.600-1l-.6-3A5 5 0 0 1 6 7.100M3.500 3.500l17 17"/>',
     'sound':'<path d="M4 9.500v5h3.200L12 18.500v-13L7.200 9.500z"/><path d="M15.500 9.200a4 4 0 0 1 0 5.600M18.200 6.500a7.800 7.800 0 0 1 0 11"/>',
     'sound-off':'<path d="M4 9.500v5h3.200L12 18.500v-13L7.200 9.500zM16 9.500l5 5M21 9.500l-5 5"/>',
     'full':'<path d="M4 9V6.500A2.500 2.500 0 0 1 6.500 4H9M15 4h2.500A2.500 2.500 0 0 1 20 6.500V9M20 15v2.500a2.500 2.500 0 0 1-2.500 2.500H15M9 20H6.500A2.500 2.500 0 0 1 4 17.500V15"/>',
     'full-off':'<path d="M9 4v2.500A2.500 2.500 0 0 1 6.500 9H4M20 9h-2.500A2.500 2.500 0 0 1 15 6.500V4M15 20v-2.500a2.500 2.500 0 0 1 2.500-2.500H20M4 15h2.500A2.500 2.500 0 0 1 9 17.500V20"/>',
     'apart':'<path d="M13 5H7a3 3 0 0 0-3 3v9a3 3 0 0 0 3 3h9a3 3 0 0 0 3-3v-6"/><path d="M15 4h5v5M20 4l-8 8"/>',
     'back-in':'<path d="M13 5H7a3 3 0 0 0-3 3v9a3 3 0 0 0 3 3h9a3 3 0 0 0 3-3v-6"/><path d="M12 7v5h5M12 12l8-8"/>',
     'leave':'<path d="M10 4H7a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h3M15 8l4 4-4 4M19 12H9.500"/>',
     'quality':'<path d="M11 4c.6 4.200 2.300 6 6.500 6.600-4.200.6-5.900 2.400-6.500 6.600-.6-4.200-2.300-6-6.500-6.600C8.700 10 10.400 8.200 11 4zM18.500 15.500c.25 1.700.9 2.400 2.500 2.700-1.600.25-2.250.95-2.500 2.600-.25-1.650-.9-2.350-2.500-2.600 1.600-.3 2.250-1 2.500-2.700z"/>',
     'guide':'<circle cx="12" cy="12" r="8.500"/><path d="M9.700 9.500a2.400 2.400 0 1 1 3.600 2.100c-.9.5-1.300 1-1.300 1.900M12 16.700v.01"/>',
     'play':'<path d="M8 5.800v12.400a1 1 0 0 0 1.500.86l10-6.200a1 1 0 0 0 0-1.720l-10-6.200A1 1 0 0 0 8 5.800z" fill="#F8F5FF"/>',
     'home':'<path d="M4 11 12 4l8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/>',
     'console':'<rect x="3" y="5" width="18" height="11" rx="2.5"/><path d="M8 20h8M12 16v4"/>',
     'playback':'<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
     'controls':'<path d="M7 7h10a5 5 0 0 1 4.900 6l-.6 3a2.600 2.600 0 0 1-4.600 1L15 15H9l-1.700 2a2.600 2.600 0 0 1-4.600-1l-.6-3A5 5 0 0 1 7 7z"/><path d="M8 9.500v3M6.500 11h3M15.500 10v.01M17.500 12v.01"/>',
     'settings':'<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M18.400 5.600l-2.100 2.100M7.700 16.300l-2.100 2.100"/>',
     'wifi':'<path d="M3.500 9.500c5-4.700 12-4.700 17 0M6.500 13c3.300-3 7.700-3 11 0M9.500 16.300c1.600-1.300 3.400-1.300 5 0M12 19.500v.01"/>',
     'arrow':'<path d="M9 6l6 6-6 6"/>','down':'<path d="M6 9l6 6 6-6"/>','up':'<path d="M6 15l6-6 6 6"/>','globe':'<circle cx="12" cy="12" r="8.500"/><path d="M3.500 12h17M12 3.500c5 5 5 12 0 17c-5-5-5-12 0-17"/>','friends':'<circle cx="9" cy="8.500" r="3.500"/><path d="M2.500 19.500c.4-3.900 3-6 6.500-6s6.100 2.100 6.500 6M15.500 5.300a3.500 3.500 0 0 1 0 6.400M18 14.200c2 .8 3.200 2.600 3.500 5.300"/>',
     'keyboard':'<rect x="2.500" y="6" width="19" height="12" rx="2.500"/><path d="M6 10v.01M9 10v.01M12 10v.01M15 10v.01M18 10v.01M7 14h10"/>',
     'mouse':'<rect x="6.500" y="3" width="11" height="18" rx="5.500"/><path d="M12 7v3"/>'}
    for name,body in LINE.items():
        png(f'icons/{name}.png',f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#F8F5FF" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>',96)
