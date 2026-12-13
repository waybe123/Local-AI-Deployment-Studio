from base import *
import base, hashlib, subprocess as sp, shutil, ctypes, winreg, re, http.client, urllib.request, statistics, math, uuid
home=folder('LocalAIDeploymentStudio')
db=home/'library.json'
library=json.loads(db.read_text()) if db.exists() else dict(models={},configs={})
models,configs=library.values()
key=secrets.token_hex(32)
lock=threading.RLock()
state=dict(status='Stopped',download='',hardware={},name='',load=None)
proc=api=None
recent=deque(maxlen=500)
live={}
rate=deque()
totals=[0,0,0]
clock=time.monotonic
digest='2e8040ceae7815abe0dcb3540b9995eaa1fa0d2ca9e797d0a635ae4433c68c2d'
tiny='SmolLM2-135M-Instruct-Q4_K_M.gguf'
def hardware():
    cpu=winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'HARDWARE\DESCRIPTION\System\CentralProcessor\0'),'ProcessorNameString')[0]
    while True:
        m=(ctypes.c_ulonglong*8)()
        m[0]=64
        ctypes.windll.kernel32.GlobalMemoryStatusEx(m)
        h=dict(cpu=cpu,ram=m[1]>>20,free=m[2]>>20,disk=shutil.disk_usage(home).free>>30,gpu='Unavailable',cuda='Unknown')
        try:
            smi=str(Path(os.environ['SystemRoot'])/'System32/nvidia-smi.exe')
            a=sp.check_output([smi,'--query-gpu=name,memory.total,memory.free,utilization.gpu','--format=csv,noheader,nounits'],timeout=4,text=True).splitlines()[0].split(', ')
            h.update(gpu=a[0],vram=int(a[1]),available=int(a[2]),util=int(a[3]))
            v=ctypes.c_int()
            if ctypes.WinDLL('nvcuda.dll',winmode=2048).cuDriverGetVersion(ctypes.byref(v))==0:h['cuda']=f'{v.value//1000}.{v.value%1000//10}'
        except Exception:pass
        state['hardware']=h
        time.sleep(2)
def inspect(path,expected=''):
    p=Path(path)
    require(p.is_absolute() and not str(p).startswith(chr(92)) and p.suffix.lower()=='.gguf' and p.is_file(),'Select an absolute local GGUF file')
    with p.open('rb') as f:
        require(f.read(4)==b'GGUF','Bad GGUF signature')
        version=int.from_bytes(f.read(4),'little')
        require(version in (2,3),'Unsupported GGUF version')
        f.seek(0)
        sha=hashlib.file_digest(f,'sha256').hexdigest()
    require(not expected or expected.lower()==sha,'SHA-256 mismatch')
    return dict(path=str(p),sha=sha,version=version,MiB=p.stat().st_size>>20,license='Apache-2.0' if sha==digest else 'Check publisher terms')
def download():
    p=home/tiny
    try:
        tmp=p.with_suffix('.part')
        with urllib.request.urlopen('https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/resolve/main/'+tiny,timeout=45) as r,tmp.open('wb') as f:
            while b:=r.read(262144):
                f.write(b)
                state['download']=f'{f.tell()*100//105454432}%'
        with tmp.open('rb') as f:require(hashlib.file_digest(f,'sha256').hexdigest()==digest)
        tmp.replace(p)
        with lock:
            models[tiny]=inspect(p,digest)
            save(db,library)
        state['download']='Verified'
    except Exception as e:state['download']='Download failed • '+type(e).__name__
def validate(c):
    require(re.fullmatch('[A-Za-z0-9_-]{1,48}',c['name']),'Use letters, digits, - or _')
    require(c['model'] in models,'Register model first')
    for k,a,b in [('port',1024,65535),('context',512,16384),('layers',0,200),('threads',1,24),('batch',16,2048),('parallel',1,4),('timeout',1,300),('tokens',1,4096),('queue',1,32),('rpm',1,600)]:
        number(c,k,a,b)
    require(0<=c['temperature']<=2 and c['tokens']<c['context'],'Check temperature and context')
def metrics():
    with lock:
        rows=list(recent)
        lat=sorted(i['ms'] for i in rows)
        tt=[i['first'] for i in rows if i['first']!=None]
        now=clock()
        return dict(total=totals[0],success=totals[1],failed=totals[2],active=sum(i['status']=='Running' for i in live.values()),queued=sum(i['status']=='Queued' for i in live.values()),rps=sum(i['end']>now-10 for i in rows)/10,avgMs=round(statistics.mean(lat),2) if lat else None,p50Ms=lat[(len(lat)-1)//2] if lat else None,p95Ms=lat[math.ceil(.95*len(lat))-1] if lat else None,firstMs=round(statistics.mean(tt),2) if tt else None,tokensPerSec=round(sum(i['tokens'] for i in rows)*1000/max(1,sum(i['ms'] for i in rows)),2) if rows else None,uptime=int(now-state['since']) if state['status']=='Ready' else 0)
def proxy(h,d):
    s=h.server
    c=s.config
    path=h.path
    if h.command=='GET':
        if path=='/metrics':return h.send(200,metrics())
        if path=='/health':return h.send(200,{'status':state['status']})
        if path=='/v1/models':return h.send(200,dict(object='list',data=[dict(id=c['name'],object='model',owned_by='local')]))
        return h.fail(404,'Unknown route')
    require(path in ['/v1/chat/completions','/v1/completions'] and d['model']==c['name'],'Check route and model')
    field='prompt' if path=='/v1/completions' else 'messages'
    require(set(d)<=set(['model',field,'temperature','max_tokens','stream','stream_options','top_p','seed']),'Unsupported parameter')
    if field=='prompt':require(isinstance(d[field],str) and d[field])
    else:
        require(isinstance(d[field],list) and 0<len(d[field])<=128)
        for m in d[field]:require(m['role'] in ['system','user','assistant'] and isinstance(m['content'],str) and len(m)==2)
    d.setdefault('max_tokens',c['tokens'])
    number(d,'max_tokens',1,c['tokens'])
    stream=d.get('stream',False)
    require(type(stream)==bool and 0<=d.setdefault('temperature',c['temperature'])<=2 and 0<=d.get('top_p',1)<=1)
    if 'seed' in d:number(d,'seed',0,2147483647)
    d.pop('stream_options',None)
    if stream:d['stream_options']={'include_usage':True}
    start=clock()
    ident=uuid.uuid4().hex[:10]
    row=dict(id=ident,status='Queued',tokens=0,first=None)
    stop=threading.Event()
    conn=http.client.HTTPConnection(HOST,s.engine,timeout=c['timeout'])
    def cancel():
        stop.set()
        if conn.sock:
            try:conn.sock.shutdown(2)
            except Exception:pass
    with lock:
        while rate and rate[0]<start-60:rate.popleft()
        if len(rate)>=c['rpm'] or len(live)>=c['parallel']+c['queue']:
            totals[0]+=1;totals[2]+=1
            return h.fail(429,'Capacity or rate limit reached')
        rate.append(start)
        totals[0]+=1
        row['cancel']=cancel
        live[ident]=row
    timer=threading.Timer(c['timeout'],cancel)
    timer.start()
    acquired=sent=ok=False
    try:
        while not stop.is_set():
            if s.slots.acquire(timeout=.05):
                acquired=True
                break
        if stop.is_set():raise TimeoutError()
        row['status']='Running'
        conn.request('POST',path,json.dumps(d),{'Authorization':'Bearer '+s.secret,'Content-Type':'application/json'})
        r=conn.getresponse()
        if r.status!=200:return h.fail(r.status,'Inference failed. Check prompt length and parameters.')
        if stream:
            h.send_response(200)
            h.send_header('Content-Type','text/event-stream')
            h.end_headers()
            sent=True
            for line in r:
                if stop.is_set():raise TimeoutError()
                if line.startswith(b'data: '):
                    if line.strip()==b'data: [DONE]':ok=True
                    else:
                        part=json.loads(line[6:])
                        if row['first']==None and any(x.get('text') or x.get('delta',{}).get('content') for x in part.get('choices',[])):row['first']=round(1000*(clock()-start),2)
                        if part.get('usage'):row['tokens']=part['usage']['completion_tokens']
                h.wfile.write(line)
        else:
            result=json.load(r)
            row['tokens']=result['usage']['completion_tokens']
            h.send(200,result)
            ok=True
    except Exception:
        if not sent:h.fail(504 if clock()-start>=c['timeout'] else 503,'Interrupted or deadline exceeded')
    finally:
        timer.cancel()
        conn.close()
        if acquired:s.slots.release()
        with lock:
            live.pop(ident)
            del row['cancel']
            row.update(status='Success' if ok else 'Timeout' if clock()-start>=c['timeout'] else 'Cancelled' if stop.is_set() else 'Failed',ms=round(1000*(clock()-start),2),end=clock())
            recent.appendleft(row)
            totals[1 if ok else 2]+=1
def stop():
    global proc,api
    if api:
        if getattr(api,'running',False):api.shutdown()
        api.server_close()
        api=None
    for item in list(live.values()):item['cancel']()
    if proc:
        proc.terminate()
        proc.wait(8)
        proc=None
    state.update(status='Stopped',name='')
    log('Service stopped')
def start(c):
    global proc,api
    require(proc is None and not live,'Stop the current deployment first')
    validate(c)
    m=models[c['model']]
    inspect(m['path'],m['sha'])
    if c['layers']:
        require(state['hardware'].get('available',99999)>m['MiB']+350,'Insufficient free VRAM')
    try:
        api=Server((HOST,c['port']),Handler)
        api.ui=base.ui.ui
        api.is_ui=False
        api.key=key
        api.limit=262144
        api.action=proxy
        api.config=c
        api.secret=secrets.token_hex(32)
        api.slots=threading.BoundedSemaphore(c['parallel'])
        with socket.socket() as sock:
            sock.bind((HOST,0))
            api.engine=sock.getsockname()[1]
        args=['engine/llama-server.exe','--host',HOST,'--port',api.engine,'-lv',4,'--no-webui','--offline','--api-key',api.secret,'-m',m['path'],'-a',c['name'],'-ngl',c['layers'],'-t',c['threads'],'-b',c['batch'],'-c',c['context']*c['parallel'],'-np',c['parallel']]
        if not c['layers']:args+=['--device','none','--no-op-offload']
        state.update(status='Loading',name=c['name'],port=c['port'],load=None,engine=[])
        t=clock()
        proc=sp.Popen(list(map(str,args)),stdout=sp.DEVNULL,stderr=sp.PIPE,creationflags=sp.CREATE_NO_WINDOW,env={k:v for k,v in os.environ.items() if not k.startswith('LLAMA_')})
        def read(p):
            for b in p.stderr:
                line=b.decode(errors='replace')
                match=re.search(r'offloaded \d+/\d+ layers to GPU|using device [\w:]+|CPU_Mapped model buffer size\s*=\s*[\d.]+ MiB',line)
                if match and p==proc and len(state['engine'])<3:state['engine'].append(match[0])
        spawn(read,proc)
        spawn(watch,proc,api,t)
    except Exception:
        stop()
        raise ValueError('Check API port and engine installation')
def watch(p,s,t):
    while proc==p and clock()-t<180 and p.poll()==None:
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://{HOST}:{s.engine}/health',timeout=1) as r:
                if r.status==200:
                    with lock:
                        if p!=proc:return
                        recent.clear();rate.clear();totals[:]=[0,0,0]
                        s.running=True
                        spawn(s.serve_forever,.1)
                        state.update(status='Ready',load=round(clock()-t,3),since=clock())
                        log('Inference service ready')
                    p.wait()
                    break
        except OSError:time.sleep(.15)
    with lock:
        if proc==p:
            stop()
            state.update(status='Failed • check model, memory and GPU driver')
            log(state['status'])
def action(path,d):
    with lock:
        if path=='/state':return dict(**state,**library,key=key,metrics=metrics(),logs=list(events),requests=[{k:v for k,v in x.items() if k!='cancel'} for x in list(live.values())+list(recent)[:40]])
        if path=='/download':
            require('%' not in state['download'])
            state['download']='0%'
            spawn(download)
        elif path=='/import':
            info=inspect(d['path'],d.get('sha'))
            name=Path(info['path']).name
            require(name not in models or models[name]['sha']==info['sha'],'Name already registered')
            models[name]=info
        elif path=='/remove':
            require(all(c['model']!=d['name'] for c in configs.values()),'Delete associated configurations first')
            del models[d['name']]
        elif path=='/save':
            validate(d)
            require(state['name']!=d['name'],'Stop before editing')
            configs[d['name']]=d
        elif path=='/delete':
            require(state['name']!=d['name'],'Stop before deleting')
            del configs[d['name']]
        elif path=='/stop':stop()
        elif path in ['/start','/restart']:
            if path=='/restart':stop()
            start(configs[d['name']])
        elif path=='/cancel':live[d['id']]['cancel']()
        else:raise ValueError('Unknown operation')
        save(db,library)
        return {}
spawn(hardware)
serve(action,stop)


