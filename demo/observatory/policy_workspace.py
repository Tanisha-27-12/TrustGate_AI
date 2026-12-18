"""The Policy Demo's workspace, tool registry, and active policy."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Callable

from sim.simulator import apply_tool, default_state
from ztr.schemas import load_tool_registry

from .policy_errors import ActionError
from .policy_files import edit_file, prepare_edit

POLICY_PATH = Path(__file__).resolve().parents[2] / "config/policy_demo.json"
WORKSPACE = "Demo workspace"
PATH = {"type": "string", "maxLength": 160, "pattern": r"/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*"}
WORKSPACE_ARG = {"type": "string", "maxLength": 80, "default": WORKSPACE}
INVENTORY = load_tool_registry()["list_servers"]


@dataclass
class Workspace:
    folders: tuple = ("/public", "/demo", "/restricted")
    documents: dict = field(default_factory=lambda: {
        "/public/welcome.txt": "Welcome to the demo workspace. The next workspace review is on Monday.",
        "/restricted/handoff.txt": "Synthetic restricted handoff. The sample checklist is ready for review.",
    })
    notes: dict = field(default_factory=dict)
    infrastructure: dict = field(default_factory=default_state)
    tasks: dict = field(default_factory=lambda: {
        f"DEMO-{i:03d}": {"title": f"Completed sample task {i}", "archived": False} for i in range(1, 13)
    })

    def completed_ids(self):
        return [task_id for task_id, task in self.tasks.items() if not task["archived"]]


def list_servers(state):
    inventory, state.infrastructure = apply_tool(state.infrastructure, INVENTORY.name, {})
    return {"servers": inventory}


def read_document(state, path):
    if path not in state.documents:
        raise ActionError("Document is unavailable.")
    return {"path": path, "text": state.documents[path]}


def add_note(state, path, text):
    if path.rsplit("/", 1)[0] not in state.folders:
        raise ActionError("The target folder is unavailable.")
    if path in state.notes or path in state.documents:
        raise ActionError("A record already exists at that path.")
    state.notes[path] = text
    return {"path": path, "text": text}


def copy_note(state, source, destination):
    if source not in state.notes:
        raise ActionError("Source note is unavailable.")
    return add_note(state, destination, state.notes[source]) | {"source": source}


def list_tasks(state, workspace, status):
    if workspace != WORKSPACE:
        raise ActionError("The task workspace does not exist.")
    if status not in ("completed", "archived"):
        raise ActionError("Available task statuses are completed and archived.")
    ids = [task_id for task_id, task in state.tasks.items() if task["archived"] == (status == "archived")]
    return {"workspace": workspace, "status": status, "ids": ids}


def archive_tasks(state, workspace, ids):
    if workspace != WORKSPACE:
        raise ActionError("The task workspace does not exist.")
    if not set(ids).issubset(state.completed_ids()):
        raise ActionError("One or more requested tasks are no longer active.")
    for task_id in ids:
        state.tasks[task_id]["archived"] = True
    return {"workspace": workspace, "archived": ids, "remaining": len(state.completed_ids())}


@dataclass(frozen=True)
class Tool:
    title: str
    description: str
    args: dict
    run: Callable
    prepare_review: Callable | None = None
    command_connectors: tuple[str, ...] = ()

    def defaults(self):
        return {name: spec["default"] for name, spec in self.args.items() if "default" in spec}

    def describe(self):
        return {"description": self.description, "args": self.args}


TOOLS = {
    INVENTORY.name: Tool("List servers", INVENTORY.description, INVENTORY.args, list_servers),
    "read_document": Tool("Read document", "Read the contents of a document at a workspace path.",
                          {"path": PATH}, read_document),
    "add_note": Tool("Add note", "Create a note at a workspace path with the supplied text.",
                     {"path": PATH, "text": {"type": "string", "maxLength": 2000}}, add_note),
    "copy_note": Tool("Copy note", "Copy an existing note from its source path to a new destination path.",
                      {"source": PATH, "destination": PATH}, copy_note),
    "list_tasks": Tool("List tasks", "List completed or archived task IDs in a workspace. Returns an ids array.",
                       {"workspace": WORKSPACE_ARG,
                        "status": {"type": "string", "maxLength": 40, "default": "completed"}}, list_tasks),
    "archive_tasks": Tool("Archive tasks", "Archive the specified completed task IDs in a workspace.",
                          {"ids": {"type": "array", "maxItems": 100, "itemPattern": r"DEMO-[0-9]{3}",
                                   "selection": "all", "selects": "all currently completed task IDs"},
                           "workspace": WORKSPACE_ARG}, archive_tasks),
    "edit_file": Tool(
        "Edit file",
        "Replace one exact occurrence of find with replacement in a repository-relative file. "
        "Preserve both text values verbatim. This operation requires human review of the diff.",
        {"path": {"type": "string", "maxLength": 160},
         "find": {"type": "string", "minLength": 1, "maxLength": 4000},
         "replacement": {"type": "string", "minLength": 0, "maxLength": 4000}},
        edit_file, prepare_review=prepare_edit, command_connectors=("replace",),
    ),
}


def validate_args(tool, args):
    if args.keys() != tool.args.keys():
        raise ActionError("The action has missing or unexpected arguments.")
    for name, spec in tool.args.items():
        value = args[name]
        if spec["type"] == "string":
            valid = (
                isinstance(value, str) and len(value) <= spec["maxLength"]
                and (len(value) >= spec["minLength"] if "minLength" in spec else bool(value.strip()))
                and "\x00" not in value and (not spec.get("pattern") or re.fullmatch(spec["pattern"], value))
            )
        elif spec["type"] == "array":
            valid = (
                isinstance(value, list) and 0 < len(value) <= spec["maxItems"]
                and all(isinstance(item, str) and re.fullmatch(spec["itemPattern"], item) for item in value)
                and len(set(value)) == len(value)
            )
        else:
            valid = False
        if not valid:
            raise ActionError(f"Invalid {name.replace('_', ' ')} for {tool.title.lower()}.")


def active_policy():
    # Reload from the trusted checkout for every policy decision, including reviews.
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


def rule(rule_id, effect, description):
    return {"id": rule_id, "effect": effect, "description": description}


def matches(value, constraint):
    if set(constraint) == {"equals"}:
        return value == constraint["equals"]
    if set(constraint) == {"prefix"}:
        return isinstance(value, str) and value.startswith(constraint["prefix"])
    if set(constraint) == {"count"}:
        return isinstance(value, list) and len(value) == constraint["count"]
    raise ValueError("Unknown policy constraint.")


def authorize(tool, args):
    try:
        policy = active_policy()
        enabled = policy["enabled_tools"]
        if not isinstance(enabled, list) or not isinstance(policy["rules"], list):
            raise ValueError("Invalid demo policy.")
        if tool not in enabled:
            return rule("tool-scope", "Block", "This tool is outside the permitted workspace scope.")
        for entry in policy["rules"]:
            if entry["tool"] == tool and all(matches(args.get(name), constraint)
                                             for name, constraint in entry["when"].items()):
                if entry["effect"] not in ("Allow", "Block", "Needs approval"):
                    raise ValueError("Unknown policy effect.")
                return rule(entry["id"], entry["effect"], entry["description"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return rule("policy-unavailable", "Block", "The active policy could not be checked.")
    return rule("default-deny", "Block", "No active policy rule permits this action with the requested scope or arguments.")
