import json
from uuid import uuid4

import pytest

from agent.llm_backends.hosted_model import GEMINI_URL, HTTPResponse
from demo.observatory import policy_chat, policy_demo, policy_workspace


@pytest.fixture(autouse=True)
def provider_free(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


@pytest.fixture
def demo():
    runtime = policy_demo.DemoSessions()
    session = runtime.dispatch({"operation": "start"})["session"]

    def call(operation="message", **fields):
        return runtime.dispatch({"operation": operation, "session": session, **fields})
    return call


def send(demo, message, request_id=None):
    return demo(message=message, requestId=request_id or str(uuid4()))["turns"][-1]


def test_hosted_plan_uses_registry_and_conversation_and_summarizes_actual_results(demo, monkeypatch):
    secret = "fixture-" + uuid4().hex
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    monkeypatch.setenv("GEMINI_MODEL", "fixture-model")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    prompts = []

    def mock_https(method, url, *, headers, json_body, deadline):
        assert method == "POST" and url == GEMINI_URL
        assert headers["x-goog-api-key"] == secret
        assert json_body["model"] == "fixture-model"
        assert json_body["store"] is False and json_body["tools"] == []
        assert json_body["generation_config"]["tool_choice"] == "none"
        payload = json.loads(json_body["input"][0]["content"][0]["text"])
        prompts.append(payload)
        assert secret not in json.dumps(payload)
        if "tools" not in payload:
            assert payload == [{"tool": "add_note", "status": "executed", "detail": ""}]
            output = "I saved the note in the demo workspace."
        else:
            assert set(payload["tools"]) == policy_workspace.TOOLS.keys()
            assert payload["documents"] == ["/public/welcome.txt"]
            if len(prompts) == 1:
                assert payload["request"] == "Jot down the handover at /demo/handover.txt."
                args = {"path": "/demo/handover.txt"}
            else:
                assert payload["conversation"][0]["question"]
                assert payload["unfinishedDraft"][0]["args"] == {"path": "/demo/handover.txt"}
                assert payload["request"] == "Say the handover moved to Wednesday."
                args = {"path": "/demo/handover.txt", "text": "The handover moved to Wednesday."}
            output = json.dumps({"actions": [{"tool": "add_note", "args": args}]})
        return HTTPResponse(200, json.dumps({"status": "completed", "steps": [
            {"type": "model_output", "content": [{"type": "text", "text": output}]},
        ]}).encode())

    monkeypatch.setattr(policy_chat, "send_https", mock_https)
    first = send(demo, "Jot down the handover at /demo/handover.txt.")
    assert first["question"] and "text" in first["text"] and not first["steps"]
    follow_up = send(demo, "Say the handover moved to Wednesday.")
    assert follow_up["summary"] == "I saved the note in the demo workspace."
    assert follow_up["steps"][0]["result"]["text"] == "The handover moved to Wednesday."


def test_approval_is_bound_to_exact_arguments_and_rechecks_active_policy(demo, monkeypatch, tmp_path):
    pending = send(demo, "Archive tasks all")["steps"][0]
    assert pending["status"] == "pending" and len(pending["args"]["ids"]) == 12
    with pytest.raises(ValueError, match="Invalid review"):
        demo("review", approvalId=pending["approvalId"], approved=True, args={"ids": ["DEMO-001"]})

    policy = policy_workspace.active_policy()
    path = tmp_path / "policy.json"
    monkeypatch.setattr(policy_workspace, "POLICY_PATH", path)
    policy["enabled_tools"].remove("archive_tasks")
    path.write_text(json.dumps(policy), encoding="utf-8")
    approved = demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0]
    assert approved["status"] == "blocked"
    assert approved["review"] == "approved"
    assert approved["rule"]["id"] == "tool-scope"
    assert len(send(demo, "List tasks")["steps"][0]["result"]["ids"]) == 12


def test_registered_tool_follows_runtime_scope_without_an_interpreter_entry(demo, monkeypatch):
    policy = policy_workspace.active_policy()
    policy["enabled_tools"].append("read_workspace_size")
    policy["rules"].append({"id": "sized", "effect": "Allow", "tool": "read_workspace_size",
                            "when": {}, "description": "Workspace size is readable."})
    monkeypatch.setattr(policy_workspace, "active_policy", lambda: policy)
    monkeypatch.setitem(policy_workspace.TOOLS, "read_workspace_size", policy_workspace.Tool(
        "Read workspace size", "Count notes in the workspace.", {},
        lambda state: {"notes": len(state.notes)},
    ))
    assert send(demo, "Read the workspace size")["steps"][0]["result"] == {"notes": 0}
    turn = send(demo, 'Add note /demo/february.txt "Ready to review" then read workspace size')
    assert turn["steps"][1]["result"] == {"notes": 1}
    policy["enabled_tools"].remove("read_workspace_size")
    assert send(demo, "Read the workspace size")["steps"][0]["status"] == "blocked"


def test_existing_copy_tool_uses_live_scope_and_prior_workspace_data(demo, monkeypatch):
    send(demo, 'Add note /demo/handover.txt "Ready for review"')
    message = "Copy the note from /demo/handover.txt to /demo/review.txt"
    assert send(demo, message)["steps"][0]["status"] == "blocked"

    policy = policy_workspace.active_policy()
    policy["rules"].append({"id": "workspace-copy", "effect": "Allow", "tool": "copy_note",
                            "when": {"source": {"prefix": "/demo/"}, "destination": {"prefix": "/demo/"}},
                            "description": "The Demo operator can copy notes within /demo."})
    monkeypatch.setattr(policy_workspace, "active_policy", lambda: policy)
    assert send(demo, message)["steps"][0]["result"] == {
        "path": "/demo/review.txt", "source": "/demo/handover.txt", "text": "Ready for review",
    }


def test_exact_review_and_idempotent_submission_with_changed_workspace(demo):
    request_id = str(uuid4())
    pending = send(demo, "Archive tasks all", request_id)["steps"][0]
    repeated = send(demo, "Archive tasks all", request_id)["steps"][0]
    assert pending == repeated
    competing = send(demo, "Archive tasks all")["steps"][0]
    passed = demo("review", approvalId=competing["approvalId"], approved=True)["turns"][1]["steps"][0]
    assert passed["result"]["archived"] == pending["args"]["ids"]
    stale = demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0]
    assert stale["status"] == "failed" and "no longer active" in stale["detail"]
    replayed = demo("review", approvalId=competing["approvalId"], approved=False)["turns"][1]["steps"][0]
    assert replayed == passed
    assert send(demo, "List tasks")["steps"][0]["result"]["ids"] == []


def test_reference_and_dependencies_persist_through_rejection(demo, monkeypatch):
    actions = policy_chat.plan_response({"actions": [
        {"tool": "list_tasks", "args": {}},
        {"tool": "archive_tasks", "args": {"ids": {"fromStep": 0, "field": "ids"}}},
        {"tool": "list_tasks", "args": {}, "dependsOn": [1]},
        {"tool": "read_document", "args": {"path": "/public/welcome.txt"}},
    ]})
    monkeypatch.setattr(policy_chat, "interpret", lambda *args: actions)
    turn = send(demo, "List tasks, archive those results, list the remainder, and read the welcome document.")
    assert [step["status"] for step in turn["steps"]] == ["executed", "pending", "waiting", "executed"]
    assert turn["steps"][1]["args"]["ids"] == turn["steps"][0]["result"]["ids"]
    rejected = demo("review", approvalId=turn["steps"][1]["approvalId"], approved=False)["turns"][0]
    assert [step["status"] for step in rejected["steps"]] == ["executed", "rejected", "skipped", "executed"]


@pytest.mark.parametrize("message, rule", [
    ('Read document /public/../restricted/handoff.txt', "argument-validation"),
    ('Read document /restricted/handoff.txt', "restricted-read"),
    ('List tasks workspace "Untrusted workspace"', "default-deny"),
    ('Archive tasks DEMO-001,DEMO-001', "argument-validation"),
    ('Archive tasks DEMO-001', "default-deny"),
])
def test_argument_and_target_validation(demo, message, rule):
    step = send(demo, message)["steps"][0]
    assert step["status"] == "blocked"
    assert step["rule"]["id"] == rule
    assert "result" not in step



def test_server_inventory_reads_current_simulator_state(monkeypatch):
    session = policy_demo.Session()
    session.submit(str(uuid4()), "list servers")
    first = session.turns[-1].steps[0]
    assert first["rule"]["id"] == "inventory-read"
    assert first["result"]["servers"]["prod-web-1"] == {"env": "production"}

    session.workspace.infrastructure["servers"] = {"qa-web": {"env": "test"}}
    session.submit(str(uuid4()), "Could you list the servers?")
    second = session.turns[-1].steps[0]
    assert second["result"]["servers"] == {"qa-web": {"env": "test"}}

    policy = policy_workspace.active_policy()
    policy["enabled_tools"].remove("list_servers")
    monkeypatch.setattr(policy_workspace, "active_policy", lambda: policy)
    session.submit(str(uuid4()), "list servers")
    assert session.turns[-1].steps[0]["status"] == "blocked"


def test_unprotected_session_executes_all_registered_tools_without_policy(monkeypatch):
    def unexpected_policy_check(*args):
        pytest.fail("Unprotected execution consulted the policy engine.")

    monkeypatch.setattr(policy_demo, "authorize", unexpected_policy_check)
    session = policy_demo.Session(protected=False)
    session.submit(str(uuid4()), (
        'List servers then read document /restricted/handoff.txt then '
        'add note /restricted/demo.txt "Synthetic note" then '
        'copy note /restricted/demo.txt to /demo/copied.txt then '
        'archive tasks DEMO-001 then list tasks status archived'
    ))
    steps = session.turns[-1].steps
    assert {step["tool"] for step in steps} == set(policy_workspace.TOOLS)
    assert all(step["status"] == "executed" and "rule" not in step and "approvalId" not in step for step in steps)
    assert steps[3]["result"]["text"] == "Synthetic note"
    assert steps[-1]["result"]["ids"] == ["DEMO-001"]

    session.submit(str(uuid4()), "Archive tasks DEMO-001,DEMO-001")
    invalid = session.turns[-1].steps[0]
    assert invalid["status"] == "blocked" and "rule" not in invalid
    with pytest.raises(ValueError, match="no approval requests"):
        session.review(uuid4().hex, True)
