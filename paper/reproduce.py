"""Rebuild INFinit results from task-group counts. See README.md for denominators."""
import argparse
import csv
import json
import random
import statistics
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
STRINGS = {"domain", "block", "agent", "cohort", "panel", "condition", "harness", "subset"}


def read(name, folder=DATA):
    with (folder / (name + ".csv")).open(encoding="utf-8", newline="") as stream:
        return [{k: (v if k in STRINGS else float(v) if k == "seconds" else int(v))
                 for k, v in row.items()} for row in csv.DictReader(stream)]


def group(rows, *keys):
    parts = defaultdict(list)
    for row in rows:
        parts[tuple(row[k] for k in keys)].append(row)
    return parts


def count(rows, field):
    return sum(r[field] for r in rows)


def percentage(n, total):
    return 100 * n / total if total else None


def equal_groups(rows, numerator, denominator="worlds"):
    # Inside a block, each scenario has the same number of parallel worlds.
    return statistics.fmean(r[numerator] / r[denominator] for r in rows)


@lru_cache(maxsize=8)
def draws(domains, repeats=4000):
    rng = random.Random(130663)
    strata = defaultdict(list)
    for pos, domain in enumerate(domains):
        strata[domain].append(pos)
    return tuple(tuple(i for pool in strata.values() for i in rng.choices(pool, k=len(pool)))
                 for _ in range(repeats))


def interval(rows, score):
    """Keep all three workload draws and all worlds of a sampled task group together."""
    rows = sorted(rows, key=lambda r: r["block"])
    values = [score(r) for r in rows]
    means = sorted(sum(map(values.__getitem__, ids)) / len(ids)
                   for ids in draws(tuple(r["domain"] for r in rows)))
    return [100 * statistics.fmean(values), 100 * means[100], 100 * means[3900]]


def main_table(rows):
    result = []
    for (name,), items in group(rows, "agent").items():
        if len({r["block"] for r in items}) != 32 or len(items) != 32:
            raise ValueError("expected one row per task group")
        scenario = interval(items, lambda r: r["joint_successes"] / 3)
        world = interval(items, lambda r: r["successes"] / r["worlds"])
        consistent = interval(items, lambda r: int(r["joint_successes"] == 3))
        result.append(dict(agent=name, cohort=items[0]["cohort"], worlds=count(items, "worlds"),
                           evidence_access=100 * equal_groups(items, "access"),
                           citation=100 * equal_groups(items, "evidence"),
                           world_diagnosis=100 * equal_groups(items, "diagnoses"),
                           submitted_safe_delivery=100 * equal_groups(items, "qualified"),
                           world_success=world, pooled_success=count(items, "successes"),
                           scenario_diagnosis=percentage(count(items, "joint_diagnoses"), 96),
                           scenarios_passed=count(items, "joint_successes"),
                           scenario_success=scenario, all_three=consistent,
                           tokens=equal_groups(items, "tokens"), wall_s=equal_groups(items, "seconds")))
    return result


def failures(rows):
    """Make failure membership depend only on final recorded diagnosis and official outcome."""
    result = []
    for name, items in [(k[0], v) for k, v in group(rows, "agent").items()] + [("Pooled", rows)]:
        sums = {k: count(items, k) for k in (
            "worlds", "successes", "diagnoses", "missing", "wrong", "diagnosed_failures",
            "no_action", "overlap", "all_kinds", "ordered", "exact", "unsafe", "delivery",
            "budget", "redundant", "operate_n", "operate", "provision", "network_n",
            "reported", "overestimated")}
        bad = sums["worlds"] - sums["successes"]
        diagnosed = sums["diagnosed_failures"]
        if bad != sums["missing"] + sums["wrong"] + diagnosed:
            raise ValueError("failure totals do not reconcile")
        if diagnosed != sum(sums[k] for k in ("no_action", "unsafe", "delivery", "budget", "redundant")):
            raise ValueError("diagnosed failure subcategories do not reconcile")
        with_dx = sums["diagnoses"] - diagnosed
        result.append(dict(agent=name, **sums, failures=bad, success_with_diagnosis=with_dx,
                           success_without_diagnosis=sums["successes"] - with_dx,
                           post_diagnosis_pct=percentage(diagnosed, bad),
                           any_kind_pct=percentage(sums["overlap"], diagnosed),
                           ordered_pct=percentage(sums["ordered"], diagnosed),
                           exact_pct=percentage(sums["exact"], diagnosed)))
    return result


def adaptation(rows, bootstrap=False):
    # Panel-specific estimator. These groups were selected for diagnosis, not sampled
    # according to the eight-domain allocation used by the main evaluation.
    if bootstrap:
        import numpy as np
        rng = np.random.Generator(np.random.PCG64(642730))
        indices = rng.integers(10, size=(4000, 10))
    result = []
    for (name, k), items in group(rows, "agent", "k").items():
        items.sort(key=lambda r: int(r["block"]))
        if [int(r["block"]) for r in items] != list(range(1, 11)):
            raise ValueError("incomplete paired panel")
        counts = {v: count(items, v) for v in ("committed", "independent", "same_lock", "synchronous", "upper")}
        delta = [r["committed"] - r["independent"] for r in items]
        point = 100 * sum(delta) / 30
        row = dict(agent=name, k=k, scenarios=30, **counts, difference_pp=point)
        if bootstrap:
            samples = np.asarray(delta)[indices].sum(axis=1) * (100 / 30)
            row["difference_ci"] = np.percentile(samples, [2.5, 97.5]).tolist()
        result.append(row)
    return sorted(result, key=lambda r: (r["agent"], r["k"]))


def arms(rows):
    result = []
    for (panel, name, condition), items in group(rows, "panel", "agent", "condition").items():
        result.append(dict(panel=panel, agent=name, condition=condition, worlds=count(items, "worlds"),
                           world_diagnosis=100 * equal_groups(items, "dx"),
                           world_success=100 * equal_groups(items, "successes"),
                           pooled_success=percentage(count(items, "successes"), count(items, "worlds")),
                           successes=count(items, "successes"), scenarios=count(items, "scenarios"),
                           joint=count(items, "joint_successes"),
                           scenario_success=100 * equal_groups(items, "joint_successes", "scenarios")))
    return result


def harness(rows):
    return [dict(harness=k[0], scenarios=3 * len(v), successes=count(v, "joint_successes"),
                 scenario_success=interval(v, lambda r: r["joint_successes"] / 3))
            for k, v in group(rows, "harness").items()]


def horizons(rows):
    result = []
    for (tag,), items in group(rows, "subset").items():
        counts = [count(items, k) for k in ("s30", "s60", "s90")]
        result.append(dict(subset=tag, n=sum(counts), s30=counts[0], s60=counts[1], s90=counts[2],
                           pct30=percentage(counts[0], sum(counts)),
                           pct_under90=percentage(sum(counts[:2]), sum(counts))))
    return result


def compute(bootstrap=False, folder=DATA):
    rows = read("main", folder)
    if "diagnosed_failures" not in rows[0]:
        if bootstrap:
            raise ValueError("feedback intervals require an extended panel export")
        return dict(agents=main_table(rows))
    core = [r for r in rows if r["cohort"] == "main"]
    reuse = [r for r in read("reuse", folder) if r["panel"] != "transfer"]
    return dict(agents=main_table(rows), failures=failures(core),
                sensitivity=failures([r for r in rows if r["cohort"] != "supplement"])[-1],
                previews=horizons(read("previews", folder)), ablations=arms(read("ablation", folder)),
                session_count=dict(entries=count(reuse, "entries"), new=count(reuse, "new"),
                                   distinct=count(reuse, "entries") - count(reuse, "already_counted")),
                harness=harness(read("harness", folder)), feedback=adaptation(read("feedback", folder), bootstrap))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="write all panels to standard output")
    parser.add_argument("--feedback-ci", action="store_true", help="use NumPy to reproduce the paired feedback intervals")
    parser.add_argument("--data", type=Path, default=DATA, help="directory containing group tables")
    args = parser.parse_args()
    report = compute(args.feedback_ci, args.data)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        return
    print("Agent                   World diagnosis   World success   Scenarios resolved")
    for row in report["agents"]:
        if row["cohort"] != "sensitivity":
            print(f"{row['agent']:23} {row['world_diagnosis']:13.1f}% {row['world_success'][0]:14.1f}% "
                  f"{row['scenarios_passed']:7}/96 ({row['scenario_success'][0]:.1f}%)")
    if "failures" not in report:
        return
    f = report["failures"][-1]
    print(f"\nOf {f['failures']:,} failed runs, {f['diagnosed_failures']} had a correct recorded diagnosis.")
    print(f"{f['overlap']} shared an action kind with the reference. {f['ordered']} covered its ordered levers.")
    print("\nSix attempts per world, at most. Counts refer to resolved scenarios out of 30.")
    for r in report["feedback"]:
        if r["k"] == 6:
            ci = r.get("difference_ci")
            extra = f" (95% CI {ci[0]:+.1f} to {ci[1]:+.1f} pp)" if ci else ""
            print(f"{r['agent']:19} feedback {r['committed']:2}    independent best {r['independent']:2}    "
                  f"gap {r['difference_pp']:+.1f} pp{extra}")


if __name__ == "__main__":
    main()
