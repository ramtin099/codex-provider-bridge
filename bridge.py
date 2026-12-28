import hashlib, json, secrets, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import win32crypt

import os
root = Path(sys.executable).parent
vault = root / 'credentials.bin'
key, token, port = json.loads(win32crypt.CryptUnprotectData(vault.read_bytes(), None, None, None, 1)[1])
url = f'http://127.0.0.1:{port}'
if sys.argv[1] == 'auth':
    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for attempt in range(100):
        try:
            with local.open(url+'/health', timeout=1) as r:
                if r.read() != hashlib.sha256(token.encode()).hexdigest().encode():
                    sys.exit('Local port in use')
            print(token)
            sys.exit()
        except urllib.error.URLError:
            if attempt == 0:
                subprocess.Popen([sys.executable, 'serve'], cwd=root, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1'),
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
            time.sleep(.15)
    sys.exit('Aban bridge unavailable')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def chat(body):
    messages = []
    extra_tools = []
    if body.get('instructions'):
        messages.append(dict(role='system', content=body['instructions']))
    items = body['input']
    if isinstance(items, str):
        items = [dict(role='user', content=items)]
    for item in items:
        kind = item.get('type','message')
        if kind == 'message':
            role = item['role']
            content = item['content']
            if isinstance(content,list):
                parts = []
                for p in content:
                    if 'text' in p:
                        parts.append(dict(type='text', text=p['text']))
                    elif p['type']=='input_image':
                        parts.append(dict(type='image_url', image_url=dict(url=p['image_url'])))
                    else:
                        raise ValueError('Unsupported content '+p['type'])
                content = ''.join(p['text'] for p in parts) if all('text' in p for p in parts) else parts
            messages.append(dict(role='system' if role=='developer' else role,content=content))
        elif kind=='custom_tool_call':
            fn=dict(name=item['name'],arguments=json.dumps(dict(input=item['input'])))
            messages.append(dict(role='assistant',content=None,tool_calls=[dict(type='function',id=item['call_id'],function=fn)]))
        elif kind=='function_call':
            call = dict(type='function',id=item['call_id'],function=dict(name=item['name'],arguments=item['arguments']))
            if not messages or 'tool_calls' not in messages[-1]:
                messages.append(dict(role='assistant',content=None,tool_calls=[]))
            messages[-1]['tool_calls'].append(call)
        elif kind in ('function_call_output','custom_tool_call_output'):
            output = item['output']
            messages.append(dict(role='tool',tool_call_id=item['call_id'],content=output if isinstance(output,str) else json.dumps(output)))
        elif kind=='additional_tools':
            extra_tools.extend(item.get('tools', []))
        elif kind not in ('reasoning','item_reference'):
            raise ValueError('Unsupported input '+kind)
    payload = dict(model=body['model'],messages=messages)
    tools = []
    for t in body.get('tools',[]) + extra_tools:
        if t['type']=='custom' and t['name']=='apply_patch':
            tools.append(dict(type='function',function=dict(name='apply_patch',description=t.get('description','Apply patch'),parameters=dict(type='object',properties=dict(input=dict(type='string')),required=['input']))))
        if t['type']=='function':
            tools.append(dict(type='function',function={k:t[k] for k in ('name','description','parameters') if k in t}))
    if tools:
        payload['tools']=tools
    fmt=body.get('text',{}).get('format',{})
    if fmt.get('type')=='json_schema':
        payload['response_format']=dict(type='json_schema',json_schema={k:v for k,v in fmt.items() if k!='type'})
    req=urllib.request.Request('https://api.aban.ai/v1/chat/completions',json.dumps(payload).encode(),
        {'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=240) as r:
        return json.load(r)

stamp = vault.stat().st_mtime_ns
last = time.monotonic()
class Handler(BaseHTTPRequestHandler):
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
        if self.path!='/v1/responses' or not secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+token):
            return self.send_error(403)
        last=time.monotonic()
        try:
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            result=chat(body)
            msg=result['choices'][0]['message']
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            self.send_header('Content-Type','application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'error':{'message':f'Aban HTTP {e.code}'}}).encode())
            return
        except Exception as e:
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
            response['output'].append(dict(type='message',id='msg_'+secrets.token_hex(12),role='assistant',content=[part],status='completed'))
        for call in msg.get('tool_calls') or []:
            if call['function']['name']=='apply_patch' and any(t['type']=='custom' and t['name']=='apply_patch' for t in body.get('tools',[])):
                response['output'].append(dict(type='custom_tool_call',id='ctc_'+secrets.token_hex(12),call_id=call['id'],name='apply_patch',input=json.loads(call['function']['arguments'])['input'],status='completed'))
                continue
            response['output'].append(dict(type='function_call',id='fc_'+secrets.token_hex(12),call_id=call['id'],status='completed',**call['function']))
        for i,item in enumerate(response['output']):
            start=dict(item,status='in_progress')
            if item['type']=='message':
                start['content']=[]
            else:
                start['arguments']=''
            emit('response.output_item.added',output_index=i,item=start)
            if item['type']=='message':
                emit('response.output_text.delta',item_id=item['id'],output_index=i,content_index=0,delta=msg['content'])
            emit('response.output_item.done',output_index=i,item=item)
        u=result.get('usage',{})
        response.update(status='completed',usage=dict(input_tokens=u.get('prompt_tokens',0),output_tokens=u.get('completion_tokens',0),total_tokens=u.get('total_tokens',0)))
        emit('response.completed',response=response)

with ThreadingHTTPServer(('127.0.0.1',port),Handler) as server:
    server.timeout=2
    while vault.exists() and vault.stat().st_mtime_ns==stamp and time.monotonic()-last<3600:
        server.handle_request()

