# INFinit methods and simulation guide

## How the cluster evolves

1. **Resources and topology.** Each synthetic rack holds eight hosts. Placement depends on available capacity, network ports and which power branch supplies the host. The main cluster (`A` in the API) has 16 to 64 hosts in the demo. Its neighbor (`B`) has 24. The clusters share network and storage capacity.
2. **State transitions.** The simulator updates the cluster state once per second. LLM inference moves through prefill, transfer and decode. Training competes for compute and communication capacity and periodically writes training checkpoints. Each cluster receives a share of the network and storage capacity before local work proceeds. Granted bandwidth can exceed useful throughput.
3. **Built-in controllers.** The scheduler manages host placement and adjusts capacity as demand changes. A higher host floor changes the target immediately, but new hosts can serve requests only after host warmup. Controllers also operate in the no-intervention baseline.
4. **Monitoring and control.** The monitoring interface returns observations subject to access approval, reporting windows and reporting delays. The control interface lets an agent intervene. Action delay measures the time from submission to the change taking effect. Reporting delay is the time before the resulting record becomes visible.

## Inputs and units

The generator in [store.py](store.py) constructs both streams directly from integer sequences. The synthetic seed is 7193. Context lengths cycle among 640, 2400 and 9216 tokens. Eight batches arrive per second per site. Baseline batches represent three simulated requests in the main cluster and two in the neighboring cluster. During seconds [90,270), the main cluster batch size changes to 5, 8, 11 or 16. Realized arrivals near a boundary can differ from nominal input rates. The horizon is 600 seconds.

The five host choices are 16, 24, 32, 48 and 64. Shared network and storage each use multipliers 0.25, 0.5 and 1.0 applied to 257.6 and 240.8 decimal GB/s respectively. Adding hosts alone does not expand shared capacity. The demo combines these four settings into 180 configurations at one fixed seed. These configurations illustrate resource contention. They do not estimate production performance or uncertainty.

[build_grid.py](build_grid.py) regenerates [grid.json](docs/grid.json). Each cluster vector holds incoming requests, on-time completions, unfinished requests at the end of the reporting window (including requests in service), and counts of live prefill, decode and training hosts. The first two are totals per 30-second reporting window. The plotted rates divide those totals by 30. Network and storage percentages divide both sites' granted bytes by the shared bandwidth available over that window. The figure shows installed capacity with eight hosts per rack. The allocation table reports live host counts at each window close. The compute percentage is the sum of the main cluster’s live prefill, decode and training hosts divided by its installed hosts. It does not measure utilization inside each GPU. Network and storage are shared across both sites. Hardware drawings and animated links illustrate the configuration. Only marked samples represent measured reporting windows. Each capacity change selects a full independent replay at the same point in simulated time. Pinning a baseline keeps the earlier trajectory for comparison, with totals reported as current minus baseline. The energy number is cumulative for both sites. The linked physical digest covers the event journal. The page also includes six fixed control runs including no change.

## Tool protocol

The sample agent may call `factory` with `{"op":"inspect","value":32}` or `{"op":"submit","value":48}`, using the integer specified by the task description. The sizing sample runs a fresh candidate for each distinct host count. The audit sample reads the published window records for value 0. The control sample uses 0 as its unchanged comparison and tests floors from 12 through 28 in increments of four. Each configuration is evaluated independently. The final submission closes the sample. Repeated reads can use a session-local cache.

Sizing uses integer comparisons for the 99% peer floor and the 98% efficiency threshold, preserves the baseline count of on-time jobs and permits no power violations. It replays the selected size before scoring. The audit sample counts requests completed on time during the specified window. Control uses the identities of completed jobs, retains all peer delivery, permits no power violations and requires at least 5% more on-time completions in the main cluster. The reference is the first passing floor in ascending order. Any passing floor earns credit.

## Extension points

Use the simulator directly for research beyond the three sample tools.

```python
from scenario import scenario, summarize

desk = scenario(hosts=32, peak=11, network=0.5, storage=1.0)
tag, reply = desk.ask({"op": "read", "view": "delivery", "where": {"site": "A"},
                       "from_s": 30, "to_s": 120})
print(tag, reply["rows"])
print(summarize(desk)["physical"])
```

The factory in [scenario.py](scenario.py) returns a workbench at t=150. It supports the catalog, published views, probes, waiting and authorized actions. Only `inspect` and `submit` are exposed by the teaching client. Extend the inventory and transition model in [plant](aifactory_env/plant), the observation layer in [interface](aifactory_env/interface) and sample scoring in [samples.py](samples.py). Leave Python assertions enabled. Compare each new scenario with its no-intervention baseline. Verify outcomes, resource conservation and deterministic replay before interpreting the results.

## Leaderboard

The [published comparison](docs/leaderboard.json) includes nine agents and 1,944 independently replayed runs. Each agent combines a model with an **agent harness**, which manages the context, tool calls and interaction loop. The two GPT models used Codex. The other seven used Claude Code, including a local BF16 deployment of Qwen4-35B-A3B with a 131,072-token serving limit. A difference between two agents can reflect either component.

The [replication code](paper/README.md) recomputes the main eight-agent comparison and the additional Coze 2.2 Turbo entry from anonymous task-group counts. Run `python3 paper/reproduce.py --json` for scores, uncertainty and costs.

### What counts as one run

Eight domains cover traffic and capacity, networking, storage, LLM post-training workloads, scheduling, model serving, power and cooling, and cross-layer diagnosis. Each domain contributes four task groups. Three workload seeds per task group yield **96 scenarios**. There are 84 scenarios with two parallel worlds and 12 with four, for **216 worlds** in total. Within a scenario the task description and initial summary are identical. The underlying cluster state can differ. Each agent runs once in each world.

A benchmark **episode** spans nine minutes of simulated time. Simulated time pauses while the model reasons. Wall-clock time includes inference. The public ten-minute simulation and the three public samples use separate synthetic workloads. They do not contribute to the leaderboard.

### Scoring and aggregation

Counterfactual replay compares the agent’s accepted actions with the no-intervention baseline from the same initial state and workload. A successful run meets the workload target and safety constraints, including the requirements for other workloads. The evaluator also checks resource use. The **resource quota** limits the **quota cost**, a weighted measure of resource usage. A reservation with no marginal benefit can invalidate a run even below the limit.

For a world metric, first average the world outcomes within a scenario, then average the 96 scenario means. A world in a four-world scenario therefore carries half the weight of one in a two-world scenario. The same weighting applies to means for tokens and wall-clock time.

| Metric | JSON field | Definition |
| --- | --- | --- |
| Scenario Success Rate | `paired` | Share of 96 scenarios in which every world succeeds. |
| World Success Rate | `single` | Success in each world, averaged within and then across scenarios. |
| Cross-seed consistency | `allThree` | Share of 32 task groups in which all worlds succeed under all three workload seeds. |
| World Diagnosis Accuracy | `rootCause` | Whether the submitted diagnosis identifies the performance bottleneck in that world, averaged as a world metric. |
| Scenario Diagnosis Accuracy | `scenarioDiagnosis` | Share of 96 scenarios in which every world has the correct diagnosis. `scenarioDiagnosisCount` gives the numerator. |
| Distinct observations | `evidence` | Whether the agent received an observation before its first accepted action that differed in another world in the same scenario. |
| Evidence Citation Rate | `citation` | Whether the submitted diagnosis cites at least one such reading whose value differs across worlds. The evaluator checks the cited value, row and field. |
| Safety and Delivery | `safeService` | Whether the agent submitted a handover that meets safety constraints and the workload target, before final resource checks. |
| Tokens and wall-clock time | `tokens`, `outputTokensK`, `wallSeconds` | Mean total tokens, mean output tokens in thousands and mean elapsed seconds per run. |

At handover, the evaluator compares the submitted cause with the reference label for that world by exact match. Missing or rejected handovers receive no diagnosis credit. The success check is independent of that label.

An agent sees only its own world. The evaluator checks the same queries in other worlds in the same scenario. A reading must come from a reply received before the first accepted action, or before submission if there was no accepted action. The evaluator checks citations at submission. **Key Table Access** asks whether the agent accessed the monitoring table that records the bottleneck. The published `evidence` field also covers other sources, including simulation previews, so it cannot measure Key Table Access directly.

For example, GPT-6.3-Astra with Codex achieved 93.8% World Diagnosis Accuracy and diagnosed every world correctly in 86 of 96 scenarios (89.6%). It succeeded in every world in 40 of 96 scenarios (41.7%). A correct diagnosis alone does not establish that the intervention had the right timing, duration, and scale.

### Uncertainty and references

The three ranking metrics give the mean and 95% confidence limits in percent to one decimal place. For each of 4,000 bootstrap replicates, we draw four task groups with replacement within each domain, keeping their seeds and worlds together. Ties share a rank. Rank differences alone do not establish statistical significance.

The reference row reports the highest score on each metric among seven blind policies that never query monitoring data. All seven had zero successful scenarios. Missing bounds indicate that no interval is reported. The separate public lookup rule in `supplementary` uses monitoring data. Neither reference enters the ranking.
