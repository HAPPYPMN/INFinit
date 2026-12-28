# INFinit methods and simulation guide

## What advances

1. **Inventory**. Each synthetic rack holds eight hosts. Hosts have resource slots, placement constraints, network ports and alternating power branches. The main cluster (A in the API) varies from 16 to 64 hosts. The neighboring cluster (B) keeps 24 hosts. Both handle inference and training.
2. **Dynamics**. The engine advances in one-second ticks. Work passes through prefill, transport and decode while training competes for capacity, communication and checkpoint writes. Shared capacity is allocated across sites before local service. A grant need not equal useful payload.
3. **Controllers**. Placement, readiness, draining, load response, retries and training progress evolve across ticks. A host floor changes the target. The host still needs to become ready.
4. **Observation and action**. The workbench publishes versioned views and delayed evidence. An intervention re-enters the same world. Accounting checks the success count, power-limit time and on-time jobs independently. The sample runner only exposes the small data-only interface described below.

## Inputs and units

The generator in [store.py](store.py) constructs both streams directly from integer sequences. The synthetic seed is 7193. Context lengths cycle among 640, 2400 and 9216 tokens. Eight batches arrive per second per site. Baseline batches represent three simulated requests in the main cluster and two in the neighboring cluster. During seconds [90,270), the main cluster batch size changes to 5, 8, 11 or 16. Realized arrivals near a boundary can differ from nominal input rates. The horizon is 600 seconds.

The five host choices are 16, 24, 32, 48 and 64. Shared network and storage each use multipliers 0.25, 0.5 and 1.0 applied to 257.6 and 240.8 decimal GB/s respectively. Adding hosts alone does not expand shared capacity. The 180 runs cross these four axes at a single seed. They demonstrate mechanisms and do not estimate production performance or uncertainty.

[build_grid.py](build_grid.py) regenerates [grid.json](docs/grid.json). Each cluster vector holds incoming requests, on-time completions, unfinished requests at window close, and counts of live prefill, decode and training hosts. The first two are totals per 30-second window. The plotted rates divide those totals by 30. Network and storage percentages divide both sites' granted bytes by the shared budget over that window. The figure shows installed capacity with eight hosts per rack. The allocation table reports live host counts at each window close. The compute percentage is the sum of the main cluster’s live prefill, decode and training hosts divided by its installed hosts. It does not measure utilization inside each GPU. Network and storage are shared across both sites. Hardware drawings and animated links illustrate the configuration. Only marked samples represent measured windows. Each capacity change selects a full independent replay at the same clock position. Pinning a baseline keeps the earlier trajectory for comparison, with totals reported as current minus baseline. The energy number is cumulative for both sites. The linked physical digest covers the event journal. The page also includes six fixed control runs including no change.

## Tool protocol

The model may call `factory` with `{"op":"inspect","value":32}` or `{"op":"submit","value":48}`, using the integer specified by its brief. The sizing sample runs a fresh candidate for each distinct host count. The audit sample reads the published window records for value 0. The control sample uses 0 as its unchanged comparison and tests floors from 12 through 28 in increments of four. Each trial starts in a separate world. The final submission closes the sample. Repeated reads can use a session-local cache.

Sizing uses integer comparisons for the 99% peer floor and the 98% efficiency threshold, preserves the baseline count of on-time jobs and permits no power violations. It replays the selected size before scoring. Audit checks success by settlement, not admission. Control uses the identities of completed jobs, retains all peer delivery, permits no power violations and requires at least 5% additional A delivery. The reference is the first passing floor in ascending order. Any passing floor earns credit.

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

The factory in [scenario.py](scenario.py) returns a workbench at t=150. It supports the catalog, published views, probes, waiting and authorized actions. Only `inspect` and `submit` are exposed by the teaching client. Extend the inventory and transition model in [plant](aifactory_env/plant), the observation layer in [interface](aifactory_env/interface) and sample scoring in [samples.py](samples.py). Leave Python assertions enabled. Test a new scenario against a no-change run, and verify settlement, conservation and replay before interpreting its outcomes.

## Leaderboard

The [published results](docs/leaderboard.json) summarize 1,296 model sessions on the held-out operating tasks. Three synthetic samples illustrate the environment independently. Running them does not reconstruct the evaluation or submit a score.

Each of eight domains contributes four tasks. They cover traffic and compute placement, networking, storage, post-training, scheduling, model serving, power and cooling, and cross-layer incident diagnosis. For each task and seed the same ticket has different underlying causes across two or four scenarios. Each starts independently. A session passes when the submitted plan reaches its target, respects protection and resource limits, and passes the cost checks. Each score was checked against an independent physical replay and resource bill.

| Field | Unit of analysis | Calculation |
| --- | --- | --- |
| `paired` | 96 task and seed combinations | Every scenario in the combination must pass. |
| `single` | 216 scenarios | Average the binary passes within each task and seed, then average the three seeds per task and the 32 tasks equally. |
| `allThree` | 32 tasks | All scenarios must pass for each of the three seeds. |

Entries contain the mean and lower and upper 95% confidence limits in percent, rounded to one decimal place. Counts are available for paired and all-three scores. The single-scenario metric weights each task equally, so it can differ from a raw count divided by 216. We use 4,000 bootstrap replicates, drawing four whole tasks with replacement within each domain and retaining all seeds and scenarios. Intervals describe task sampling uncertainty. Differences in ranks alone do not establish statistical significance.

Five models ran through Claude Code, each with one session per scenario. Astra used Codex in a subsequent run on the same cases. The results measure the model and its client together. The unranked lookup policy selects operations from observable tables without a language model.
