import unittest
import json
from unittest.mock import patch
from chat import AbanResponseError, chat, payload_for, response_call, tool_map


class AdapterTests(unittest.TestCase):
    def test_namespace_roundtrip(self):
        group = dict(type="namespace",name="functions",tools=[
            dict(type="custom",name="exec"),dict(type="function",name="wait")])
        body = dict(model="example",reasoning={"effort":"high"},
                    input=[dict(type="additional_tools",tools=[group])])
        payload = payload_for(body)
        self.assertEqual(payload["reasoning_effort"],"high")
        self.assertEqual([t["function"]["name"] for t in payload["tools"]],["functions__exec","functions__wait"])
        call = dict(id="one",function=dict(name="functions__exec",arguments='{"input": "text(4)"}'))
        item = response_call(call,tool_map(body))
        self.assertEqual((item["namespace"],item["name"],item["input"]),("functions","exec","text(4)"))
        body["input"].extend([item,dict(type="custom_tool_call_output",call_id="one",output="4")])
        messages = payload_for(body)["messages"]
        self.assertEqual(messages[0]["tool_calls"][0]["function"]["name"], "functions__exec")
        self.assertEqual(json.loads(messages[0]["tool_calls"][0]["function"]["arguments"]), {"code": "text(4)"})
        self.assertEqual(messages[1]["tool_call_id"],"one")

    def test_reject_unknown_call(self):
        with self.assertRaisesRegex(AbanResponseError, 'unregistered tool'):
            response_call(dict(id='x', function=dict(name="unknown")), {})

    def test_validate_custom_arguments_and_dotted_name(self):
        mapping = {'functions__exec': ('functions', 'exec', dict(type='custom'))}
        call = dict(id='x', function=dict(name='functions.exec', arguments='{"input":"sample"}'))
        self.assertEqual(response_call(call, mapping)['input'], 'sample')
        for bad in ('{}', '{"input":1}', '{"input":"sample","other":1}', '[', '[]'):
            with self.subTest(bad=bad), self.assertRaises(AbanResponseError):
                response_call(dict(call, function=dict(call['function'], arguments=bad)), mapping)

    def test_retry_rejected_call_once_without_replaying_partial_batch(self):
        body = dict(model='sample', input='run', tools=[dict(type='custom', name='edit')])
        broken = dict(id='bad', function=dict(name='edit', arguments='{}'))
        valid = dict(id='good', function=dict(name='edit', arguments='{"input":"patch"}'))
        rejected = dict(choices=[dict(finish_reason='tool_calls', message=dict(tool_calls=[valid, broken]))])
        corrected = dict(choices=[dict(finish_reason='tool_calls', message=dict(tool_calls=[valid]))])
        for answers in ([rejected, corrected], [rejected, rejected]):
            with patch('chat.request_chat', side_effect=answers) as request:
                if answers[-1] is corrected:
                    self.assertEqual(chat(body, 'dummy'), corrected)
                else:
                    with self.assertRaisesRegex(AbanResponseError, 'string field named input'):
                        chat(body, 'dummy')
                self.assertEqual(request.call_count, 2)
                self.assertEqual([msg['role'] for msg in request.call_args.args[0]['messages']], ['system', 'user'])

    def test_apply_patch_schema_and_roundtrip(self):
        body = dict(model='sample', input='fix', tools=[dict(type='custom', name='apply_patch')])
        patch_text = '*** Begin Patch\n*** Add File: sample.txt\n+hello\n*** End Patch'
        tool = payload_for(body)['tools'][0]['function']
        self.assertEqual(tool['parameters']['required'], ['patch'])
        for field in ('patch', 'input'):
            call = dict(id='a', function=dict(name='apply_patch', arguments=json.dumps({field: patch_text})))
            item = response_call(call, tool_map(body))
            self.assertEqual(item['input'], patch_text)
        body['input'] = [item]
        self.assertEqual(json.loads(payload_for(body)['messages'][0]['tool_calls'][0]['function']['arguments']),
                         {'patch': patch_text})
        call['function']['arguments'] = '{"patch":"incomplete patch"}'
        with self.assertRaisesRegex(AbanResponseError, 'complete patch'):
            response_call(call, tool_map(body))

    def test_code_mode_exec_preserves_template_literal(self):
        body = dict(model='sample', input='run', tools=[dict(type='custom', name='exec')])
        self.assertEqual(payload_for(body)['tools'][0]['function']['parameters']['required'], ['code'])
        source = 'text(`page-${view}`)'
        call = dict(id='x', function=dict(name='exec', arguments=json.dumps({'code': source})))
        self.assertEqual(response_call(call, tool_map(body))['input'], source)
        call['function']['arguments'] = json.dumps({'code': source, 'command': 'extra'})
        with self.assertRaisesRegex(AbanResponseError, 'string field named code'):
            response_call(call, tool_map(body))

    def test_retry_uses_only_advertised_fallback(self):
        tools = [dict(type='custom', name='exec'), dict(type='function', name='exec_command')]
        body = dict(model='sample', input='run', tools=tools)
        bad = dict(id='bad', function=dict(name='exec', arguments='{}'))
        good = dict(id='good', function=dict(name='exec_command', arguments='{"command":"pwd"}'))
        replies = [dict(choices=[dict(finish_reason='tool_calls', message=dict(tool_calls=[call]))])
                   for call in (bad, good)]
        offered = []
        def provider(payload, _key):
            offered.append([spec['function']['name'] for spec in payload['tools']])
            return replies[len(offered)-1]
        with patch('chat.request_chat', side_effect=provider):
            self.assertEqual(chat(body, 'dummy'), replies[1])
        self.assertEqual(offered, [['exec', 'exec_command'], ['exec_command']])

    def test_retry_length_without_forwarding_truncated_call(self):
        body = dict(model='sample', input='run', tools=[dict(type='function', name='test')])
        length = dict(choices=[dict(finish_reason='length', message=dict(content=''))])
        done = dict(choices=[dict(finish_reason='stop', message=dict(content='Done'))])
        with patch('chat.request_chat', side_effect=[length, done]) as request:
            self.assertEqual(chat(body, 'dummy'), done)
            self.assertEqual(request.call_count, 2)

    def test_progress_retry(self):
        body = dict(model='sample',input='finish',tools=[dict(type='function',name='test')])
        progress = dict(choices=[dict(finish_reason='stop',message=dict(content='ادامه می‌دهم و تست می‌کنم.'))])
        done = dict(choices=[dict(finish_reason='stop',message=dict(content='Passed'))])
        for answers, expected in [([progress,done],done),([progress,progress],progress),([done],done)]:
            with patch('chat.request_chat',side_effect=answers) as request:
                self.assertEqual(chat(body,'dummy'),expected)
                self.assertEqual(request.call_count,len(answers))

    def test_never_retry_tool_or_question(self):
        body = dict(model='sample',input='finish',tools=[dict(type='function',name='test')])
        call = dict(id='x', function=dict(name='test', arguments='{}'))
        for message in [dict(content="I'll test",tool_calls=[call]),dict(content="I'll test. Proceed?")]:
            result = dict(choices=[dict(finish_reason='stop',message=message)])
            with patch('chat.request_chat',return_value=result) as request:
                self.assertEqual(chat(body,'dummy'),result)
                request.assert_called_once()

    def test_preserve_combined_message(self):
        items = [dict(role='assistant',content='Checking'),dict(type='function_call',name='test',arguments='{}',call_id='x')]
        messages = payload_for(dict(model='sample',input=items))['messages']
        self.assertEqual(len(messages),1)
        self.assertEqual(messages[0]['tool_calls'][0]['id'],'x')
