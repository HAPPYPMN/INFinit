"""Reproduce all static homepage replays, one isolated simulation at a time."""
import itertools
import json
from pathlib import Path
from samples import FLOORS, operate, eligible
from scenario import HOSTS, PEAKS, LINKS, STORES, scenario, summarize


def build():
    rows = []
    for hosts, peak, network, storage in itertools.product(HOSTS, PEAKS, LINKS, STORES):
        result = summarize(scenario(hosts, peak, network, storage))
        rows.append(dict(hosts=hosts, peak=peak, network=network, storage=storage, **result))
    base = operate(0)
    trials = []
    for floor in (0, *FLOORS):
        row = operate(floor)
        trials.append(dict(floor=floor, safe=eligible(base, row), **row))
    return {"control": trials, "hosts": HOSTS, "peak": PEAKS, "network": LINKS, "storage": STORES, "runs": rows}


if __name__ == "__main__":
    dest = Path(__file__).parent / "docs" / "grid.json"
    data = json.dumps(build(), separators=(",", ":"), allow_nan=False)
    dest.write_text(data + "\n", encoding="utf-8")
    print("Verified and exported", len(json.loads(data)["runs"]), "replays.")
