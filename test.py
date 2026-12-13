import sys,os,json,time,urllib.request as u,concurrent.futures as cf,pathlib,math,statistics
url,token=sys.argv[1].split('#')
def req(path,d=None,api=False,wrong=False):
    r=u.Request(('http://127.0.0.1:18481' if api else url.rstrip('/'))+path,json.dumps(d).encode() if d!=None else None,{'Authorization':'Bearer '+('invalid' if wrong else key if api else token),'Content-Type':'application/json'})
    try:
        with u.build_opener(u.ProxyHandler({})).open(r,timeout=200) as res:
            return res.status,res.read().decode()
    except u.HTTPError as e:return e.code,e.read().decode()
def ui(p,d={}):
    status,b=req('/'+p,d)
    assert status==200,b
    return json.loads(b)
key=ui('state')['key']
model=pathlib.Path(sys.argv[2]).resolve()
ui('import',dict(path=str(model),sha='2e8040ceae7815abe0dcb3540b9995eaa1fa0d2ca9e797d0a635ae4433c68c2d'))
results=[]
pool=cf.ThreadPoolExecutor(8)
def call(n=12,stream=False):
    if n>100:return req('/v1/completions',dict(model='demo',prompt=' a'* (1450 if n>1000 else 750),max_tokens=200,temperature=0),True)
    return req('/v1/chat/completions',dict(model='demo',messages=[dict(role='user',content='Count from one to one thousand in words, in order.')],stream=stream,max_tokens=n,temperature=0),True)
def launch(layers,parallel,batch,ctx,timeout=60,rpm=200):
    ui('save',dict(name='demo',port=18481,model=model.name,layers=layers,threads=1 if timeout==1 else 4,context=ctx,batch=batch,parallel=parallel,timeout=timeout,tokens=min(ctx-1,2000),queue=2,rpm=rpm,temperature=.2))
    ui('start',dict(name='demo'))
    while (s:=ui('state'))['status']=='Loading':time.sleep(.2)
    print(s['status'],s['engine'][:2],flush=True)
    assert s['status']=='Ready'
    return s
for profile,args in [('Low Memory',(0,1,64,1024)),('Balanced',(99,2,256,2048)),('High Throughput',(99,4,512,2048)),('Low Latency',(99,1,256,2048))]:
    s=launch(*args)
    assert req('/health',None,True,True)[0]==401 and req('/v1/models',None,True)[0]==200
    assert call(-1)[0]==400
    code,stream=call(stream=True)
    assert code==200 and '[DONE]' in stream and 'completion_tokens' in stream,(code,stream[:300])
    assert req('/v1/completions',dict(model='demo',prompt='Hello',max_tokens=3),True)[0]==200
    for clients in ([1,2,4] if profile=='Balanced' else [1]):
        def timed(i):
            t=time.perf_counter()
            code,body=call()
            return [code,round((time.perf_counter()-t)*1000,2),json.loads(body)['usage']['completion_tokens'] if code==200 else 0]
        t=time.perf_counter()
        with cf.ThreadPoolExecutor(clients) as workers:rows=list(workers.map(timed,range(8)))
        elapsed=time.perf_counter()-t
        ms=sorted(x[1] for x in rows)
        result=dict(profile=profile,clients=clients,loadSeconds=s['load'],engine=s['engine'],rps=8/elapsed,tokensPerSecond=sum(x[2] for x in rows)/elapsed,p50=statistics.median(ms),p95=ms[-1],errors=sum(x[0]!=200 for x in rows),rows=rows)
        print(profile,clients,result['rps'],result['errors'],flush=True)
        results.append(result)
        pathlib.Path('benchmark.json').write_text(json.dumps(results,indent=2))
        assert not result['errors']
    if profile=='Low Memory':
        jobs=[pool.submit(call,900) for i in range(4)]
        time.sleep(.025)
        snap=ui('state')
        assert snap['metrics']['queued']>0,snap['metrics']
        for row in snap['requests']:
            if row['status'] in ('Running','Queued'):req('/cancel',dict(id=row['id']))
        codes=[j.result()[0] for j in jobs]
        print('cancel + queue',codes,flush=True)
        assert 429 in codes and 503 in codes
    ui('stop')
launch(0,1,64,2048,1,1)
codes=[call(1800)[0],call()[0]]
print('deadline + rate',codes,flush=True)
assert codes==[504,429]
ui('stop')
if 'stay' in sys.argv:
    launch(99,2,256,2048)
    for i in range(4):call(stream=True)
else:ui('quit')



