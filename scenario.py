"""A pair of synthetic sites with shared transport and storage."""
from workbench.interaction import Study


def scenario(hosts=32, peak=11, network=1.0, storage=1.0, seed=7193):
    case = dict(
        world=dict(industry={}, guard=True, cohorts=[], options=dict(
            seed=seed, length_mode="replay", hosts_a=hosts, hosts_b=24,
            bandwidth=network, storage=storage)),
        start=150, stop=600, actions=["capacity", "routing", "stripe"], site="A",
        observation={}, replica=0, deadline=None, fields="delivered",
        directory=dict(assignments=dict(A=[[0, 1]], B=[[0, 0]]), namespace="workshop"),
        load=dict(seed=seed, block="synthetic", base=3, peak=peak, begin=90, end=270,
                  code=2, scale_bp=10000, shift_A=0, shift_B=0))
    unit = dict(case=case, role="operator",
                config=dict(revision_seed=seed, change_s=120, missing_bp=0))
    return Study(dict(case, federation=dict(home="zone-01", cells={"zone-01": unit})))


HOSTS = (16, 24, 32, 48, 64)
PEAKS = (5, 8, 11, 16)
LINKS = (0.25, 0.5, 1.0)
STORES = (0.25, 0.5, 1.0)


def summarize(desk):
    if not __debug__:
        raise RuntimeError("Accounting checks require Python without -O")
    audit = desk.settle()["audit"]
    history = desk.e._session.history
    windows = []
    for end in range(30, 601, 30):
        ticks = history[end - 30:end]
        item = {"end": end}
        for site, last in zip("AB", ticks[-1]["rows"]):
            rows = [t["business"]["reported"][site] for t in ticks]
            p0, d0, p1, d1, train = last["live"]
            item[site] = [sum(r.get(k, 0) for r in rows) for k in ("offered", "success")]
            item[site] += [rows[-1].get("pending", 0), p0+p1, d0+d1, train]
        for name, field, budget in (("network", "grant", "network_budget"),
                                    ("storage", "flush", "backend_budget")):
            used = sum(sum(r[field]) for t in ticks for r in t["rows"])
            item[name] = round(100 * used / sum(t[budget] for t in ticks), 2)
        windows.append(item)
    for site in "AB":
        assert sum(w[site][1] for w in windows) == audit["by_site"][site]
    assert sum(audit["by_site"].values()) == audit["settled"]
    return dict(windows=windows, success=audit["by_site"], pending=audit["pending"],
                on_time=len(audit["on_time"]), kwh=round(audit["energy_kwh"], 3),
                over_s=audit["over_s"], physical=audit["physical"],
                net_gbs=history[0]["network_budget"]/1e9, store_gbs=history[0]["backend_budget"]/1e9)
