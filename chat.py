import json, urllib.request

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def tool_map(body):
    groups = list(body.get('tools', []))
    for item in body['input'] if isinstance(body.get('input'), list) else []:
        if isinstance(item, dict) and item.get('type') == 'additional_tools':
            groups.extend(item.get('tools', []))
    mapping = {}
    for group in groups:
        namespace = group['name'] if group['type'] == 'namespace' else None
        for tool in group['tools'] if namespace else [group]:
            if tool['type'] not in ('custom', 'function'):
                continue
            name = tool['name']
            alias = f'{namespace}__{name}' if namespace else name
            if len(alias) > 64:
                import hashlib
                alias = alias[:51] + '_' + hashlib.sha256(alias.encode()).hexdigest()[:12]
            if alias in mapping and mapping[alias][:2] != (namespace, name):
                raise ValueError('Ambiguous tool name')
            mapping[alias] = (namespace, name, tool)
    return mapping


def response_call(call, mapping):
    fn = call['function']
    namespace, name, tool = mapping[fn['name']]
    fields = dict(name=name, call_id=call['id'], status='completed')
    if namespace:
        fields['namespace'] = namespace
    if tool['type'] == 'custom':
        return dict(type='custom_tool_call', input=json.loads(fn['arguments'])['input'], **fields)
    return dict(type='function_call', arguments=fn['arguments'], **fields)


def payload_for(body):
    messages = []
    mapping = tool_map(body)
    aliases = {(ns, name): alias for alias, (ns, name, _) in mapping.items()}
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
        elif kind in ('custom_tool_call','function_call'):
            alias = aliases.get((item.get('namespace'),item['name']),item['name'])
            args = json.dumps(dict(input=item['input'])) if kind=='custom_tool_call' else item['arguments']
            call = dict(type='function',id=item['call_id'],function=dict(name=alias,arguments=args))
            if not messages or 'tool_calls' not in messages[-1]:
                messages.append(dict(role='assistant',content=None,tool_calls=[]))
            messages[-1]['tool_calls'].append(call)
        elif kind in ('function_call_output','custom_tool_call_output'):
            output = item['output']
            messages.append(dict(role='tool',tool_call_id=item['call_id'],content=output if isinstance(output,str) else json.dumps(output)))
        elif kind not in ('additional_tools','reasoning','item_reference'):
            raise ValueError('Unsupported input '+kind)
    payload = dict(model=body['model'],messages=messages)
    effort = (body.get('reasoning') or {}).get('effort')
    if effort:
        payload['reasoning_effort'] = effort
    tools = []
    for alias, (namespace, name, tool) in mapping.items():
        description = tool.get('description','')
        params = tool.get('parameters', dict(type='object',properties={}))
        if tool['type']=='custom':
            params = dict(type='object', properties=dict(input=dict(type='string')), required=['input'])
            description = 'Pass the raw tool input as the input string. ' + description
        tools.append(dict(type='function',function=dict(name=alias,description=description,parameters=params)))
    if tools:
        payload['tools']=tools
        if body.get('tool_choice') in ('auto','none','required'):
            payload['tool_choice']=body['tool_choice']
        if 'parallel_tool_calls' in body:
            payload['parallel_tool_calls']=body['parallel_tool_calls']
    fmt=body.get('text',{}).get('format',{})
    if fmt.get('type')=='json_schema':
        payload['response_format']=dict(type='json_schema',json_schema={k:v for k,v in fmt.items() if k!='type'})
    return payload


def chat(body, key):
    payload = payload_for(body)
    req=urllib.request.Request('https://api.aban.ai/v1/chat/completions',json.dumps(payload).encode(),
        {'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=240) as r:
        return json.load(r)
