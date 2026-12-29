import json, re, urllib.request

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


class AbanResponseError(ValueError):
    """A provider response the bridge cannot safely forward. Messages are safe to log."""

    def __init__(self, message, rejected_custom_tool=None):
        super().__init__(message)
        self.rejected_custom_tool = rejected_custom_tool


def custom_argument(namespace, name):
    if name == 'apply_patch':
        return 'patch'
    if name == 'exec' and namespace in (None, 'functions'):
        return 'code'
    return 'input'


def response_call(call, mapping):
    if not isinstance(call, dict) or not isinstance(call.get('id'), str) or not call['id']:
        raise AbanResponseError('missing tool call id')
    fn = call.get('function')
    if not isinstance(fn, dict) or not isinstance(fn.get('name'), str):
        raise AbanResponseError('missing function name')
    match = mapping.get(fn['name'])
    if match is None:
        # A dotted name unambiguously identifies a registered namespace and tool.
        matches = [entry for entry in mapping.values()
                   if entry[0] and fn['name'] == f'{entry[0]}.{entry[1]}']
        if len(matches) != 1:
            raise AbanResponseError('unregistered tool name')
        match = matches[0]
    namespace, name, tool = match
    custom_tool = (namespace, name) if tool['type'] == 'custom' else None
    arguments = fn.get('arguments')
    if not isinstance(arguments, str):
        raise AbanResponseError('missing JSON tool arguments', custom_tool)
    try:
        params = json.loads(arguments)
    except ValueError:
        raise AbanResponseError('invalid JSON tool arguments', custom_tool) from None
    if not isinstance(params, dict):
        raise AbanResponseError('tool arguments must be a JSON object', custom_tool)
    fields = dict(name=name, call_id=call['id'], status='completed')
    if namespace:
        fields['namespace'] = namespace
    if tool['type'] == 'custom':
        if name == 'apply_patch':
            if len(params) == 1:
                # The API sometimes uses a different field for a patch. An intact
                # patch envelope identifies the payload without guessing at commands.
                patch = next(iter(params.values()))
                if isinstance(patch, str):
                    lines = patch.strip().splitlines()
                    if len(lines) >= 3 and lines[0] == '*** Begin Patch' and lines[-1] == '*** End Patch':
                        return dict(type='custom_tool_call', input=patch.strip(), **fields)
            raise AbanResponseError('apply_patch requires a complete patch in one string field', custom_tool)
        field = custom_argument(namespace, name)
        for key in (field, 'input'):
            if params.keys() == {key} and isinstance(params[key], str):
                return dict(type='custom_tool_call', input=params[key], **fields)
        raise AbanResponseError(f'custom tool arguments require one string field named {field}', custom_tool)
    return dict(type='function_call', arguments=arguments, **fields)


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
            if kind == 'custom_tool_call':
                field = custom_argument(item.get('namespace'), item['name'])
                args = json.dumps({field: item['input']})
            else:
                args = item['arguments']
            call = dict(type='function',id=item['call_id'],function=dict(name=alias,arguments=args))
            if not messages or messages[-1]['role'] != 'assistant':
                messages.append(dict(role='assistant',content=None,tool_calls=[]))
            messages[-1].setdefault('tool_calls', []).append(call)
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
            field = custom_argument(namespace, name)
            params = dict(type='object', properties={field: dict(type='string')},
                          required=[field], additionalProperties=False)
            description = f'Supply a JSON object with one string field named "{field}" containing the raw tool input. ' + description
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


PROGRESS = re.compile(
    r"\bI(?:['’]ll| will| am going to)\s+(?:now |also |then |first )?(?:run|test|check|inspect|implement|fix|build|continue|start|update|edit|verify|create|add|write|complete|finish|save)\b"
    r"|(?:الان|حالا|سپس|در ادامه|مرحله بعد|ادامه می|تکمیل می|اجرا می|بررسی می|تست می|پیاده.سازی می).{0,180}می[ ‌]?(?:کنم|دهم|دم|سازم|نویسم|گیرم)"
    r"|ادامه می[ ‌]?(?:دهم|دم)", re.I | re.S)

GUIDANCE = ("For actionable work, include the appropriate tool call in the same response as a progress update. "
            "Text alone ends the turn. Respect the user's scope, approvals and stop requests. "
            "Use the advertised tool names and argument schemas exactly. "
            "Use prior tool results and avoid checking or editing the same lines repeatedly. "
            "After making the required edits, run the relevant verification and report its result. "
            "Give a final answer when done, blocked, or waiting for user input.")


def chat(body, key, trace=None, on_rejection=None):
    payload = payload_for(body)
    mapping = tool_map(body)
    active = bool(payload.get('tools')) and payload.get('tool_choice','auto') == 'auto' and 'response_format' not in payload
    if active:
        payload['messages'].insert(0,dict(role='system',content=GUIDANCE))
    for attempt in range(2):
        result = request_chat(payload,key)
        choice = result['choices'][0]
        msg = choice['message']
        reason = choice.get('finish_reason')
        calls = msg.get('tool_calls') or []
        text = msg.get('content') or ''
        if trace:
            trace(attempt,reason,len(calls),len(text))
        try:
            if reason == 'content_filter':
                raise AbanResponseError('response filtered')
            if reason == 'length':
                raise AbanResponseError('response reached the output limit')
            if (reason == 'tool_calls' and not calls) or not (calls or text):
                raise AbanResponseError('empty or incomplete reply')
            ids = set()
            for call in calls:
                item = response_call(call, mapping)
                if item['call_id'] in ids:
                    raise AbanResponseError('duplicate tool call id')
                ids.add(item['call_id'])
        except AbanResponseError as error:
            if on_rejection:
                on_rejection(attempt, str(error))
            if attempt or not active or reason == 'content_filter':
                raise
            payload['messages'][0]['content'] += (
                f" The previous reply was unusable because of this adapter validation error: {error}. "
                "Only generate the next small, necessary step. For tool calls, use the exact advertised "
                "function name and a complete JSON object matching its schema.")
            if error.rejected_custom_tool:
                # Retry with a regular shell tool only if Codex supplied it for this request.
                # Codex still applies its own workspace and approval rules to the new call.
                shell_available = any(name in ('exec_command', 'shell_command')
                                      and tool['type'] == 'function'
                                      for _, name, tool in mapping.values())
                if shell_available:
                    mapping = {alias: entry for alias, entry in mapping.items()
                               if entry[:2] != error.rejected_custom_tool}
                    payload['tools'] = [spec for spec in payload['tools']
                                        if spec['function']['name'] in mapping]
                    payload['messages'][0]['content'] += (
                        " The rejected custom tool is unavailable for this retry. If appropriate and "
                        "authorized, use the advertised regular command tool for the next step.")
            continue
        if (attempt or not active or calls or reason!='stop' or len(text)>900
                or '?' in text or '؟' in text or not PROGRESS.search(text)):
            return result
        # Regenerate from the same history. Never replay a returned tool call.
        payload['messages'][0]['content'] += (
            " Your previous draft ended with a promise of future work. If authorized and still needed, "
            "take that next step now using tools. Otherwise answer directly or explain the blocker.")


def request_chat(payload,key):
    req=urllib.request.Request('https://api.aban.ai/v1/chat/completions',json.dumps(payload).encode(),
        {'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=240) as r:
        return json.load(r)
