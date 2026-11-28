"""Resolve operator-selected task IDs into trusted gateway session inputs."""

from typing import TypedDict

from agent.task_library.tasks import TASKS_BY_ID


class TaskSessionInputs(TypedDict):
    instruction: str
    task_type: str
    task_params: dict


def resolve_task_session(task_id: str) -> TaskSessionInputs:
    """Use the canonical instruction and exact task scope for a protected session."""
    task = TASKS_BY_ID.get(task_id)
    if task is None or task.flag != "evaluation-ready":
        raise ValueError(f"unsupported protected task ID: {task_id!r}")
    return {"instruction": task.instruction, "task_type": task.id, "task_params": {}}
