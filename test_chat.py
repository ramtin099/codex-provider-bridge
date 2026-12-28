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
