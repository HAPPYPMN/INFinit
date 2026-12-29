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

The [main results](docs/leaderboard.json) cover nine models, 32 task groups and 1,944 independently verified shifts. Three public samples use separate synthetic workloads. The ten-minute simulator on the website illustrates capacity changes. Each benchmark shift lasts 540 simulated seconds.

Each of eight domains contributes four task groups. The domains cover traffic and capacity, networking, storage, post-training, scheduling, model serving, power and cooling, and cross-layer diagnosis. Each group runs with three workload seeds. These 96 scenarios contain 216 parallel worlds. Within a scenario the same ticket and initial reports conceal different bottlenecks. We replay each trajectory and check its resource bill. Success requires meeting the service target, protecting other workloads and staying within quota. A reservation with no marginal benefit can also invalidate the shift.

| Field | Unit | Calculation |
| --- | --- | --- |
| `paired` | 96 scenarios | Every world in the scenario must pass. |
| `single` | 216 worlds | Average binary outcomes within each scenario, then weight all seeds and task groups equally. |
| `allThree` | 32 task groups | All worlds must pass under all three seeds. |
| `evidence`, `citation` | Percent of shifts, task-weighted | Did the agent receive distinguishing evidence before the first accepted change? Did it cite such evidence at handover? Only earlier response packets count. With no accepted change, the cutoff is handover. |
| `rootCause`, `safeService` | Percent of shifts, task-weighted | Score the submitted diagnosis and safe service delivery independently. Safe service excludes the final resource checks. |
| `tokens`, `outputTokensK`, `wallSeconds` | Mean per shift, task-weighted | Total reported tokens, output in thousands of tokens, and elapsed wall time. Wall time includes model inference and is distinct from the simulation clock. |

The three pass metrics report the mean and 95% confidence limits in percent, rounded to one decimal place. We use 4,000 bootstrap replicates, drawing four whole task groups with replacement within each domain and retaining all seeds and worlds. The reference row gives the highest score among seven blind policies for each metric. All seven failed every paired scenario. Missing bounds indicate that no interval is reported. The earlier public lookup rule uses telemetry and appears separately in `supplementary` for comparison. Neither reference enters the ranking.

Astra and Sol ran in Codex. The seven other models ran in Claude Code, including a local long-context deployment of Qwen4. Each model ran one session per world. Comparisons across clients measure the combined model and client. Rank differences alone do not establish statistical significance.
