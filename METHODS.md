# Reproducing the simulation

## What advances

1. **Inventory**. Each synthetic rack holds eight hosts. Hosts have resource slots, placement constraints, network ports and alternating power branches. Site A varies from 16 to 64 hosts. Site B keeps 24.
2. **Dynamics**. The engine advances in one-second ticks. Work passes through prefill, transport and decode while training competes for capacity, communication and checkpoint writes. Shared capacity is allocated across sites before local service. A grant need not equal useful payload.
3. **Controllers**. Placement, readiness, draining, load response, retries and training progress evolve across ticks. A host floor changes the target. The host still needs to become ready.
4. **Observation and action**. The workbench publishes versioned views and delayed evidence. An intervention re-enters the same world. Accounting checks the success count, power-limit time and on-time jobs independently. The sample runner only exposes the small data-only interface described below.

## Inputs and units

The generator in [store.py](store.py) constructs both streams directly from integer sequences. The synthetic seed is 7193. Context lengths cycle among 640, 2400 and 9216 tokens. Eight batches arrive per second per site. Baseline lot sizes are three on A and two on B. During seconds [90,270), the lot on A changes to 5, 8, 11 or 16. Realized arrivals near a boundary can differ from nominal input rates. The horizon is 600 seconds.

The five host choices are 16, 24, 32, 48 and 64. Shared network and storage each use multipliers 0.25, 0.5 and 1.0 applied to 257.6 and 240.8 decimal GB/s respectively. Adding hosts alone does not expand shared capacity. The 180 runs cross these four axes at a single seed. They demonstrate mechanisms and do not estimate production performance or uncertainty.

[build_grid.py](build_grid.py) regenerates [grid.json](docs/grid.json). Each site vector holds offered units, successful settlements, pending units at window close, and counts of live prefill, decode and training hosts. The first two are totals per 30-second window. The plotted rates divide those totals by 30. Network and storage percentages divide both sites' granted bytes by the shared budget over that window. The figure shows installed capacity with eight hosts per rack. The allocation table reports live host counts at each window close. The energy number is cumulative for both sites. The linked physical digest covers the event journal. The page also includes six fixed control runs including no change.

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
