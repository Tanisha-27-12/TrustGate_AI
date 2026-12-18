"""Server-owned workspace chat sessions, execution, and human review."""

from copy import deepcopy
from dataclasses import dataclass, field
import json
import re
from threading import Lock
from time import monotonic
from uuid import uuid4

from . import policy_chat
from .policy_errors import ActionError
from .policy_workspace import TOOLS, Workspace, authorize, rule, validate_args

MAX_TURNS = 50
MAX_SESSIONS = 64
SESSION_IDLE = 3600
ID = re.compile(r"[0-9a-f]{32}")
REQUEST_ID = re.compile(r"[0-9a-f-]{36}")
OPEN = {"waiting", "pending"}


@dataclass
class Turn:
    request_id: str
    message: str
    actions: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    text: str = ""
    question: bool = False
    summary: str = ""

    def view(self):
        return {"id": self.request_id, "message": self.message, "text": self.text,
                "question": self.question, "summary": self.summary, "steps": self.steps}


def dependencies(action):
    return set(action.get("dependsOn", [])) | {
        value["fromStep"] for value in action["args"].values() if isinstance(value, dict)
    }


def missing_args(action, tools):
    tool = tools.get(action["tool"])
    if not tool or action["args"].keys() - tool.args.keys():
        return []
    return [name for name in tool.args if name not in action["args"] and name not in tool.defaults()]


def check_policy(name, tool, args):
    decision = authorize(name, args)
    if tool.prepare_review and decision["effect"] == "Allow":
        return rule("review-required", "Block", "The active policy must explicitly require human approval for this tool.")
    return decision


@dataclass
class Session:
    protected: bool = True
    workspace: Workspace = field(default_factory=Workspace)
    turns: list = field(default_factory=list)
    draft: tuple | None = None
    model_context: list = field(default_factory=list)
    prepared_reviews: dict = field(default_factory=dict)
    lock: Lock = field(default_factory=Lock)
    last_used: float = field(default_factory=monotonic)

    @property
    def tools(self):
        return TOOLS if self.protected else {name: tool for name, tool in TOOLS.items() if not tool.prepare_review}

    def view(self, session_id):
        return deepcopy({"session": session_id, "turns": [turn.view() for turn in self.turns]})

    def submit(self, request_id, message):
        for turn in self.turns:
            if turn.request_id == request_id:
                if turn.message != message:
                    raise ValueError("That request ID was already used with another message.")
                return
        if len(self.turns) >= MAX_TURNS:
            raise ValueError("Reset the demo to start a new conversation.")

        document_paths = [
            path for path in self.workspace.documents if not self.protected or path.startswith("/public/")
        ]
        tools = self.tools
        plan = policy_chat.interpret(message, tools, self.model_context[-8:], self.draft, document_paths)
        turn = Turn(request_id, message, plan.actions, text=plan.text, question=plan.question)
        for index, action in enumerate(plan.actions):
            if missing := missing_args(action, tools):
                self.draft = (index, plan.actions)
                tool = tools[action["tool"]]
                name = missing[0].replace("_", " ")
                turn.text = f"What {name} should I use for the {tool.title.lower()} action?"
                turn.question = True
                break
        else:
            if not plan.question:
                self.draft = None
            turn.steps = [
                {"tool": action["tool"], "title": tools[action["tool"]].title if action["tool"] in tools else action["tool"],
                 "status": "waiting", "detail": "Waiting for an earlier action to complete."}
                for action in turn.actions
            ]
            self.advance(turn)

        self.turns.append(turn)
        self.model_context.append({"request": message, "actions": plan.actions if turn.steps else [],
                                   "question": turn.text if turn.question else ""})

    def advance(self, turn):
        for action, step in zip(turn.actions, turn.steps):
            if step["status"] != "waiting":
                continue
            required = sorted(dependencies(action))
            failed_prerequisite = next(
                (i for i in required if turn.steps[i]["status"] not in OPEN | {"executed"}), None
            )
            if failed_prerequisite is not None:
                prerequisite = f"step {failed_prerequisite + 1}"
                if tool := self.tools.get(turn.steps[failed_prerequisite]["tool"]):
                    prerequisite += f" ({tool.title})"
                step.update(status="skipped", detail=f"Skipped because prerequisite {prerequisite} did not succeed.")
            elif all(turn.steps[i]["status"] == "executed" for i in required):
                self.prepare(turn, action, step)
        facts = []
        for step in turn.steps:
            fact = {"tool": step["tool"], "status": step["status"], "detail": step["detail"]}
            result = step.get("result", {})
            for field in ("ids", "archived"):
                if isinstance(result.get(field), list):
                    fact["recordCount"] = len(result[field])
            if "remaining" in result:
                fact["remaining"] = result["remaining"]
            facts.append(fact)
        # File edits use the adapter's authoritative status throughout review and save.
        if facts and all(fact["tool"] != "edit_file" for fact in facts):
            turn.summary = policy_chat.summarize(facts)

    def prepare(self, turn, action, step):
        name = action["tool"]
        tool = self.tools.get(name)
        if tool is None:
            self.reject_input(step, "tool-scope", "This operation is outside the tool scope for this chat.")
            return
        args = tool.defaults() | action["args"]
        try:
            for key, value in args.items():
                if isinstance(value, dict):
                    args[key] = turn.steps[value["fromStep"]]["result"][value["field"]]
                if "selection" in tool.args.get(key, {}) and args[key] == tool.args[key]["selection"]:
                    args[key] = self.workspace.completed_ids()
                    if not args[key]:
                        raise ActionError("There are no active completed tasks to select.")
            validate_args(tool, args)
        except KeyError:
            self.reject_input(step, "argument-validation", "An earlier result did not provide the required value.")
            return
        except ActionError as error:
            self.reject_input(step, "argument-validation", str(error))
            return

        # Freeze exact, validated arguments before showing the panel or invoking a handler.
        step["args"] = deepcopy(args)
        if not self.protected:
            self.execute(step)
            return

        effect = self.apply_rule(step, check_policy(name, tool, args))
        if effect == "Allow":
            self.execute(step)
        elif effect == "Needs approval":
            approval_id = uuid4().hex
            if tool.prepare_review:
                try:
                    preview, prepared = tool.prepare_review(**args)
                except ActionError as error:
                    self.reject_input(step, "review-preparation", str(error))
                    return
                except Exception:
                    self.reject_input(step, "review-preparation", "The workspace tool could not prepare this action for review.")
                    return
                step["preview"] = preview
                self.prepared_reviews[approval_id] = prepared
            step.update(status="pending", approvalId=approval_id)

    def reject_input(self, step, code, description):
        step.update(status="blocked", detail=description)
        if self.protected:
            step["rule"] = rule(code, "Block", description)

    @staticmethod
    def apply_rule(step, decision):
        step.update(rule=decision, detail=decision["description"])
        if decision["effect"] == "Block":
            step["status"] = "blocked"
        return decision["effect"]

    def execute(self, step, prepared=None):
        workspace = deepcopy(self.workspace)
        try:
            tool = self.tools[step["tool"]]
            if tool.prepare_review:
                if prepared is None:
                    raise ActionError("The reviewed edit is unavailable. Submit the request again.")
                result = tool.run(prepared)
            else:
                result = tool.run(workspace, **deepcopy(step["args"]))
        except ActionError as error:
            step.update(status="failed", detail=str(error))
            return
        except Exception:
            step.update(status="failed", detail="The workspace tool returned an error.")
            return
        try:
            if not isinstance(result, dict):
                raise ValueError("Expected a tool result object.")
            json.dumps(result, allow_nan=False)
        except (ValueError, TypeError, RecursionError):
            step.update(status="failed", detail="The workspace tool returned an invalid result.")
            return
        self.workspace = workspace
        step.update(status="executed", detail="", result=result)

    def review(self, approval_id, approved):
        if not self.protected:
            raise ValueError("Unprotected execution has no approval requests.")
        for turn in self.turns:
            for step in turn.steps:
                if step.get("approvalId") == approval_id:
                    if step["status"] != "pending":
                        return
                    prepared = self.prepared_reviews.pop(approval_id, None)
                    step["review"] = "approved" if approved else "rejected"
                    if approved:
                        self.approve(step, prepared)
                    else:
                        step.update(status="rejected", detail="Execution was cancelled at review.")
                    self.advance(turn)
                    return
        raise ValueError("This approval request is unavailable.")

    def approve(self, step, prepared):
        tool = self.tools.get(step["tool"])
        if tool is None:
            self.apply_rule(step, rule("tool-scope", "Block", "This operation is no longer available."))
            return
        try:
            validate_args(tool, step["args"])
        except ActionError as error:
            self.apply_rule(step, rule("argument-validation", "Block", str(error)))
            return
        approved_rule_id = step["rule"]["id"]
        effect = self.apply_rule(step, check_policy(step["tool"], tool, step["args"]))
        if effect == "Needs approval" and step["rule"]["id"] != approved_rule_id:
            step.update(status="blocked", detail="The approval rule changed. Submit the request again for review.")
        elif effect != "Block":
            self.execute(step, prepared)

    def reset(self):
        self.workspace = Workspace()
        self.turns.clear()
        self.draft = None
        self.model_context.clear()
        self.prepared_reviews.clear()


class DemoSessions:
    def __init__(self, *, protected=True):
        self.protected = protected
        self.sessions = {}
        self.lock = Lock()

    def dispatch(self, body):
        if not isinstance(body, dict):
            raise ValueError("Expected a demo request.")
        operation = body.get("operation")
        if operation == "start" and set(body) == {"operation"}:
            return self.start()
        session_id = body.get("session")
        if not isinstance(session_id, str) or not ID.fullmatch(session_id):
            raise ValueError("Invalid demo session.")
        with self.lock:
            session = self.sessions.get(session_id)
            if not session or monotonic() - session.last_used > SESSION_IDLE:
                raise ValueError("This demo session expired. Reset the demo to reconnect.")
            session.last_used = monotonic()

        with session.lock:
            self.update(session, operation, body)
            session.last_used = monotonic()
            return session.view(session_id)

    def start(self):
        with self.lock:
            now = monotonic()
            self.sessions = {
                key: session for key, session in self.sessions.items()
                if now - session.last_used <= SESSION_IDLE or session.lock.locked()
            }
            if len(self.sessions) >= MAX_SESSIONS:
                raise ValueError("The local adapter has too many active demo sessions.")
            session_id = uuid4().hex
            self.sessions[session_id] = session = Session(protected=self.protected)
            return session.view(session_id)

    @staticmethod
    def update(session, operation, body):
        fields = {"session", "operation"}
        if operation == "resume" and set(body) == fields:
            return
        if operation == "message" and set(body) == fields | {"message", "requestId"}:
            message, request_id = body["message"], body["requestId"]
            if (not isinstance(message, str) or not 0 < len(message.strip()) <= 4000
                    or not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id)):
                raise ValueError("Send a message of 1 to 4000 characters and a valid request ID.")
            session.submit(request_id, message.strip())
            return
        if operation == "review":
            approval_id, approved = body.get("approvalId"), body.get("approved")
            if (set(body) != fields | {"approvalId", "approved"} or not isinstance(approval_id, str)
                    or not ID.fullmatch(approval_id) or type(approved) is not bool):
                raise ValueError("Invalid review decision.")
            session.review(approval_id, approved)
            return
        if operation == "reset" and set(body) == fields:
            session.reset()
            return
        raise ValueError("Unknown or invalid demo request.")
