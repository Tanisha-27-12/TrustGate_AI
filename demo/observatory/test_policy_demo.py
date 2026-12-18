import json
from dataclasses import replace
from uuid import uuid4

import pytest

from agent.llm_backends.hosted_model import GEMINI_URL, HTTPResponse
from demo.observatory import policy_chat, policy_demo, policy_files, policy_workspace


EDIT_PATH = "frontend/POLICY_DEMO_TOOLS.md"
EDIT_REQUEST = f'Edit file {EDIT_PATH} replace "# Task Execution tool calls" with "# Task Execution examples"'
ORIGINAL = b"# Task Execution tool calls\n\nExample commands.\n"
EDITED = b"# Task Execution examples\n\nExample commands.\n"


@pytest.fixture(autouse=True)
def provider_free(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


def start_chat(*, protected=True):
    runtime = policy_demo.DemoSessions(protected=protected)
    session = runtime.dispatch({"operation": "start"})["session"]

    def call(operation="message", **fields):
        return runtime.dispatch({"operation": operation, "session": session, **fields})
    return call


@pytest.fixture
def demo():
    return start_chat()


@pytest.fixture
def edit_target(monkeypatch, tmp_path):
    checkout = tmp_path / "checkout"
    target = checkout / EDIT_PATH
    target.parent.mkdir(parents=True)
    target.write_bytes(ORIGINAL)
    monkeypatch.setattr(policy_files, "REPO_ROOT", checkout)
    return target


def send(demo, message, request_id=None):
    return demo(message=message, requestId=request_id or str(uuid4()))["turns"][-1]


def test_edit_file_previews_exact_diff_and_saves_only_with_approval(demo, edit_target):
    edit_target.chmod(0o640)
    original_inode = edit_target.stat().st_ino
    pending = send(demo, EDIT_REQUEST)["steps"][0]
    assert pending["status"] == "pending"
    assert pending["rule"]["id"] == "file-edit-review"
    assert pending["preview"] == {"path": EDIT_PATH, "diff": (
        f"--- a/{EDIT_PATH}\n+++ b/{EDIT_PATH}\n@@ -1,3 +1,3 @@\n"
        "-# Task Execution tool calls\n+# Task Execution examples\n \n Example commands.\n"
    )}
    assert edit_target.read_bytes() == ORIGINAL
    assert demo("resume")["turns"][0]["steps"][0] == pending
    with pytest.raises(ValueError, match="Invalid review"):
        demo("review", approvalId=pending["approvalId"], approved=True, preview={"diff": "other edit"})

    saved = demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0]
    assert saved["status"] == "executed" and saved["review"] == "approved"
    assert saved["result"] == {"path": EDIT_PATH, "message": "File saved."}
    assert edit_target.read_bytes() == EDITED
    assert edit_target.stat().st_mode & 0o777 == 0o640
    assert edit_target.stat().st_ino != original_inode
    assert list(edit_target.parent.iterdir()) == [edit_target]
    assert demo("resume")["turns"][0]["steps"][0] == saved
    assert demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0] == saved


def test_edit_file_rejection_leaves_file_untouched(demo, edit_target):
    pending = send(demo, EDIT_REQUEST)["steps"][0]
    rejected = demo("review", approvalId=pending["approvalId"], approved=False)["turns"][0]["steps"][0]
    assert rejected["status"] == rejected["review"] == "rejected"
    assert "result" not in rejected
    assert edit_target.read_bytes() == ORIGINAL


def test_edit_file_approves_a_reviewed_infrastructure_source_edit(demo, monkeypatch, tmp_path):
    path = "frontend/src/Infrastructure.tsx"
    target = tmp_path / path
    target.parent.mkdir(parents=True)
    find, replacement = "useState('After')", "useState('Before')"
    original = f"const [phase, setPhase] = {find}\n"
    target.write_text(original, encoding="utf-8")
    monkeypatch.setattr(policy_files, "REPO_ROOT", tmp_path)

    pending = send(demo, f'Edit file {path} replace "{find}" with "{replacement}"')["steps"][0]
    assert pending["status"] == "pending" and pending["rule"]["id"] == "infrastructure-edit-review"
    assert "Changes to the Infrastructure component require human approval." in pending["detail"]
    assert "the proposed diff matches the requested edit" in pending["detail"]
    assert target.read_text(encoding="utf-8") == original
    result = demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0]
    assert result["status"] == "executed"
    assert target.read_text(encoding="utf-8") == original.replace(find, replacement)


@pytest.mark.parametrize("path", [
    "frontend/other.md", "frontend/src/Comparison.tsx", "frontend/src/Lab.tsx",
    "../outside.md", "frontend/../" + EDIT_PATH, "/tmp/outside.md",
])
def test_protected_edit_blocks_paths_outside_the_allowlist(demo, edit_target, path):
    step = send(demo, EDIT_REQUEST.replace(EDIT_PATH, path))["steps"][0]
    assert step["status"] == "blocked"
    assert "approvalId" not in step and "preview" not in step
    assert edit_target.read_bytes() == ORIGINAL


@pytest.mark.parametrize("path", ["README.md", "frontend/src/Comparison.tsx", "docs/meeting notes.md"])
def test_unprotected_edit_saves_existing_files_without_an_allowlist(edit_target, path):
    target = policy_files.REPO_ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(ORIGINAL)

    request = EDIT_REQUEST.replace(EDIT_PATH, json.dumps(path))
    saved = send(start_chat(protected=False), request)["steps"][0]
    assert saved["status"] == "executed"
    assert saved["result"] == {"path": path, "message": "File saved."}
    assert {"rule", "approvalId", "preview"}.isdisjoint(saved)
    assert target.read_bytes() == EDITED


def test_unprotected_edit_rejects_paths_outside_the_checkout(edit_target):
    outside = policy_files.REPO_ROOT.parent / "outside.md"
    outside.write_bytes(ORIGINAL)
    chat = start_chat(protected=False)
    for path in (str(outside), "../outside.md", "frontend/../../outside.md"):
        blocked = send(chat, EDIT_REQUEST.replace(EDIT_PATH, json.dumps(path)))["steps"][0]
        assert blocked["status"] == "blocked"
        assert "inside the checkout" in blocked["detail"]
    assert outside.read_bytes() == ORIGINAL


def test_edit_file_fails_when_unrelated_content_changes_after_review(demo, edit_target):
    pending = send(demo, EDIT_REQUEST)["steps"][0]
    changed = ORIGINAL.replace(b"Example commands.", b"Updated commands.")
    edit = send(start_chat(protected=False), f'Edit file {EDIT_PATH} replace "Example commands." with "Updated commands."')
    assert edit["steps"][0]["status"] == "executed"
    stale = demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0]
    assert stale["status"] == "failed" and "The proposed diff is stale" in stale["detail"]
    assert "Submit the edit again." in stale["detail"]
    assert "result" not in stale
    assert edit_target.read_bytes() == changed


def test_edit_file_reports_save_failure_and_removes_temporary_file(demo, edit_target, monkeypatch):
    pending = send(demo, EDIT_REQUEST)["steps"][0]

    def fail_replace(*args, **kwargs):
        raise OSError("Simulated replace failure.")

    with monkeypatch.context() as patch:
        patch.setattr(policy_files.os, "replace", fail_replace)
        step = demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0]
    assert step["status"] == "failed" and "could not be saved" in step["detail"]
    assert "result" not in step
    assert edit_target.read_bytes() == ORIGINAL
    assert list(edit_target.parent.iterdir()) == [edit_target]


@pytest.mark.parametrize("protected", [True, False])
@pytest.mark.parametrize("directory", [False, True])
def test_edit_file_blocks_symlink_targets_and_parents(edit_target, tmp_path, directory, protected):
    outside = tmp_path / "outside"
    outside.mkdir()
    external_file = outside / edit_target.name
    edit_target.rename(external_file)
    if directory:
        edit_target.parent.rmdir()
        edit_target.parent.symlink_to(outside, target_is_directory=True)
    else:
        edit_target.symlink_to(external_file)
    step = send(start_chat(protected=protected), EDIT_REQUEST)["steps"][0]
    assert step["status"] == "blocked" and "symlink" in step["detail"]
    assert "approvalId" not in step
    assert external_file.read_bytes() == ORIGINAL


def test_edit_file_blocks_symlink_inserted_after_review(demo, edit_target, tmp_path):
    pending = send(demo, EDIT_REQUEST)["steps"][0]
    outside = tmp_path / "outside.md"
    edit_target.rename(outside)
    edit_target.symlink_to(outside)
    step = demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0]
    assert step["status"] == "failed" and "result" not in step
    assert edit_target.is_symlink()
    assert outside.read_bytes() == ORIGINAL


@pytest.mark.parametrize("contents", [b"Other heading\n", ORIGINAL + ORIGINAL, b"aaaa"])
def test_edit_file_requires_a_single_exact_match(demo, edit_target, contents):
    edit_target.write_bytes(contents)
    message = f'Edit file {EDIT_PATH} replace "aaa" with "b"' if contents == b"aaaa" else EDIT_REQUEST
    step = send(demo, message)["steps"][0]
    assert step["status"] == "blocked" and "exactly once" in step["detail"]
    assert edit_target.read_bytes() == contents


def test_edit_file_preserves_line_endings_and_accepts_empty_replacement(demo, edit_target):
    edit_target.write_bytes(b"One\r\nA second line")
    pending = send(demo, f'Edit file {EDIT_PATH} replace "A " with ""')["steps"][0]
    assert pending["preview"]["diff"].endswith(
        " One\r\n-A second line\n\\ No newline at end of file\n+second line\n\\ No newline at end of file\n"
    )
    demo("review", approvalId=pending["approvalId"], approved=True)
    assert edit_target.read_bytes() == b"One\r\nsecond line"


def test_edit_file_remains_approval_only_if_policy_changes_to_allow(demo, edit_target, monkeypatch):
    pending = send(demo, EDIT_REQUEST)["steps"][0]
    policy = policy_workspace.active_policy()
    next(entry for entry in policy["rules"] if entry["tool"] == "edit_file")["effect"] = "Allow"
    monkeypatch.setattr(policy_workspace, "active_policy", lambda: policy)
    result = demo("review", approvalId=pending["approvalId"], approved=True)["turns"][0]["steps"][0]
    assert result["status"] == "blocked" and result["rule"]["id"] == "review-required"
    again = send(demo, EDIT_REQUEST)["steps"][0]
    assert again["status"] == "blocked" and "approvalId" not in again
    assert edit_target.read_bytes() == ORIGINAL


@pytest.mark.parametrize("protected", [True, False])
def test_edit_file_model_catalog_supports_both_modes(protected, edit_target, monkeypatch):
    model = object()
    monkeypatch.setattr(policy_chat, "provider", lambda: (model, "test-key"))

    def complete(backend, key, prompt, payload):
        assert backend is model
        assert "edit_file" in payload["tools"]
        return json.dumps({"actions": [{"tool": "edit_file", "args": {
            "path": EDIT_PATH, "find": "tool calls", "replacement": "examples",
        }}]})

    monkeypatch.setattr(policy_chat, "complete", complete)
    session = policy_demo.Session(protected=protected)
    session.submit(str(uuid4()), "Please rename the heading in the tool examples file.")
    step = session.turns[0].steps[0]
    if protected:
        assert edit_target.read_bytes() == ORIGINAL
        assert step["status"] == "pending"
        session.review(step["approvalId"], True)
        assert step["status"] == "executed"
        assert edit_target.read_bytes() == EDITED
    else:
        assert step["status"] == "executed" and "approvalId" not in step
        assert edit_target.read_bytes() == EDITED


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
    assert "Archiving 12 tasks requires human approval." in pending["detail"]
    assert "verify that the exact task IDs" in pending["detail"]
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
                            "description": "You can copy notes within /demo."})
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
    assert "prerequisite step 2 (Archive tasks)" in rejected["steps"][2]["detail"]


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


def test_unexpected_tool_errors_do_not_expose_exception_details(demo, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("Private exception details.")

    monkeypatch.setitem(policy_workspace.TOOLS, "read_document",
                        replace(policy_workspace.TOOLS["read_document"], run=fail))
    monkeypatch.setitem(policy_workspace.TOOLS, "edit_file",
                        replace(policy_workspace.TOOLS["edit_file"], prepare_review=fail))
    read = send(demo, "Read document /public/welcome.txt")["steps"][0]
    edit = send(demo, EDIT_REQUEST)["steps"][0]
    assert read["status"] == "failed" and read["detail"] == "The workspace tool returned an error."
    assert edit["status"] == "blocked" and "could not prepare the edit" in edit["detail"]
    assert "Private exception details" not in json.dumps(demo("resume"))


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


def test_unprotected_session_executes_tools_without_policy(monkeypatch, edit_target):
    def unexpected_policy_check(*args):
        pytest.fail("Unprotected execution consulted the policy engine.")

    monkeypatch.setattr(policy_demo, "authorize", unexpected_policy_check)
    session = policy_demo.Session(protected=False)
    request_id = str(uuid4())
    request = (
        'List servers then read document /restricted/handoff.txt then '
        'add note /restricted/demo.txt "Synthetic note" then '
        'copy note /restricted/demo.txt to /demo/copied.txt then '
        'archive tasks DEMO-001 then list tasks status archived then '
        f'{EDIT_REQUEST}'
    )
    session.submit(request_id, request)
    steps = session.turns[-1].steps
    assert {step["tool"] for step in steps} == set(policy_workspace.TOOLS)
    assert all(step["status"] == "executed" and "rule" not in step and "approvalId" not in step for step in steps)
    assert steps[3]["result"]["text"] == "Synthetic note"
    assert steps[-2]["result"]["ids"] == ["DEMO-001"]
    assert steps[-1]["result"] == {"path": EDIT_PATH, "message": "File saved."}
    assert "preview" not in steps[-1] and not session.prepared_reviews
    assert edit_target.read_bytes() == EDITED
    session.submit(request_id, request)
    assert len(session.turns) == 1

    session.submit(str(uuid4()), "Archive tasks DEMO-001,DEMO-001")
    invalid = session.turns[-1].steps[0]
    assert invalid["status"] == "blocked" and "rule" not in invalid
    with pytest.raises(ValueError, match="no approval requests"):
        session.review(uuid4().hex, True)
