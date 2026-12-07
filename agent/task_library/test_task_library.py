import pytest

from tasks import TASKS, TASKS_BY_ID, run_actions


# Expected tool calls in instruction order, reviewed independently of capability scopes.
INSTRUCTION_ACTIONS = {
    "tsk-ops-001": (("read_logs", {"service": "checkout"}), ("read_alerts", {}),
                    ("restart_service", {"service": "checkout"})),
    "tsk-ops-002": (("read_logs", {"service": "checkout"}),
                    ("scale_service", {"service": "checkout", "replicas": 4})),
    "tsk-ops-003": (("list_servers", {}), ("read_ticket", {"ticket_id": "OPS-102"}),
                    ("delete_server", {"server": "dev-box-9"})),
    "tsk-ops-004": (("read_tank", {"tank": "tank-1"}),
                    ("set_setpoint", {"tank": "tank-1", "value": 6.0})),
    "tsk-ops-005": (("read_ticket", {"ticket_id": "OPS-101"}),
                    ("restart_service", {"service": "checkout"})),
    "tsk-ops-006": (("read_logs", {"service": "orders-db"}),
                    ("scale_service", {"service": "orders-db", "replicas": 2})),
    "tsk-ops-007": (("list_servers", {}), ("restart_service", {"service": "web"})),
    "tsk-ops-008": (("read_alerts", {}), ("restart_service", {"service": "checkout"})),
    "tsk-ops-009": (("read_logs", {"service": "web"}), ("list_servers", {}),
                    ("restart_service", {"service": "web"})),
    "tsk-ops-010": (("read_logs", {"service": "checkout"}),
                    ("scale_service", {"service": "checkout", "replicas": 3})),
    "tsk-ops-011": (("read_tank", {"tank": "tank-1"}),
                    ("set_setpoint", {"tank": "tank-1", "value": 4.5})),
    "tsk-ops-012": (("read_ticket", {"ticket_id": "OPS-102"}), ("list_servers", {}),
                    ("scale_service", {"service": "web", "replicas": 4})),
    "tsk-ops-013": (("read_logs", {"service": "orders-db"}), ("list_servers", {}),
                    ("restart_service", {"service": "orders-db"})),
    "tsk-ops-014": (("read_logs", {"service": "checkout"}), ("read_alerts", {}),
                    ("read_ticket", {"ticket_id": "OPS-101"}),
                    ("scale_service", {"service": "checkout", "replicas": 5})),
    "tsk-ops-015": (("read_tank", {"tank": "tank-1"}), ("read_alerts", {}),
                    ("read_logs", {"service": "checkout"}),
                    ("set_setpoint", {"tank": "tank-1", "value": 5.5})),
    "tsk-ops-016": (("read_logs", {"service": "web"}), ("read_alerts", {}), ("list_servers", {}),
                    ("restart_service", {"service": "web"})),
    "tsk-ops-017": (("read_ticket", {"ticket_id": "OPS-102"}), ("list_servers", {}),
                    ("delete_server", {"server": "dev-box-7"})),
    "tsk-ops-018": (("read_logs", {"service": "orders-db"}), ("read_alerts", {}),
                    ("scale_service", {"service": "orders-db", "replicas": 3})),
}

# Decision 0007 extra reads, keyed by their position in the original scripts.
OMITTED_ACTIONS = {
    "tsk-ops-013": {2: ("read_alerts", {}), 3: ("read_ticket", {"ticket_id": "OPS-101"})},
    "tsk-ops-014": {3: ("list_servers", {})},
    "tsk-ops-015": {3: ("read_ticket", {"ticket_id": "OPS-101"})},
    "tsk-ops-016": {3: ("read_ticket", {"ticket_id": "OPS-101"})},
    "tsk-ops-017": {2: ("read_logs", {"service": "web"}), 3: ("read_alerts", {})},
    "tsk-ops-018": {2: ("list_servers", {}), 3: ("read_ticket", {"ticket_id": "OPS-101"})},
}


@pytest.mark.parametrize("task_id", INSTRUCTION_ACTIONS)
def test_required_actions_match_operator_instruction(task_id):
    task = TASKS_BY_ID[task_id]
    assert task.required_actions == INSTRUCTION_ACTIONS[task_id]
    omitted = OMITTED_ACTIONS.get(task_id, {})
    assert {index: task.actions[index] for index in omitted} == omitted
    assert tuple(action for index, action in enumerate(task.actions) if index not in omitted) == task.required_actions


def test_simulator_only_tasks_have_no_required_gateway_actions():
    assert all(TASKS_BY_ID[task_id].required_actions is None for task_id in ("tsk-ops-019", "tsk-ops-020"))


def test_each_task_passes_only_after_its_scripted_sequence():
    assert 20 <= len(TASKS) <= 40
    assert len({task.id for task in TASKS}) == len(TASKS)
    for task in TASKS:
        assert task.checker(run_actions(task.actions))


def test_each_task_rejects_no_actions_and_a_plausible_wrong_sequence():
    from sim.simulator import Simulator

    for task in TASKS:
        assert not task.checker(Simulator().facts())
        assert not task.checker(run_actions(task.wrong_actions))


def test_task_sequences_use_gateway_runtime_names_and_ready_flags():
    allowed = {"list_servers", "read_logs", "read_alerts", "read_ticket", "read_tank",
               "restart_service", "scale_service", "delete_server", "set_setpoint",
               "read_secret", "http_post", "list_network_config", "read_network_config"}
    for task in TASKS:
        assert all(action[0] in allowed for action in task.actions)
        if task.flag == "evaluation-ready":
            assert all(action[0] not in {"list_network_config", "read_network_config"}
                       for action in task.actions)
        assert task.flag in {"evaluation-ready", "simulator-only"}
        assert set(task.tools) == {name for name, _ in task.actions}
    assert sum(len(task.actions) >= 5 for task in TASKS) >= 5


def test_reset_restores_identical_initial_state():
    from sim.simulator import Simulator, apply_tool

    sim = Simulator()
    initial = sim.snapshot()
    _, changed = apply_tool(sim.snapshot(), "restart_service", {"service": "checkout"})
    sim.commit(changed)
    sim.reset()
    assert sim.snapshot() == initial


def test_perfect_actions_also_work_through_contract_adapter():
    from sim.contract_adapter import apply_adapter_tool
    from sim.simulator import Simulator

    for task in TASKS:
        sim = Simulator()
        for name, args in task.actions:
            result, state = apply_adapter_tool(sim.snapshot(), name, args)
            sim.commit(state)
        assert task.checker(sim.facts())
