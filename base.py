import os, sys, json, socket, secrets, time, threading, webbrowser, traceback
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from collections import deque

HOST='127.0.0.1'
ui_key=secrets.token_hex(32)
events=deque(maxlen=80)
def log(msg):
    events.append(time.strftime('%H:%M:%S  ')+msg)
def spawn(fn,*args):
    t=threading.Thread(target=fn,args=args,daemon=True)
    t.start()
    return t
def require(test,msg='Invalid input'):
    if not test: raise ValueError(msg)
def number(d,k,minimum,maximum):
    n=d[k]
    require(type(n)==int and minimum<=n<=maximum,f'{k} must be {minimum}–{maximum}')
    return n
def save(path,data):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data),encoding='utf8')
    tmp.replace(path)
def folder(name):
    d=Path(os.environ.get('STUDIO_HOME',Path(os.environ['LOCALAPPDATA'])/name))
    d.mkdir(exist_ok=True,parents=True)
    return d
class Server(ThreadingHTTPServer):
    allow_reuse_address=False
    request_queue_size=32
    def get_request(self):
        s,a=super().get_request()
        s.settimeout(15)
        return s,a
    def handle_error(self,*args): log('Connection interrupted')
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,status,obj,mime='application/json'):
        body=obj if isinstance(obj,bytes) else json.dumps(obj,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self' http://127.0.0.1:*; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)
    def fail(self,status,msg):
        self.send(status,{'error':{'message':msg,'code':status}})
    def do_GET(self):
        try:
            host=f'{HOST}:{self.server.server_port}'
            origin=self.headers.get('Origin')
            if self.headers.get('Host')!=host or origin and origin!='http://'+self.server.ui:
                return self.fail(403,'Local origin required')
            if origin:
                self.cors=origin
            if self.command=='OPTIONS':
                return self.send(204,b'')
            if self.server.is_ui and self.path=='/' and self.command=='GET':
                return self.send(200,Path('index.html').read_bytes(),'text/html; charset=utf-8')
            if not secrets.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+self.server.key).encode()):
                return self.fail(401,'Invalid local token')
            size=int(self.headers.get('Content-Length',0))
            if not 0<=size<=self.server.limit or self.headers.get('Transfer-Encoding'):return self.fail(413,'Body too large')
            data=json.loads(self.rfile.read(size)) if size else {}
            require(isinstance(data,dict))
            if self.server.is_ui:
                require(self.command=='POST')
                if self.path=='/quit':
                    self.send(200,{})
                    spawn(self.server.shutdown)
                    return
                self.send(200,self.server.action(self.path,data))
            else:self.server.action(self,data)
        except (ConnectionError,TimeoutError): pass
        except ValueError as e:self.fail(400,str(e)[:250])
        except (KeyError,TypeError,IndexError):self.fail(400,'Missing or invalid field')
        except Exception as e:
            log(type(e).__name__)
            self.fail(500,'Operation failed. Check files, ports and available resources.')
    do_POST=do_OPTIONS=do_GET
    def end_headers(self):
        if hasattr(self,'cors'):
            self.send_header('Access-Control-Allow-Origin',self.cors)
            self.send_header('Access-Control-Allow-Headers','Authorization, Content-Type')
            self.send_header('Access-Control-Allow-Methods','GET, POST, OPTIONS')
        super().end_headers()
def serve(action,cleanup):
    global ui
    ui=Server((HOST,0),Handler)
    ui.ui=f'{HOST}:{ui.server_port}'
    ui.key=ui_key
    ui.action=action
    ui.is_ui=True
    ui.limit=16000000
    url='http://'+ui.ui+'/#'+ui_key
    print('Local console: '+url,flush=True)
    if not os.getenv('STUDIO_TEST'):webbrowser.open(url)
    try:ui.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        ui.server_close()
        cleanup()
