# INFinit

[English](https://happypmn.github.io/INFinit/) · [简体中文](https://happypmn.github.io/INFinit/?lang=zh) · [日本語](https://happypmn.github.io/INFinit/?lang=ja) · [Español](https://happypmn.github.io/INFinit/?lang=es) · [Français](https://happypmn.github.io/INFinit/?lang=fr)

**Can LLM Agents Manage AI Infrastructure?**<br>
A Simulation Environment and Benchmark for Closed-Loop Operations

[Interactive simulator](https://happypmn.github.io/INFinit/#sim) · [Leaderboard](https://happypmn.github.io/INFinit/#leaderboard) · [Public samples](https://happypmn.github.io/INFinit/#evaluate) · [Methods](METHODS.md) · [中文](README.zh.md)

[![Main cluster and neighboring cluster sharing networking and storage](docs/site-32.webp)](https://happypmn.github.io/INFinit/)

A growing inference queue can call for a routing change in one cluster and a bandwidth reservation in another. Even with the right diagnosis, the timing and duration of a reservation affect both inference and training. INFinit gives agents the same ticket in parallel worlds with different bottlenecks. We replay each shift with and without intervention to measure service gains, effects on other workloads and resource use.

The repository includes the simulator, observation and intervention interfaces, a synthetic workload generator and three public samples. The evaluation tickets and individual trajectories remain private.

## Run in a fresh checkout

Python 3.9+ with the standard library is sufficient for the samples. Python 3.11 is recommended for the broader SQL workbench. No package installation, data download, GPU or account is needed for offline runs.

```sh
git clone https://github.com/HAPPYPMN/INFinit.git
cd INFinit
python3 factory.py
```

The default command simulates five fleet sizes, selects the reference configuration, then independently replays the chosen fleet. Output includes the submitted value, the reference, pass status, inspected settings and a SHA-256 digest of the physical journal. The `reference` mode uses a deterministic solver. It makes no model requests.

| Command | What happens |
| --- | --- |
| `python3 factory.py --serve` | Open the local dashboard at http://127.0.0.1:8765/ |
| `python3 factory.py --case all` | Run the three offline references |
| `python3 factory.py --case audit` | Reconcile delayed delivery records against the event ledger |
| `python3 factory.py --case control` | Change the inference floor while protecting training deadlines |
| `python3 factory.py --simulate --hosts 48 --peak 11 --network 0.5 --storage 1` | Export a single 600-second replay as JSON |
| `python3 factory.py --verify` | Check release files against SHA256SUMS |
| `python3 -m unittest discover -s tests -v` | Run offline tests, including a loopback mock provider |

## Closed-loop evaluation

Nine models each completed 216 shifts across eight domains. Three workload seeds for each of 32 task groups define 96 scenarios, each with two or four parallel worlds. We independently replayed all 1,944 shifts.

| Rank | Model | Client | Paired pass · 95% CI | Single pass | All three seeds |
|---:|:---|:---|---:|---:|---:|
| 1 | GPT-6.3-Astra | Codex | 41.7% [30.2, 53.1] | 65.1% | 21.9% |
| 2 | GPT-6.2-Sol | Codex | 16.7% [8.3, 25.0] | 43.0% | 9.4% |
| 3 | Kimi K3.1 Pro | Claude Code | 15.6% [8.3, 22.9] | 26.8% | 6.2% |
| 4 | DeepSeek V4.1-1214 | Claude Code | 11.5% [4.2, 18.8] | 28.1% | 6.2% |
| 5 | Coze 2.2 Turbo | Claude Code | 9.4% [3.1, 15.6] | 23.2% | 6.2% |
| 6 | GLM 5.4 | Claude Code | 8.3% [2.1, 15.6] | 25.5% | 6.2% |
| 7 | DeepSeek V4.1-1017 | Claude Code | 7.3% [1.0, 13.5] | 21.1% | 6.2% |
| 7 | Qwen4-35B-A3B | Claude Code | 7.3% [1.0, 13.5] | 21.9% | 6.2% |
| 9 | Doubao Seed 2.1 Pro | Claude Code | 6.2% [0.0, 12.5] | 15.9% | 6.2% |
| — | Best blind policy (of 7) | — | 0.0% | 28.1% | 0.0% |

A **paired pass** requires success in every world of a scenario. Single pass averages the worlds within each scenario, then weights seeds and task groups equally. All three seeds requires a paired pass on all three workloads. Rank follows paired pass, with ties sharing a rank. The seven blind policies operate without telemetry.

GPT-6.3-Astra identified the root cause in 93.8% of shifts and passed 41.7% of paired scenarios. GPT-6.2-Sol led Kimi K3.1 Pro by 16.2 percentage points on individual worlds, yet the two models differed by just one paired pass (16 vs. 15 out of 96). Scores reflect both model and client. Qwen4 used a local deployment with extended context.

[Compare metrics](https://happypmn.github.io/INFinit/#leaderboard) · [Scoring and uncertainty](METHODS.md#leaderboard) · [Aggregate data](docs/leaderboard.json)

## Evaluate an API model

Use a trusted Chat Completions endpoint that supports native function calls. From a terminal run

```sh
python3 factory.py --serve --api
```

Follow the terminal prompts for the API base URL (including the version prefix), model ID and hidden key. The dashboard opens on the loopback interface. Confirm a run there to start model requests. The static website never receives credentials. Opening the local dashboard alone does not issue a model request.

For unattended runs, provide `OPENAI_MODEL`, `OPENAI_API_KEY` and optionally `OPENAI_BASE_URL` through the host environment. The default base is `https://api.openai.com/v1`. Use the base for the same provider as the key. Plain HTTP is accepted only on loopback. To call a provider immediately with one sample, run

```sh
python3 factory.py --api --case sizing --hosts 32 --peak 11 --network 1 --storage 1
```

Provider fees may apply. The sample client defaults to at most ten provider requests per case. Change this with `--turns`. A transport failure or an unfinished session exits without a score. The provider receives the public brief and tool replies. The client runs no model-authored code and gives the model no local file or network tools. The result includes request count, time and the total tokens reported by the endpoint, or null if unavailable. No raw model text or credentials are logged by this client.

## Scope and notices

The [interactive simulator](https://happypmn.github.io/INFinit/#sim) replays 180 Python runs with synthetic demand. Pin a baseline, then change the main cluster size, peak request rate or shared network and storage bandwidth. The adjacent cluster keeps 24 hosts. Scrub the chart to compare the same 30-second window across runs. The dashed line shows on-time completions for the pinned run. The totals below compare the full ten minutes.

The compute panel measures the share of installed hosts in service. The network and storage panels show shared bandwidth use. Use the CLI to recompute a configuration, or `python3 build_grid.py` to regenerate the full grid. See [the reproduction notes](METHODS.md) for units, scoring, simulation boundaries and extension points.

The optional thermal backend retains its [third-party license](aifactory_env/backends/LICENSE) and requires NumPy when enabled. It is off in the samples. This publication does not grant additional rights to other code or data.
