"""Loopback-only UI/API for the disconnected text harness."""
import argparse
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
from urllib.parse import urlsplit
from src.harness_runner import HarnessService
from src.harness_contracts import Conflict

WEB=Path(__file__).resolve().parent/'web'
STATIC={'/':('index.html','text/html'),'/harness':('index.html','text/html'),
        '/app.js':('app.js','text/javascript'),'/app.css':('app.css','text/css')}

def strict_json(raw):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError('중복 JSON 필드입니다.')
            result[k]=v
        return result
    value=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('잘못된 숫자입니다.')))
    if not isinstance(value,dict):raise ValueError('JSON 객체가 필요합니다.')
    return value

class LocalServer(ThreadingHTTPServer):
    daemon_threads=False
    def __init__(self,port=8766,service=None):
        self.harness=service or HarnessService();self.csrf=secrets.token_urlsafe(32)
        super().__init__(('127.0.0.1',port),Handler)
        self.origin=f'http://127.0.0.1:{self.server_port}'
    def get_request(self):
        conn,address=super().get_request();conn.settimeout(15);return conn,address
    def server_close(self):
        super().server_close();self.harness.close()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,status,raw,mime):
        self.send_response(status)
        for k,v in {'Content-Type':mime,'Content-Length':str(len(raw)),'Cache-Control':'no-store',
                    'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
                    'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}.items():self.send_header(k,v)
        self.end_headers();self.wfile.write(raw)
    def reply(self,status,data):self.send(status,json.dumps(data,ensure_ascii=False,allow_nan=False).encode(),'application/json; charset=utf-8')
    def checked_path(self,post=False):
        if self.headers.get_all('Host')!=[f'127.0.0.1:{self.server.server_port}']:raise PermissionError('로컬 주소를 사용하세요.')
        origin=self.headers.get_all('Origin')
        if origin is not None and origin!=[self.server.origin]:raise PermissionError('다른 사이트 요청입니다.')
        if post and origin!=[self.server.origin]:raise PermissionError('이 화면에서 요청하세요.')
        if self.headers.get('Sec-Fetch-Site') in ('cross-site','same-site'):raise PermissionError('다른 사이트 요청입니다.')
        url=urlsplit(self.path)
        if url.scheme or url.netloc or url.query or url.fragment or '%' in url.path:raise ValueError('잘못된 경로입니다.')
        return url.path
    def handle_error(self,e):
        self.reply(403 if isinstance(e,PermissionError) else 409 if isinstance(e,Conflict) else 400,{'error':str(e)})
    def do_GET(self):
        try:
            path=self.checked_path()
            if path in STATIC:
                file,mime=STATIC[path];self.send(200,(WEB/file).read_bytes(),mime+'; charset=utf-8')
            elif path=='/api/bootstrap':self.reply(200,{'csrf':self.server.csrf,'schema_version':1,'connected_agents':[],'execution_enabled':False,'prompt_pipeline':self.server.harness.pipeline.status()})
            elif match:=re.fullmatch('/api/runs/([0-9a-f]{32})(/export)?',path):
                if match[2]:self.send(200,self.server.harness.export(match[1]),'text/plain; charset=utf-8')
                else:self.reply(200,self.server.harness.get(match[1]))
            else:self.reply(404,{'error':'지원하지 않는 경로입니다.'})
        except (ValueError,OSError,KeyError,TypeError) as e:self.handle_error(e)
    def do_POST(self):
        try:
            path=self.checked_path(post=True)
            if self.headers.get_all('X-CSRF-Token')!=[self.server.csrf]:raise PermissionError('화면을 새로 고치세요.')
            lengths=self.headers.get_all('Content-Length') or []
            if self.headers.get_all('Content-Type')!=['application/json'] or self.headers.get('Transfer-Encoding') or len(lengths)!=1 or not lengths[0].isdigit() or not 0<int(lengths[0])<=64000:raise ValueError('요청 형식·크기를 확인하세요.')
            size=int(lengths[0]);raw=self.rfile.read(size)
            if len(raw)!=size:raise ValueError('요청이 잘렸습니다.')
            body=strict_json(raw)
            if path=='/api/runs':self.reply(201,self.server.harness.create(body))
            elif path=='/api/prompt-runs':self.reply(201,self.server.harness.pipeline.create(body))
            elif match:=re.fullmatch('/api/runs/([0-9a-f]{32})/(claim|result|fail|approve|rework|cancel|intent_approve|intent_select|example_select)',path):self.reply(200,self.server.harness.action(match[1],body,match[2]))
            else:self.reply(404,{'error':'지원하지 않는 경로입니다.'})
        except (ValueError,OSError,KeyError,TypeError) as e:self.handle_error(e)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8766);args=parser.parse_args()
    server=LocalServer(args.port)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
