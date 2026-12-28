import json, urllib.request

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def chat(body, key):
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
