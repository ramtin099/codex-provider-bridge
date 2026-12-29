import hashlib, json, secrets, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import win32crypt

import os, tomllib
import win32api, win32file
from chat import AbanResponseError, chat, tool_map, response_call

def selected(path):
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig")).get("model_provider") == "aban"
    except (OSError, ValueError):
        return False


root = Path(sys.executable).parent
profile = sys.argv[1].endswith("-profile")
config = root.parent / ("aban.config.toml" if profile else "config.toml")
if not selected(config):
    sys.exit(1)
vault = root / 'credentials.bin'
key, token, port = json.loads(win32crypt.CryptUnprotectData(vault.read_bytes(), None, None, None, 1)[1])
url = f'http://127.0.0.1:{port}'
if sys.argv[1] in ('auth','auth-profile'):
    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for attempt in range(100):
        try:
            with local.open(url+'/health', timeout=1) as r:
                if r.read() != hashlib.sha256(token.encode()).hexdigest().encode():
                    sys.exit('Local port in use')
            # Windowed Python has no sys.stdout. Codex supplies a redirected pipe.
            win32file.WriteFile(win32api.GetStdHandle(-11), token.encode()+b"\n")
            sys.exit()
        except urllib.error.URLError:
            if attempt == 0:
                subprocess.Popen([sys.executable, 'serve-profile' if profile else 'serve'], cwd=root, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1'),
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            time.sleep(.15)
    sys.exit('Aban bridge unavailable')

stamp = vault.stat().st_mtime_ns
last = time.monotonic()
import logging
from logging.handlers import RotatingFileHandler
log = logging.getLogger('aban')
log.setLevel(logging.INFO)
try:
    handler = RotatingFileHandler(root/'bridge.log',maxBytes=131072,backupCount=1,delay=True)
    handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
    log.addHandler(handler)
except OSError:
    pass

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.split('?')[0]=='/v1/models':
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.end_headers()
            self.wfile.write(b'{"models":[]}')
            return
        if self.path!='/health':
            return self.send_error(404)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(hashlib.sha256(token.encode()).hexdigest().encode())

    def do_POST(self):
        global last
        if not selected(config):
            return self.send_error(403)
        if self.path!='/v1/responses' or not secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+token):
            return self.send_error(403)
        last=time.monotonic()
        try:
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            request_id = secrets.token_hex(4)
            def trace(attempt,reason,count,size):
                if reason not in ('stop','length','tool_calls','content_filter'):
                    reason='other'
                log.info('%s attempt=%d finish=%s calls=%d chars=%d',request_id,attempt,reason,count,size)
            def reject(attempt,reason):
                log.info('%s attempt=%d rejected=%s',request_id,attempt,reason)
            result=chat(body,key,trace,reject)
            msg=result['choices'][0]['message']
            mapping = tool_map(body)
            calls = []
            for call in msg.get('tool_calls') or []:
                item = response_call(call, mapping)
                item['id'] = ('ctc_' if item['type']=='custom_tool_call' else 'fc_') + secrets.token_hex(12)
                calls.append(item)
        except AbanResponseError as e:
            # Codex recognizes this Responses error code as terminal. A bare HTTP
            # error can still cause it to regenerate the same request.
            response = dict(id='resp_'+secrets.token_hex(12), object='response',
                            status='failed', model=body['model'], output=[],
                            error=dict(code='invalid_prompt', message=f'Aban reply rejected: {e}'))
            event = dict(type='response.failed', sequence_number=0, response=response)
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream')
            self.send_header('Connection','close')
            self.end_headers()
            self.wfile.write(f'event: response.failed\ndata: {json.dumps(event)}\n\n'.encode())
            return
        except urllib.error.HTTPError as e:
            log.info('HTTP %d',e.code)
            self.send_response(e.code)
            self.send_header('Content-Type','application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'error':{'message':f'Aban HTTP {e.code}'}}).encode())
            return
        except Exception as e:
            log.info('error=%s',type(e).__name__)
            return self.send_error(502,type(e).__name__)
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.end_headers()
        seq=0
        def emit(event,**fields):
            nonlocal seq
            data=json.dumps(dict(type=event,sequence_number=seq,**fields))
            self.wfile.write(f'event: {event}\ndata: {data}\n\n'.encode())
            seq+=1
        response=dict(id='resp_'+secrets.token_hex(12),object='response',created_at=int(time.time()),model=body['model'],status='in_progress',output=[])
        emit('response.created',response=response)
        if msg.get('content'):
            part=dict(type='output_text',text=msg['content'],annotations=[])
            response['output'].append(dict(type='message',id='msg_'+secrets.token_hex(12),role='assistant',phase='commentary' if calls else 'final_answer',content=[part],status='completed'))
        response['output'].extend(calls)
        for i,item in enumerate(response['output']):
            start=dict(item,status='in_progress')
            if item['type']=='message':
                start['content']=[]
            else:
                start['input' if item['type']=='custom_tool_call' else 'arguments']=''
            emit('response.output_item.added',output_index=i,item=start)
            if item['type']=='message':
                emit('response.output_text.delta',item_id=item['id'],output_index=i,content_index=0,delta=msg['content'])
            emit('response.output_item.done',output_index=i,item=item)
        u=result.get('usage',{})
        response.update(status='completed',usage=dict(input_tokens=u.get('prompt_tokens',0),output_tokens=u.get('completion_tokens',0),total_tokens=u.get('total_tokens',0)))
        emit('response.completed',response=response)

with ThreadingHTTPServer(('127.0.0.1',port),Handler) as server:
    server.timeout=0.5
    while vault.exists() and vault.stat().st_mtime_ns==stamp and selected(config) and time.monotonic()-last<600:
        server.handle_request()

