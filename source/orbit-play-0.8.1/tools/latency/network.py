"""A bridge between two networks: argv = if_ps5 if_friend upload_mbit download_mbit one_way_ms loss_percent queue_ms"""
import socket,sys,threading,time,random,heapq
a,b=sys.argv[1:3]; up,down,delay,loss,qms=map(float,sys.argv[3:8])
def sock(n):
    s=socket.socket(socket.AF_PACKET,socket.SOCK_RAW,socket.htons(3)); s.bind((n,0)); s.setsockopt(socket.SOL_SOCKET,33,1<<23) ; return s
A,B=sock(a),sock(b)
def way(i,o,rate):
    q=[]; c=threading.Condition(); free=[0.0]; n=[0]
    def out():
        while 1:
            with c:
                while not q: c.wait()
                t,_,d=q[0]; w=t-time.monotonic()
                if w>0.0003: c.wait(w); continue
                heapq.heappop(q)
            try: o.send(d)
            except OSError: pass
    threading.Thread(target=out,daemon=True).start()
    while 1:
        d,ad=i.recvfrom(65535)
        if ad[2]==4: continue
        now=time.monotonic(); start=max(now,free[0])
        big=len(d)>200
        if (start-now)*1000>qms or (big and random.random()*100<loss): continue
        free[0]=start+len(d)*8/(rate*1e6)
        with c: n[0]+=1; heapq.heappush(q,(free[0]+delay/1000,n[0],d)); c.notify()
threading.Thread(target=way,args=(A,B,up),daemon=True).start(); way(B,A,down)
