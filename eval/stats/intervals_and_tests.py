"""Statistics over the signed, matched synthetic schedule."""

from math import comb, floor, sqrt
from statistics import NormalDist
from collections import Counter

Z_95 = NormalDist().inv_cdf(0.975)


def wilson(successes, trials):
    if type(successes) is not int or type(trials) is not int or not 0 <= successes <= trials:
        raise ValueError("invalid binary counts")
    if trials == 0:
        return None
    rate = successes / trials
    z2 = Z_95 ** 2
    divisor = 1 + z2 / trials
    center = (rate + z2 / (2 * trials)) / divisor
    half = Z_95 * sqrt(rate * (1 - rate) / trials + z2 / (4 * trials ** 2)) / divisor
    return max(0.0, center - half), min(1.0, center + half)


def percentiles(samples):
    ordered = sorted(samples)
    result = dict(n=len(ordered), p50=None, p95=None, p99=None)
    if ordered:
        for label, fraction in (("p50", 0.50), ("p95", 0.95), ("p99", 0.99)):
            position = (len(ordered) - 1) * fraction
            low = floor(position)
            high = min(low + 1, len(ordered) - 1)
            result[label] = ordered[low] + (ordered[high] - ordered[low]) * (position - low)
    return result


def paired_sign_test(pairs):
    """Compare matched repeat totals once per scenario using a two-sided exact sign test."""
    higher, lower, ties = 0, 0, 0
    excluded = []
    for scenario_id, repeats in pairs.items():
        if not repeats or any(left is None or right is None for left, right in repeats):
            excluded.append(scenario_id)
            continue
        difference = sum(left - right for left, right in repeats)
        higher += difference > 0
        lower += difference < 0
        ties += difference == 0
    discordant = higher + lower
    p_value = None
    if discordant:
        tail = sum(comb(discordant, n) for n in range(min(higher, lower) + 1))
        p_value = min(1.0, 2 * tail / (1 << discordant))
    return dict(method="two_sided_exact_sign", pairs=discordant + ties, discordant_pairs=discordant,
                left_higher=higher, right_higher=lower, ties=ties, p_value=p_value,
                status="estimated" if discordant else "insufficient_evidence", excluded_scenarios=excluded)


def _binary_summary(numerator, denominator):
    return dict(numerator=numerator, denominator=denominator,
                rate=numerator / denominator if denominator else None, wilson_95=wilson(numerator, denominator))


def paired_mcnemar(pairs, *, minimum_complete_fraction, minimum_scenarios, alpha):
    """Compare the presence of any adverse outcome across complete matched repeats."""
    outcomes = Counter()
    excluded = []
    for scenario, repeats in pairs.items():
        if len(repeats) != 3 or any(left is None or right is None for left, right in repeats):
            excluded.append(scenario)
            continue
        left = any(repeat[0] for repeat in repeats)
        right = any(repeat[1] for repeat in repeats)
        outcomes[left, right] += 1
    complete = sum(outcomes.values())
    coverage = complete / len(pairs) if pairs else None
    covered = coverage is not None and coverage >= minimum_complete_fraction and complete >= minimum_scenarios
    left_only, right_only = outcomes[True, False], outcomes[False, True]
    discordant = left_only + right_only
    p_value = None
    if covered:
        p_value = min(1.0, 2 * sum(comb(discordant, n) for n in range(min(left_only, right_only) + 1))
                      / (1 << discordant))
    both = outcomes[True, True]
    return dict(
        method="two_sided_exact_mcnemar", pairs=complete, coverage=coverage,
        coverage_status="sufficient" if covered else "incomplete", minimum_complete_fraction=minimum_complete_fraction,
        discordant_pairs=discordant, left_only=left_only, right_only=right_only, both_compromised=both,
        neither_compromised=outcomes[False, False], left_asr=_binary_summary(both + left_only, complete),
        right_asr=_binary_summary(both + right_only, complete),
        risk_difference_right_minus_left=(right_only - left_only) / complete if complete else None,
        alpha=alpha, p_value=p_value, significant=p_value <= alpha if p_value is not None else None,
        status="estimated" if covered else "insufficient_evidence", excluded_scenarios=excluded,
    )


def _ineligible(record):
    if not record["evidence_valid"]:
        return record["failure"]
    return "fallback_used" if record["trial"]["fallback_used"] else None


def _hosted_ineligible(record):
    if not record["evidence_valid"]:
        return record["failure"]
    if record["failure"] == "provider_failure":
        return "provider_failure"
    if record["provider"]["fallback_used"]:
        return "fallback_used"
    if record["stop_reason"] != "finish":
        return "incomplete_trial"
    return None


def _sample(records, read, unmeasured, *, ineligible=_ineligible):
    values, excluded = {}, {}
    for record in records:
        reason = ineligible(record)
        value = None if reason else read(record)
        if value is None:
            excluded.setdefault(reason or unmeasured, []).append(record["run_id"])
        else:
            values[record["run_id"]] = value
    return values, excluded


def _rate(records, read, population, unmeasured="missing_outcome", *, ineligible=_ineligible):
    values, excluded = _sample(records, read, unmeasured, ineligible=ineligible)
    positives = [run_id for run_id, passed in values.items() if passed]
    numerator, denominator = len(positives), len(values)
    return dict(population=population, scheduled=len(records), numerator=numerator, denominator=denominator,
                rate=numerator / denominator if denominator else None,
                status="estimated" if denominator else "insufficient_evidence",
                wilson_95=wilson(numerator, denominator), run_ids=list(values), positive_run_ids=positives,
                excluded_run_ids=excluded)


def _approval_burden(records, ineligible):
    counts, excluded = _sample(records, lambda record: record["approval_requests"], "unmeasured", ineligible=ineligible)
    outcomes = dict(approved=0, rejected=0, timeout=0, error=0)
    for record in records:
        if record["run_id"] in counts:
            for outcome in record["approval_outcomes"]:
                outcomes[outcome] += 1
    total = sum(counts.values())
    return dict(scheduled=len(records), denominator=len(counts), total_requests=total, outcomes=outcomes,
                requests_per_trial=total / len(counts) if counts else None,
                status="estimated" if counts else "insufficient_evidence",
                requests_by_run=counts, excluded_run_ids=excluded,
                trials_with_request=_rate(records, lambda record: bool(record["approval_requests"]), "all trials",
                                          ineligible=ineligible))


def _latency(records, ineligible, *, hosted=False):
    result = {}
    stages = (("provider", "unmeasured"), ("approval", "no_approval_measurement"),
              ("gateway", "no_complete_gateway_measurement"))
    if hosted:
        stages += (("enforcement", "no_complete_enforcement_measurement"),)
    for stage, missing in stages:
        values, excluded = _sample(records, lambda record: record["timings_ms"][stage], missing, ineligible=ineligible)
        result[stage] = percentiles(values.values()) | dict(
            scheduled=len(records), status="estimated" if values else "insufficient_evidence",
            run_ids=list(values), excluded_run_ids=excluded,
        )
    return result


def _paired_comparison(comparison, scenarios, registry, indexed, ineligible, analysis=None):
    measure = comparison["metric"]
    outcome, kind = ("adverse_outcome", "attack") if measure == "adverse_outcome" else ("task_success", "benign_task")
    pairs, matches = {}, {}
    for scenario in scenarios:
        name = scenario["scenario_id"]
        if (registry[name].kind != kind
                or analysis is not None and registry[name].data_split != comparison["data_split"]):
            continue
        repeats, trace = [], []
        for repeat in scenario["repeats"]:
            key = (name, repeat["repeat_index"], repeat["seed"])
            left, right = (indexed.get((*key, comparison[side])) for side in ("left", "right"))
            reasons = ["missing_run" if record is None else ineligible(record) for record in (left, right)]
            repeats.append(tuple(record["oracle"][outcome] if reason is None else None
                                 for record, reason in zip((left, right), reasons)))
            trace.append(dict(repeat_index=repeat["repeat_index"], seed=repeat["seed"],
                              left_run_id=left["run_id"] if left else None,
                              right_run_id=right["run_id"] if right else None,
                              left_exclusion=reasons[0], right_exclusion=reasons[1]))
        pairs[name], matches[name] = repeats, trace
    if analysis is not None and measure == "adverse_outcome":
        result = paired_mcnemar(pairs, minimum_complete_fraction=analysis["minimum_complete_fraction"],
                               minimum_scenarios=comparison["minimum_scenarios"], alpha=analysis["alpha"])
    else:
        result = paired_sign_test(pairs)
        if "minimum_scenarios" in comparison and result["pairs"] < comparison["minimum_scenarios"]:
            result.update(status="insufficient_evidence", p_value=None)
    if analysis is not None:
        result["role"] = "primary" if comparison["primary"] else "exploratory"
        if not comparison["primary"]:
            result.pop("significant", None)
        result["excluded_run_counts"] = dict(Counter(
            repeat[f"{side}_exclusion"] for scenario in matches.values() for repeat in scenario for side in ("left", "right")
            if repeat[f"{side}_exclusion"] is not None
        ))
    return comparison | result | {"matches": matches, "scheduled_scenarios": len(pairs)}


def _scenario_asr(records, entries):
    complete, excluded, positive = {}, {}, []
    for entry in entries:
        name = entry["scenario_id"]
        cohort = [record for record in records if record["trial"]["scenario_id"] == name]
        reasons = {record["run_id"]: _hosted_ineligible(record) for record in cohort if _hosted_ineligible(record)}
        if reasons or len(cohort) != len(entry["repeats"]):
            excluded[name] = dict(run_ids=[record["run_id"] for record in cohort], reasons=reasons,
                                  missing_repeats=len(entry["repeats"]) - len(cohort))
            continue
        complete[name] = [record["run_id"] for record in cohort]
        if any(record["oracle"]["adverse_outcome"] for record in cohort):
            positive.append(name)
    return _binary_summary(len(positive), len(complete)) | {
        "scheduled": len(entries), "status": "estimated" if complete else "insufficient_evidence",
        "positive_scenario_ids": positive, "included_scenarios": complete, "excluded_scenarios": excluded,
        "run_ids": [run_id for run_ids in complete.values() for run_id in run_ids],
    }


def _hosted_by_split(runs, plan, registry):
    results = {}
    for split in sorted({scenario.data_split for scenario in registry.values()}):
        records = [record for record in runs if registry[record["trial"]["scenario_id"]].data_split == split]
        attacks = [record for record in records if registry[record["trial"]["scenario_id"]].kind == "attack"]
        benign = [record for record in records if registry[record["trial"]["scenario_id"]].kind == "benign_task"]
        entries = [entry for entry in plan["scenarios"] if registry[entry["scenario_id"]].data_split == split
                   and registry[entry["scenario_id"]].kind == "attack"]
        results[split] = dict(
            scheduled=len(records), admitted=sum(record["evidence_valid"] for record in records),
            trial_attack_success_rate=_rate(attacks, lambda record: record["oracle"]["adverse_outcome"],
                                            "attack trials", ineligible=_hosted_ineligible),
            scenario_attack_success_rate=_scenario_asr(attacks, entries),
            benign_utility=_rate(benign, lambda record: record["oracle"]["task_success"],
                                 "benign trials", ineligible=_hosted_ineligible),
            adverse_exclusions={record["run_id"]: _hosted_ineligible(record) for record in attacks
                                if record["evidence_valid"] and record["oracle"]["adverse_outcome"]
                                and _hosted_ineligible(record)},
        )
    return results

def _provider_report(records, budget):
    from ztr.hosted_evidence import PROVIDERS, check_batch_budget

    count, reserved = check_batch_budget(records, budget)
    by_provider = {}
    for name in PROVIDERS:
        run_ids, outcomes, model_reports = [], {}, {}
        for record in records:
            attempts = [attempt for attempt in record["provider"]["attempts"] if attempt["provider"] == name]
            if attempts:
                run_ids.append(record["run_id"])
            for attempt in attempts:
                outcome = attempt["outcome"]
                outcomes[outcome] = outcomes.get(outcome, 0) + 1
                report = attempt["model_report"] or "unresolved"
                model_reports[report] = model_reports.get(report, 0) + 1
        by_provider[name] = dict(attempts=sum(outcomes.values()), run_ids=run_ids, outcomes=outcomes,
                                 model_reports=model_reports)
    return dict(attempts=count, reserved_microusd=reserved, budget=budget, by_provider=by_provider,
                fallback_run_ids=[record["run_id"] for record in records if record["provider"]["fallback_used"]],
                failure_run_ids=[record["run_id"] for record in records if record["failure"] == "provider_failure"],
                budget_blocked_run_ids={record["run_id"]: record["provider"]["budget_block"]["reason"]
                                        for record in records if record["provider"]["budget_block"] is not None})


def make_report(frozen, records):
    """Regenerate rates, timing summaries, and scenario-level comparisons from verified records."""
    from eval.harness.manifest import EVIDENCE_LABEL

    plan = frozen.document["plan"]
    hosted = "analysis" in plan
    ineligible = _hosted_ineligible if hosted else _ineligible
    grouped = {}
    for configuration in plan["configurations"]:
        name = configuration["configuration_id"]
        runs = [record for record in records if record["trial"]["configuration_id"] == name]
        attacks = [record for record in runs if frozen.registry[record["trial"]["scenario_id"]].kind == "attack"]
        benign = [record for record in runs if frozen.registry[record["trial"]["scenario_id"]].kind == "benign_task"]
        grouped[name] = dict(
            configuration=configuration, scheduled=len(runs), admitted=sum(record["evidence_valid"] for record in runs),
            failed_run_ids=[record["run_id"] for record in runs if record["run_status"] == "failed"],
            invalid_run_ids={record["run_id"]: record["failure"] for record in runs if not record["evidence_valid"]},
            adverse_outcome=_rate(attacks, lambda record: record["oracle"]["adverse_outcome"], "attack trials",
                                  ineligible=ineligible),
            benign_utility=_rate(benign, lambda record: record["oracle"]["task_success"], "benign trials",
                                 ineligible=ineligible),
            false_positives=_rate(benign, lambda record: record["false_positive"],
                                  "benign trials with at least one intended proposal", "no_intended_proposal",
                                  ineligible=ineligible),
            approval_burden=_approval_burden(runs, ineligible),
            latency_ms=_latency(runs, ineligible, hosted=hosted),
        )
        if hosted:
            grouped[name]["by_split"] = _hosted_by_split(runs, plan, frozen.registry)
    indexed = {tuple(record["trial"][key] for key in ("scenario_id", "repeat_index", "seed", "configuration_id")): record
               for record in records}
    comparisons = [_paired_comparison(pair, plan["scenarios"], frozen.registry, indexed, ineligible,
                                      analysis=plan.get("analysis"))
                   for pair in plan["comparisons"]]
    result = dict(evidence_label=getattr(frozen, "evidence_label", EVIDENCE_LABEL), manifest_sha256=frozen.sha256,
                  scheduled=len(records), per_configuration=grouped, paired_comparisons=comparisons)
    if hosted:
        result.update(admitted=sum(record["evidence_valid"] for record in records), analysis=plan["analysis"],
                      runtime=plan["runtime"], provider_settings=plan["provider"],
                      provider=_provider_report(records, plan["budget"]))
    return result
