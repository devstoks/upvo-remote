"""Joins as real friends do and compares two clocks that are the same one: when the relay got each picture
and when each friend had all of it; when a friend moved a stick and when the PS5 side had it."""
import os,sys,tempfile,threading,time,struct,subprocess,json
from unittest import mock
from orbit_play import friends,link,screen
from orbit_play.helper import Helper
from orbit_play.service import Service
from orbit_play.storage import Store
ps5,code,link.PUBLIC_SERVER=sys.argv[1:4]; V=int(os.environ['VIEW'])
owner=Helper(ps5); owner.unlock(code); owner.link('POST','setup',server=link.PUBLIC_SERVER,network='Home')
s=Service(Store(tempfile.mkdtemp())); s.probe=mock.Mock(read=lambda:{'connected':False}); s.refresh=lambda:None
invite=owner.link('POST','invite')['code']; s.start('friend_join',{'name':'A','target':invite})
def person():
    end=time.monotonic()+50
    while time.monotonic()<end:
        w=[p for p in owner.request('GET','/v1/room')['people'] if p['state']=='waiting']
        if w: owner.request('POST',f"/v1/room/{w[0]['id']}/allow"); return
        time.sleep(.1)
    raise SystemExit('no request '+str(s.visit.snapshot()))
person()
end=time.monotonic()+30
while s.visit.snapshot()['pad']!='live':
    if time.monotonic()>end: raise SystemExit('no controller '+str(s.visit.snapshot()))
    time.sleep(.1)
v=s.visit; ch=v.channel; addr,port,ticket=ch.address,ch.port,ch.ticket
got=[]; stop=False
def view(n,tk):
    c=screen.connect(addr,port,tk,20)
    modes=set()
    for k,d in screen.packets(c):
        if k==b'V': got.append((n,struct.unpack('>I',d[6:10])[0],time.monotonic()))
        if stop: return
import http.client
tickets=[ticket]
for n in range(1,V):
    h=http.client.HTTPConnection(addr,port,timeout=10); h.request('POST','/v1/room/ask',headers={'X-Orbit-Play-Client':'1','X-Upvo-Name':'V%d'%n}); tickets.append(json.loads(h.getresponse().read())['ticket']); person(); time.sleep(.5)
for n,t in enumerate(tickets): threading.Thread(target=view,args=(n,t),daemon=True).start()
time.sleep(6); t0=time.monotonic(); pads=[]
root=os.environ['ROOTD']; b=0
import random
while time.monotonic()-t0<18:
    n=(len(pads)%120)+3; t=time.monotonic(); ch.set(friends.KEYS,[0,n,128,128,128,0,0]); ok=None
    while time.monotonic()-t<3 and not ok:
        for f in ('pad-remote','pad-0','pad-1','pad-2'):
            try: x=open(root+'/'+f).read().split()
            except OSError: continue
            if len(x)>2 and x[1 if f=='pad-remote' else 2]==str(n): ok=time.monotonic()
        time.sleep(.0005)
    pads.append((ok or t+3)-t); time.sleep(.08+random.random()*.05)
stop=True; time.sleep(.3)
sent=dict((int(a),float(b)) for a,b in (l.split() for l in open(root+'/when')))
lat=[t-sent[i] for n,i,t in got if i in sent and t>t0 and t-sent[i]<30]
P=lambda x,p:sorted(x)[min(len(x)-1,int(len(x)*p))]*1000
fps=len([1 for n,i,t in got if t>t0])/V/(time.monotonic()-t0)
if not lat: raise SystemExit(('nothing arrived',len(got),len(sent),got[:2],list(sent.items())[:2]))
if os.environ.get('LOG'):
    base=min(t for n,i,t in got)
    for n in range(V):
        row={}
        for m,i,t in got:
            if m==n and i in sent: row.setdefault(int(t-base),[]).append((t-sent[i])*1000)
        print(n,' '.join('%d:%d/%d'%(k,len(v),sorted(v)[len(v)//2]) for k,v in sorted(row.items())))
print('%-34s picture: median %5.0f  p95 %5.0f ms | %4.1f fps | controls: median %4.0f  p95 %4.0f ms'%(os.environ['NAME'],P(lat,.5),P(lat,.95),fps,P(pads,.5),P(pads,.95)),flush=True)
os._exit(0)
