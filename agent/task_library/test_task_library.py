from tasks import TASKS, run_actions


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
