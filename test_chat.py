import unittest
from chat import payload_for, response_call, tool_map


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
        self.assertEqual(messages[0]["tool_calls"][0]["function"],call["function"])
        self.assertEqual(messages[1]["tool_call_id"],"one")

    def test_reject_unknown_call(self):
        with self.assertRaises(KeyError):
            response_call(dict(function=dict(name="unknown")), {})


    def test_progress_retry(self):
        from unittest.mock import patch
        from chat import chat
        body = dict(model='sample',input='finish',tools=[dict(type='function',name='test')])
        progress = dict(choices=[dict(finish_reason='stop',message=dict(content='ادامه می‌دهم و تست می‌کنم.'))])
        done = dict(choices=[dict(finish_reason='stop',message=dict(content='Passed'))])
        for answers, expected in [([progress,done],done),([progress,progress],progress),([done],done)]:
            with patch('chat.request_chat',side_effect=answers) as request:
                self.assertEqual(chat(body,'dummy'),expected)
                self.assertEqual(request.call_count,len(answers))

    def test_never_retry_tool_or_question(self):
        from unittest.mock import patch
        from chat import chat
        body = dict(model='sample',input='finish',tools=[dict(type='function',name='test')])
        for message in [dict(content="I'll test",tool_calls=[dict(id='x')]),dict(content="I'll test. Proceed?")]:
            result = dict(choices=[dict(finish_reason='stop',message=message)])
            with patch('chat.request_chat',return_value=result) as request:
                self.assertEqual(chat(body,'dummy'),result)
                request.assert_called_once()

    def test_preserve_combined_message(self):
        items = [dict(role='assistant',content='Checking'),dict(type='function_call',name='test',arguments='{}',call_id='x')]
        messages = payload_for(dict(model='sample',input=items))['messages']
        self.assertEqual(len(messages),1)
        self.assertEqual(messages[0]['tool_calls'][0]['id'],'x')
