# Reproducing INFinit scores

Run these commands from the repository root with Python 3.9 or later. The public comparison uses the standard library and makes no model requests.

```sh
python3 paper/reproduce.py
python3 paper/reproduce.py --json
python3 -m unittest discover -s tests -p 'test_paper.py' -v
```

The first command rebuilds the world and scenario scores from [task-group counts](data/main.csv). The second also reports 95% confidence intervals, cross-seed consistency, diagnosis, citations, service, token use and elapsed time. The tests compare those calculations against the [published leaderboard](../docs/leaderboard.json). The leaderboard is never an input to the calculation.

## What the numbers mean

A **world** gives the agent one shift in a simulated cluster. A **scenario** includes two or four parallel worlds with the same brief. The agent starts each world without access to its siblings. One **task group** contains three scenarios with different workloads. Every domain contributes four groups.

A run can succeed with an incorrect diagnosis. It can also fail with a correct diagnosis. The diagnosis is checked at handover. Evidence must come from a reply the agent received before its first accepted intervention. A query and an intervention in the same tool call do not establish prior evidence. Accepted actions, delivery, safety, budget and redundant reservations are checked separately. [Outcome and action definitions](metrics.py) can also be used on other graded plans.

| Column | Quantity in one agent × task group |
| --- | --- |
| `domain`, `block` | Domain and anonymous block identifier. The block is the unit resampled for uncertainty. |
| `agent`, `cohort` | Eight agents in the paper comparison and one additional leaderboard entry. |
| `worlds` | Six or twelve runs across three scenarios. |
| `access` | Runs with an earlier observation that differs in a sibling world. This includes sources such as simulations and job records. |
| `evidence` | Runs citing a verified differing reading from an eligible reply. |
| `diagnoses` | Runs with an accepted diagnosis matching the assigned cause exactly. |
| `qualified`, `successes` | Accepted handovers that meet safety and delivery, then the subset also passing the resource checks. |
| `joint_diagnoses`, `joint_successes` | Scenarios where all worlds meet the corresponding criterion. |
| `tokens`, `seconds` | Sums of input and output tokens, and sums of elapsed wall-clock seconds. |

**World Success Rate** gives each scenario equal weight. For example, resolving both worlds in one scenario and one of four in another yields (100% + 25%) / 2 = 62.5%. Pooling those six runs would give 50%. **Scenario Success Rate** in this example is 1/2, because only the first scenario was resolved in every world.

Every scenario in a given group has the same number of worlds. Group totals therefore preserve the scenario-weighted mean. The program draws four entire groups with replacement within each domain, reusing the same 4,000 draws for all agents. It uses Python's random number generator with seed 130663. The interval endpoints are the sorted values at zero-based indices 100 and 3900.

## Studying decisions

[metrics.py](metrics.py) implements three checks on standardized records.

- `Outcome.classify` partitions failures by recorded diagnosis first. Correctly diagnosed failures are split by missing actions, safety, delivery, budget and redundant reservations in that order. The first failed check is a counting convention. Several constraints can fail together.
- `compare_actions` distinguishes any shared action kind from ordered coverage of the reference sites and resource classes. An exact match here applies to this sequence alone. It does not compare numerical values, timing or effectiveness.
- `evaluate_attempts` implements three policies for multiple attempts. The feedback policy retains the first plan in each world meeting the public settlement checks, or the last plan if none qualifies. An independent best-of-K comparison can select a different attempt in every world. A synchronized comparison requires all worlds to pass at the same attempt index. The tests include a case where the latter two policies disagree.

The public export supports aggregate replication. It omits task prompts, seeds, action traces and hidden state. The [three public samples](../README.md#run-in-a-fresh-checkout) exercise the simulator and replay code on separate workloads. Researchers with a separate extended group export can pass its folder using `--data`. The optional `--feedback-ci` uses NumPy for the paired resampling of the ten-group feedback panel.
