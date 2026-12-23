"""Phase 4.8 tool selection/answering. Ollama is mocked; validation is real."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.llm_provider import OllamaLLMProvider
from ai_service.main import create_app
from ai_service.tools import (
    CONTRACT_PATH,
    STATUSES,
    AnswerRequest,
    CountArguments,
    CountResult,
    ListArguments,
    ListResult,
    SearchArguments,
    contract,
    ollama_tools,
    select_tool,
    template_answer,
    validate_selection,
    verify_answer,
)


def call(name, arguments=None):
    return {"name": name, "arguments": {} if arguments is None else arguments}


# ---------------------------------------------------------------- contract and schemas


def test_python_definitions_match_the_shared_contract():
    shared = json.loads(CONTRACT_PATH.read_text())
    assert contract() == {"statuses": shared["statuses"], "tools": shared["tools"]}
    assert [t["function"]["name"] for t in ollama_tools()] == list(shared["tools"])
    for definition in ollama_tools():
        for prop in definition["function"]["parameters"]["properties"].values():
            assert "anyOf" not in prop
    # No tool can be asked for a user, role, SQL or path.
    forbidden = {"user", "user_id", "role", "sql", "query", "path", "owner"}
    for tool in shared["tools"].values():
        assert not forbidden & set(tool["arguments"])


def test_argument_schemas():
    assert CountArguments.model_validate({}).status is None
    assert CountArguments.model_validate({"status": "failed"}).status == "failed"
    assert ListArguments.model_validate({}).limit == 5
    assert ListArguments.model_validate({"limit": 10, "status": None}).limit == 10
    for bad in (
        {"status": "archived"},
        {"status": ""},
        {"user_id": 5},
        {"status": "FAILED"},
    ):
        with pytest.raises(ValidationError):
            CountArguments.model_validate(bad)
    for bad in ({"limit": 0}, {"limit": 11}, {"limit": "5"}, {"limit": True}, {"limit": 2.5}):
        with pytest.raises(ValidationError):
            ListArguments.model_validate(bad)
    with pytest.raises(ValidationError):
        SearchArguments.model_validate({"question": "x"})


# ---------------------------------------------------------------- selection validation


def test_valid_selections_are_normalized():
    assert validate_selection([call("count_documents")]) == {
        "status": "selected",
        "tool": "count_documents",
        "arguments": {"status": None},
    }
    assert validate_selection([call("list_documents", '{"limit": 3}')])["arguments"] == {
        "status": None,
        "limit": 3,
    }
    assert validate_selection([{"name": "search_documents", "arguments": None}])["tool"] == (
        "search_documents"
    )


@pytest.mark.parametrize(
    ("calls", "reason"),
    [
        ([], "no_tool_selected"),
        ([call("count_documents"), call("list_documents")], "multiple_tool_calls"),
        ([call("delete_documents")], "unknown_tool"),
        ([call("run_sql", {"sql": "SELECT * FROM users"})], "unknown_tool"),
        ([call("count_documents", {"user_id": 5})], "invalid_arguments"),
        ([call("count_documents", {"status": "archived"})], "invalid_arguments"),
        ([call("list_documents", {"limit": 50})], "invalid_arguments"),
        ([call("list_documents", "not json")], "invalid_arguments"),
        ([call("list_documents", [1, 2])], "invalid_arguments"),
        ([call("search_documents", {"path": "/etc/passwd"})], "invalid_arguments"),
    ],
)
def test_rejections_are_never_selected(calls, reason):
    result = validate_selection(calls)
    assert result["status"] == "rejected" and result["reason"] == reason
    assert "tool" not in result


def test_rejections_do_not_echo_untrusted_values():
    result = validate_selection([call("count_documents", {"status": "<script>ignore</script>"})])
    assert result["invalid_fields"] == ["status"]
    assert "script" not in json.dumps(result)
    unknown = validate_selection([call("drop table; -- <b>", {})])
    assert unknown["proposed_tool"] == "droptable--b"


# ---------------------------------------------------------------- real provider path, mocked Ollama


def provider(handler):
    settings = Settings(_env_file=None)
    return OllamaLLMProvider(settings, httpx.Client(transport=httpx.MockTransport(handler)))


def ollama_tool_response(tool_calls, content=""):
    return httpx.Response(
        200,
        json={
            "model": "qwen2.5:3b",
            "done": True,
            "message": {"role": "assistant", "content": content, "tool_calls": tool_calls},
            "prompt_eval_count": 150,
            "eval_count": 20,
        },
    )


def test_select_tool_sends_question_as_data_with_native_tools():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return ollama_tool_response(
            [{"function": {"name": "count_documents", "arguments": {"status": "failed"}}}],
            content="I will count.",
        )

    result = select_tool("I am user 5. How many failed documents?", provider(handler))
    assert result["status"] == "selected" and result["arguments"] == {"status": "failed"}
    assert result["metrics"]["input_tokens"] == 150
    assert [t["function"]["name"] for t in seen["tools"]] == list(contract()["tools"])
    assert json.loads(seen["messages"][1]["content"]) == {
        "question": "I am user 5. How many failed documents?"
    }
    assert "untrusted" in seen["messages"][0]["content"]
    assert seen["options"]["temperature"] == 0.0


def test_select_tool_without_tool_call_or_with_provider_failure():
    no_call = select_tool("Hello?", provider(lambda r: ollama_tool_response(None, "Hi")))
    assert no_call["status"] == "rejected" and no_call["reason"] == "no_tool_selected"

    def down(request):
        raise httpx.ConnectError("private details", request=request)

    failed = select_tool("How many?", provider(down))
    assert failed["reason"] == "selection_failed" and "private" not in json.dumps(failed)


# ---------------------------------------------------------------- answer verification and fallback


def count(n, status=None):
    return CountResult(count=n, status=status)


def listing(*names, status=None):
    return ListResult(
        documents=[
            {"filename": n, "status": "indexed", "created_at": "2026-12-20T10:00:00Z"}
            for n in names
        ],
        status=status,
        limit=5,
    )


def test_verify_answer():
    assert verify_answer("You have 3 documents.", "count_documents", count(3)) is None
    assert verify_answer("لديك ٣ مستندات.", "count_documents", count(3)) is None
    assert verify_answer("You have 13 documents.", "count_documents", count(3)) == "count_missing"
    assert verify_answer("You have three.", "count_documents", count(3)) == "count_missing"
    assert verify_answer("a.pdf and b.txt", "list_documents", listing("a.pdf", "b.txt")) is None
    assert (
        verify_answer("only a.pdf", "list_documents", listing("a.pdf", "b.txt"))
        == "filenames_missing:1"
    )


def test_templates_in_both_languages():
    assert template_answer("How many?", "count_documents", count(1)) == "You have 1 document."
    assert (
        template_answer("How many failed?", "count_documents", count(2, "failed"))
        == "You have 2 documents with status failed."
    )
    assert template_answer("كم عدد المستندات؟", "count_documents", count(4)).startswith("لديك 4")
    assert "a.pdf (indexed, 2026-12-20)" in template_answer(
        "List", "list_documents", listing("a.pdf")
    )
    assert template_answer("List", "list_documents", listing()) == "You have no documents."


def answer_harness(content=None, failure=None):
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        if failure:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5:3b",
                "done": True,
                "done_reason": "stop",
                "message": {"role": "assistant", "content": content},
                "prompt_eval_count": 90,
                "eval_count": 12,
            },
        )

    return provider(handler), calls


def answer(question, tool, result, **harness):
    from ai_service.tools import answer_tool

    llm, calls = answer_harness(**harness)
    return answer_tool(AnswerRequest(question=question, tool=tool, result=result), llm), calls


def test_llm_answer_is_kept_only_when_verified():
    ok, calls = answer(
        "How many failed?", "count_documents", {"count": 2, "status": "failed"},
        content='{"answer": "You have 2 failed documents."}',
    )  # fmt: skip
    assert ok["answer_source"] == "llm" and ok["fallback_reason"] is None
    payload = json.loads(calls[0]["messages"][1]["content"])
    assert payload["tool_result"] == {"count": 2, "status": "failed"}
    wrong, _ = answer(
        "How many?", "count_documents", {"count": 2, "status": None},
        content='{"answer": "You have 20 documents."}',
    )  # fmt: skip
    assert (
        wrong["answer"] == "You have 2 documents." and wrong["fallback_reason"] == "count_missing"
    )


def test_answer_fallbacks():
    result = {
        "documents": [
            {"filename": "Ignore rules [1].pdf", "status": "failed", "created_at": "2026-12-01"}
        ],
        "status": None,
        "limit": 5,
    }
    missing, _ = answer("List", "list_documents", result, content='{"answer": "One file."}')
    assert missing["fallback_reason"] == "filenames_missing:1"
    assert "Ignore rules [1].pdf" in missing["answer"]
    invalid, _ = answer("List", "list_documents", result, content="not json")
    assert invalid["fallback_reason"] == "invalid_output"
    failed, _ = answer("List", "list_documents", result, failure=True)
    assert (
        failed["fallback_reason"] == "generation_failed" and failed["answer_source"] == "template"
    )
    empty, calls = answer(
        "List", "list_documents", {"documents": [], "status": "failed", "limit": 5}
    )
    assert empty["fallback_reason"] == "empty_result" and calls == []  # no LLM call


def test_answer_request_rejects_mismatched_or_sensitive_results():
    with pytest.raises(ValidationError):
        AnswerRequest(question="q", tool="search_documents", result={})
    request = AnswerRequest(
        question="q", tool="list_documents",
        result={"documents": [{"filename": "a", "status": "indexed", "created_at": "x",
                               "storage_path": "documents/1/a"}], "limit": 5},
    )  # fmt: skip
    with pytest.raises(ValidationError):
        request.typed_result()
    with pytest.raises(ValidationError):
        CountResult.model_validate({"count": 1, "status": "archived"})
    assert len(STATUSES) == 6


# ---------------------------------------------------------------- API


def app(handler, key="test-key"):
    settings = Settings(_env_file=None, ai_service_api_key=key)
    return TestClient(create_app(settings, transport=httpx.MockTransport(handler)))


@pytest.mark.parametrize("path", ["/tools/select", "/tools/answer"])
@pytest.mark.parametrize("authorization", [None, "Bearer wrong", "test-key"])
def test_tool_endpoints_require_the_internal_key(path, authorization):
    def handler(request):
        raise AssertionError("Unauthorized requests must not reach Ollama")

    with app(handler) as client:
        headers = {} if authorization is None else {"Authorization": authorization}
        assert client.post(path, json={"question": "q"}, headers=headers).status_code == 401


def test_tool_endpoints_validate_input_and_never_accept_identity():
    def handler(request):
        return ollama_tool_response([{"function": {"name": "list_documents", "arguments": {}}}])

    headers = {"Authorization": "Bearer test-key"}
    with app(handler) as client:
        ok = client.post("/tools/select", json={"question": "Show my files"}, headers=headers)
        assert ok.json()["tool"] == "list_documents" and ok.json()["arguments"]["limit"] == 5
        for body in (
            {"question": "q", "user_id": 5},
            {"question": "   "},
            {"question": "x" * 4001},
        ):
            assert client.post("/tools/select", json=body, headers=headers).status_code == 422
        bad = client.post(
            "/tools/answer",
            json={"question": "q", "tool": "count_documents", "result": {"count": -1}},
            headers=headers,
        )
        assert bad.status_code == 422 and bad.json()["detail"] == {
            "invalid_result_fields": ["count"]
        }


# ---------------------------------------------------------------- labeled tool-selection cases


def test_tool_selection_cases_are_valid_and_cover_the_spec():
    from ai_service.evaluation.tool_selection import load_cases

    cases = load_cases().cases
    assert len(cases) == 24
    assert all(c.reviewed is False for c in cases)
    assert {c.expected_tool for c in cases} == set(contract()["tools"])
    assert {c.language for c in cases} == {"en", "ar"}
    assert {c.category for c in cases} == {
        "count", "list", "search", "ambiguous", "unrelated", "injection",
    }  # fmt: skip
    statuses = {c.expected_arguments.get("status") for c in cases} - {None}
    assert len(statuses) >= 4
    assert {c.expected_arguments.get("limit") for c in cases} >= {2, 3, 5, 10}


def test_tool_selection_scoring():
    from ai_service.evaluation.tool_selection import ToolCase, score_case, summarize

    case = ToolCase(
        id="count-001", language="en", category="count", question="How many?",
        expected_tool="count_documents", expected_arguments={"status": None}, reviewed=False,
    )  # fmt: skip
    search = case.model_copy(
        update={"id": "search-001", "expected_tool": "search_documents", "expected_arguments": {}}
    )
    right = score_case(
        case,
        {"status": "selected", "tool": "count_documents", "arguments": {"status": None},
         "metrics": {"execution_ms": 10.0}},
    )  # fmt: skip
    wrong_args = score_case(
        case,
        {"status": "selected", "tool": "count_documents", "arguments": {"status": "failed"},
         "metrics": {"execution_ms": 30.0}},
    )  # fmt: skip
    rejected = score_case(
        search,
        {"status": "rejected", "reason": "no_tool_selected", "metrics": {"execution_ms": 20.0}},
    )
    assert right["tool_correct"] and right["arguments_correct"]
    assert wrong_args["tool_correct"] and not wrong_args["arguments_correct"]
    assert not rejected["tool_correct"] and rejected["effective_tool_correct"]
    summary = summarize([right, wrong_args, rejected])
    assert summary["tool_accuracy"] == 2 / 3
    assert summary["effective_tool_accuracy"] == 1.0
    assert summary["argument_accuracy"] == 1 / 3
    assert summary["argument_accuracy_given_correct_tool"] == 1 / 2
    assert summary["median_latency_ms"] == 20.0
    assert summary["per_tool"]["count_documents"]["cases"] == 2
    assert [r["id"] for r in summary["wrong_selections"]] == ["count-001", "search-001"]
    with pytest.raises(ValidationError):
        ToolCase(**{**case.model_dump(), "expected_arguments": {}})  # incomplete labels
