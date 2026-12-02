"""Streaming path of OpenAICompatibleLLM (chat workbench): text deltas are forwarded and tool calls reassembled."""
from types import SimpleNamespace as NS

from src.core.llm_client import LLMSettings, OpenAICompatibleLLM


def _chunk(content=None, tool_calls=None, finish=None, usage=None):
    choices = [] if content is None and tool_calls is None and finish is None else [
        NS(delta=NS(content=content, tool_calls=tool_calls), finish_reason=finish)]
    return NS(choices=choices, usage=usage)


def _tc(index, id=None, name=None, args=None):
    return NS(index=index, id=id, function=NS(name=name, arguments=args))


class FakeCompletions:
    def __init__(self, chunks):
        self.chunks = chunks
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        assert kwargs["stream"] is True
        return iter(self.chunks)


def make_llm(tmp_path, chunks):
    llm = OpenAICompatibleLLM(LLMSettings(base_url="http://x", api_key="test", model="m", cache_dir=tmp_path))
    llm.client = NS(chat=NS(completions=FakeCompletions(chunks)))
    return llm


def test_stream_text_and_tool_calls(tmp_path):
    chunks = [
        _chunk(content="先查"),
        _chunk(content="员工。"),
        _chunk(tool_calls=[_tc(0, id="call_1", name="get_employee_and_budget", args='{"employee_')]),
        _chunk(tool_calls=[_tc(0, args='id": "EMP-1005"}')]),
        _chunk(tool_calls=[_tc(1, id="call_2", name="search_company_policy", args="{}")], finish="tool_calls"),
        _chunk(usage=NS(prompt_tokens=100, completion_tokens=20)),
    ]
    llm = make_llm(tmp_path, chunks)
    seen = []
    resp = llm.complete([{"role": "user", "content": "hi"}], [], on_delta=seen.append)
    assert seen == ["先查", "员工。"]
    assert resp.message["content"] == "先查员工。"
    calls = resp.message["tool_calls"]
    assert [c["function"]["name"] for c in calls] == ["get_employee_and_budget", "search_company_policy"]
    assert calls[0]["function"]["arguments"] == '{"employee_id": "EMP-1005"}'
    assert (resp.prompt_tokens, resp.completion_tokens, resp.finish_reason) == (100, 20, "tool_calls")

    # a second identical request is served from the cache and still streams its text once
    seen2 = []
    again = llm.complete([{"role": "user", "content": "hi"}], [], on_delta=seen2.append)
    assert again.cached and seen2 == ["先查员工。"] and again.message == resp.message
