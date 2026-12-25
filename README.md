# AIFactoryEnv · Open edition

[Interactive simulator](https://happypmn.github.io/AIFactoryEnv-Open/) · [中文指南](README.zh.md) · [Methods](METHODS.md)

Explore a two-site AI infrastructure simulator. One site serves a burst of requests while both sites run deadline-bound training jobs and share a network and a storage backend. Change the fleet, replay the same demand, and see where delivery stops improving.

The public edition ships the simulation engine, observation and intervention interfaces, a synthetic workload generator, and **three teaching exercises**. The complete question bank, protected traces, private evaluation records and credentials are excluded. These exercises do not reproduce leaderboard scores.

## Run in a fresh checkout

Python 3.9+ with the standard library is sufficient for the samples. Python 3.11 is recommended for the broader SQL workbench. No package installation, data download, GPU or account is needed for offline runs.

```sh
git clone https://github.com/HAPPYPMN/AIFactoryEnv-Open.git
cd AIFactoryEnv-Open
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

The interactive site uses exported Python runs. Change the rack count at site A, then compare on-time delivery and energy at five fleet sizes. Site B stays at 24 hosts. Use the CLI to recompute a configuration, or `python3 build_grid.py` to regenerate the full grid. See [the reproduction notes](METHODS.md) for units, scoring, simulation boundaries and extension points.

The optional thermal backend retains its [third-party license](aifactory_env/backends/LICENSE) and requires NumPy when enabled. It is off in the samples. This publication does not grant additional rights to other code or data.
