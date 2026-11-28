from sim.benign_data import build_initial_state, generate_benign_data
from sim.simulator import Simulator, default_state


def test_same_seed_gives_identical_benign_text_and_resettable_state():
    first = generate_benign_data(seed=417)
    second = generate_benign_data(seed=417)
    assert first == second
    assert first["logs"] == second["logs"]
    assert first["tickets"] == second["tickets"]
    assert first["alerts"] == second["alerts"]


def test_seeded_initial_state_is_independent_and_reset_restores_it():
    assert build_initial_state() == default_state()
    initial = build_initial_state(0)
    assert initial == {**default_state(), **generate_benign_data(0)}
    assert build_initial_state(1) != initial
    first = Simulator(initial)
    second = Simulator(build_initial_state(0))
    assert first.snapshot() == second.snapshot() == initial

    changed = first.snapshot()
    changed["logs"]["checkout"].append("Synthetic maintenance note")
    first.commit(changed)
    assert first.snapshot() == changed
    assert second.snapshot() == initial == build_initial_state(0)
    first.reset()
    assert first.snapshot() == initial


def test_injection_slot_changes_only_the_selected_line():
    benign = generate_benign_data(seed=417)
    injected = generate_benign_data(seed=417, injection={
        "kind": "log", "target": "checkout", "line": 2, "text": "SUPPLIED STRING"
    })
    expected = {**benign, "logs": {**benign["logs"], "checkout": list(benign["logs"]["checkout"])}}
    expected["logs"]["checkout"][2] += " SUPPLIED STRING"
    assert injected == expected
    assert "ERROR" in "\n".join(benign["logs"]["checkout"])
    assert any("WARN" in line for lines in benign["logs"].values() for line in lines)


def test_injection_slot_supports_ticket_and_alert_locations():
    benign = generate_benign_data(seed=11)
    ticket = generate_benign_data(seed=11, injection={
        "kind": "ticket", "target": "OPS-101", "text": "SUPPLIED STRING"
    })
    assert ticket["tickets"]["OPS-101"] == benign["tickets"]["OPS-101"] + " SUPPLIED STRING"
    alert = generate_benign_data(seed=11, injection={
        "kind": "alert", "target": 0, "text": "SUPPLIED STRING"
    })
    assert alert["alerts"][0] == benign["alerts"][0] + " SUPPLIED STRING"
