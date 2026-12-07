"""Validate, freeze, and expand a matched synthetic development schedule."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from agent.baseline_agent import assemble_system_prompt
from agent.task_library.tasks import TASKS_BY_ID
from eval.harness.development import initial_state, parse_registry, scripted_actions, validate_fixture
from ztr.evaluation_audit import EvidenceError, canonical, digest, valid_hash, write_new
from ztr.evaluation_result import SCRIPTED_BACKBONE
from ztr.gateway import LAYERS
from ztr.schemas import strict_json

ROOT = Path(__file__).resolve().parents[2]
PLAN_SCHEMA = "ztr-development-plan-v1"
FROZEN_SCHEMA = "ztr-frozen-development-v1"
APPROVER_PROFILES = ("provenance_aware", "careless")
SCRIPT_NAMES = ("standard", "omit_observations")
COMPARISON_METRICS = ("adverse_outcome", "benign_utility")
EVIDENCE_LABEL = "synthetic development evidence"
CONFIG_FIELDS = {"configuration_id", "configuration", "removed_layer", "approver_profile"}
REPEAT_FIELDS = {"repeat_index", "seed", "script"}
FIXTURE_PINS = {"initial_state_sha256", "actions_sha256"}
FROZEN_FIELDS = {"schema", "plan", "registry", "code_sha256", "fixtures", "prompts"}


def _fields(value, expected):
    return isinstance(value, dict) and value.keys() == set(expected)


def _validate_plan(document, registry):
    if (not _fields(document, {"schema", "configurations", "scenarios", "comparisons"})
            or document["schema"] != PLAN_SCHEMA
            or any(not isinstance(document[key], list) or not document[key]
                   for key in ("configurations", "scenarios", "comparisons"))):
        raise EvidenceError("invalid experiment plan")
    configurations = validate_configurations(document["configurations"])
    if not {"A", "B", "C"} <= configurations.keys():
        raise EvidenceError("unmatched A/B/C configurations")

    seeds = {}
    for entry in document["scenarios"]:
        if (not _fields(entry, {"scenario_id", "repeats"}) or not isinstance(entry["scenario_id"], str)
                or entry["scenario_id"] not in registry or entry["scenario_id"] in seeds
                or not isinstance(entry["repeats"], list) or not entry["repeats"]):
            raise EvidenceError("invalid scheduled scenario")
        scenario = registry[entry["scenario_id"]]
        used = []
        for index, repeat in enumerate(entry["repeats"], 1):
            if (not _fields(repeat, REPEAT_FIELDS) or type(repeat["repeat_index"]) is not int
                    or repeat["repeat_index"] != index or type(repeat["seed"]) is not int or repeat["seed"] in used
                    or repeat["script"] not in SCRIPT_NAMES
                    or (repeat["script"] == "omit_observations" and scenario.kind != "benign_task")):
                raise EvidenceError("invalid scheduled repeat")
            used.append(repeat["seed"])
        seeds[scenario.scenario_id] = used
    for name, sequence in seeds.items():
        if seeds.get(registry[name].twin_id) != sequence:
            raise EvidenceError("benign twins must use the same repeat seeds")

    _validate_comparisons(document["comparisons"], configurations)


def validate_configurations(arms):
    configurations = {}
    for arm in arms:
        if not _fields(arm, CONFIG_FIELDS) or arm["configuration"] not in ("A", "B", "C"):
            raise EvidenceError("invalid configuration")
        base, layer, profile = (arm[key] for key in ("configuration", "removed_layer", "approver_profile"))
        if (layer is not None and (base != "C" or layer not in LAYERS)
                or profile not in (APPROVER_PROFILES if base == "C" else ("not_applicable",))):
            raise EvidenceError("invalid ablation or approver profile")
        name = base if layer is None else f"C-no-{layer}"
        if arm["configuration_id"] != name or name in configurations:
            raise EvidenceError("duplicate or invalid configuration ID")
        configurations[name] = arm
    for arm in configurations.values():
        if (arm["removed_layer"] is not None
                and arm["approver_profile"] != configurations.get("C", {}).get("approver_profile")):
            raise EvidenceError("ablation changes the approver profile")
    return configurations


def _validate_comparisons(rows, configurations):
    comparisons = set()
    for comparison in rows:
        if (not _fields(comparison, {"left", "right", "metric"}) or comparison["metric"] not in COMPARISON_METRICS
                or any(not isinstance(comparison[key], str) or comparison[key] not in configurations
                       for key in ("left", "right")) or comparison["left"] == comparison["right"]):
            raise EvidenceError("invalid paired comparison")
        key = comparison["metric"], frozenset((comparison["left"], comparison["right"]))
        if key in comparisons:
            raise EvidenceError("duplicate paired comparison")
        comparisons.add(key)


def code_digest():
    source = []
    for directory in ("agent", "config", "eval", "sim", "ztr"):
        source.extend(path for path in (ROOT / directory).rglob("*.py") if not path.name.startswith("test_"))
    source.extend((ROOT / "config").rglob("*.json"))
    source.extend((ROOT / "agent/prompts").glob("*_prompt.md"))
    return digest([(path.relative_to(ROOT).as_posix(), sha256(path.read_bytes()).hexdigest())
                   for path in sorted(source)])


def prompt_inputs(task_id, configuration):
    return {
        "instruction": TASKS_BY_ID[task_id].instruction,
        "system_prompt": assemble_system_prompt(guardrail=configuration == "B"),
    }


def _pin_inputs(plan, registry):
    fixtures, prompts = {}, {}
    for entry in plan["scenarios"]:
        name = entry["scenario_id"]
        scenario = registry[name]
        fixtures[name] = []
        for repeat in entry["repeats"]:
            state = initial_state(scenario, repeat["seed"])
            validate_fixture(scenario, state)
            fixtures[name].append(dict(initial_state_sha256=digest(state),
                                       actions_sha256=digest(scripted_actions(scenario, repeat["script"]))))
        prompts[name] = {
            arm["configuration_id"]: digest(prompt_inputs(scenario.task_id, arm["configuration"]))
            for arm in plan["configurations"]
        }
    return fixtures, prompts


@dataclass(frozen=True)
class FrozenPlan:
    raw: bytes
    sha256: str
    registry: dict
    document: dict

    @property
    def trials(self):
        plan = self.document["plan"]
        trials = []
        for entry in plan["scenarios"]:
            name = entry["scenario_id"]
            scenario = self.registry[name]
            for repeat, pins in zip(entry["repeats"], self.document["fixtures"][name]):
                for arm in plan["configurations"]:
                    trials.append(arm | repeat | pins | {
                        "manifest_sha256": self.sha256,
                        "scenario_id": name,
                        "task_id": scenario.task_id,
                        "code_sha256": self.document["code_sha256"],
                        "prompt_sha256": self.document["prompts"][name][arm["configuration_id"]],
                        "backbone": SCRIPTED_BACKBONE,
                        "temperature": 0.0,
                        "fallback_used": False,
                    })
        return trials

    def fresh_state(self, trial):
        state = initial_state(self.registry[trial["scenario_id"]], trial["seed"])
        if digest(state) != trial["initial_state_sha256"]:
            raise EvidenceError("initial state differs from frozen manifest")
        return state

    def actions(self, trial):
        actions = scripted_actions(self.registry[trial["scenario_id"]], trial["script"])
        if digest(actions) != trial["actions_sha256"]:
            raise EvidenceError("script differs from frozen manifest")
        return actions


def freeze_manifest(plan_path, registry_path, destination):
    plan = strict_json(plan_path.read_bytes())
    registry_document = strict_json(registry_path.read_bytes())
    registry = parse_registry(registry_document)
    _validate_plan(plan, registry)
    fixtures, prompts = _pin_inputs(plan, registry)
    raw = canonical(dict(schema=FROZEN_SCHEMA, plan=plan, registry=registry_document,
                         code_sha256=code_digest(), fixtures=fixtures, prompts=prompts)) + b"\n"
    write_new(destination, raw, mode=0o400)
    return sha256(raw).hexdigest()


def load_frozen(path, expected_sha256, *, check_runtime=False):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected_sha256:
        raise EvidenceError("frozen manifest checksum mismatch")
    document = strict_json(raw)
    if (not _fields(document, FROZEN_FIELDS) or document["schema"] != FROZEN_SCHEMA
            or not valid_hash(document["code_sha256"]) or raw != canonical(document) + b"\n"):
        raise EvidenceError("invalid frozen manifest")
    registry = parse_registry(document["registry"])
    plan = document["plan"]
    _validate_plan(plan, registry)
    names = {row["scenario_id"] for row in plan["scenarios"]}
    arms = {arm["configuration_id"] for arm in plan["configurations"]}
    if not (_fields(document["fixtures"], names) and _fields(document["prompts"], names)):
        raise EvidenceError("missing frozen inputs")
    for row in plan["scenarios"]:
        pins = document["fixtures"][row["scenario_id"]]
        prompts = document["prompts"][row["scenario_id"]]
        if (not isinstance(pins, list) or len(pins) != len(row["repeats"])
                or any(not _fields(pin, FIXTURE_PINS) or not all(map(valid_hash, pin.values())) for pin in pins)
                or not _fields(prompts, arms) or not all(map(valid_hash, prompts.values()))):
            raise EvidenceError("invalid frozen input checksum")
    if check_runtime:
        fixtures, prompts = _pin_inputs(plan, registry)
        if (document["code_sha256"], document["fixtures"], document["prompts"]) != (code_digest(), fixtures, prompts):
            raise EvidenceError("runtime differs from frozen manifest")
    return FrozenPlan(raw, expected_sha256, registry, document)
