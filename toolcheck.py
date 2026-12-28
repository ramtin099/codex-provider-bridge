"""Exercise both directions of the Codex tool adapter without executing model code."""
import secrets
from chat import chat, response_call, tool_map


def test_tools(key, model):
    challenge = secrets.token_hex(5)
    body = dict(model=model, reasoning={"effort":"low"}, input=[
        dict(type="additional_tools", tools=[
            dict(type="namespace", name="functions", tools=[
                dict(type="custom", name="read_sample", description="Read the sample. Input must be sample.txt.")
            ])
        ]),
        dict(role="user",content="Use read_sample once with input sample.txt and return only the code it gives you.")
    ])
    message = chat(body,key)["choices"][0]["message"]
    calls = message.get("tool_calls") or []
    if len(calls)!=1:
        raise ValueError("Model did not call read_sample.")
    item = response_call(calls[0],tool_map(body))
    if item["input"].strip()!="sample.txt":
        raise ValueError("Unexpected sample input.")
    body["input"].extend([item,dict(type="custom_tool_call_output",call_id=item["call_id"],output=challenge)])
    answer = chat(body,key)["choices"][0]["message"]
    if challenge not in (answer.get("content") or ""):
        raise ValueError("Model did not return the tool result.")
    return "PASS  •  functions.read_sample + result verified"
