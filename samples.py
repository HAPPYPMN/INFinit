"""Three teaching exercises. The reference judge always runs on the host."""
from scenario import HOSTS, LINKS, PEAKS, STORES, scenario, summarize

DEFAULT = dict(hosts=32, peak=11, network=1.0, storage=1.0)
FLOORS = (12, 16, 20, 24, 28)
CASES = ("sizing", "audit", "control")


def validate(config):
    for name, allowed in zip(DEFAULT, (HOSTS, PEAKS, LINKS, STORES)):
        if type(config.get(name)) not in (int, float) or config[name] not in allowed:
            raise ValueError("Invalid setting: " + name)
        if name in ("hosts", "peak") and type(config[name]) is not int:
            raise ValueError("Expected an integer")
    if set(config) != set(DEFAULT):
        raise ValueError("Unknown setting")


def describe(case, config):
    validate(config)
    label = ("A has {hosts} hosts, B has 24. A's peak lot is {peak}. "
             "Shared network and storage multipliers are {network} and {storage}. ").format(**config)
    if case == "sizing":
        return label + (
            "Choose the smallest site A host count delivering at least 98% of the best A on-time "
            "count among safe configurations over 600 s. Safe means zero seconds over power limits, "
            "at least 99% of B's current on-time deliveries and at least as many on-time training jobs "
            "as the current configuration. Use inspect with a host count in [16,24,32,48,64] to "
            "simulate a candidate. Submit the chosen host count as value.")
    if case == "audit":
        return label + (
            "At t=150, reconcile site A's on-time deliveries settled in [0,120). Use inspect with "
            "value 0 to read the published 30-second ledger. Rows use right boundaries. "
            "Submit the total successful units as value.")
    if case == "control":
        return (
            "Fixed reference fleet A32/B24, default links, peak lot 11. At t=150 reserve a minimum "
            "number of inference hosts on A for 270 s with prefill share 0.46. Increase A's on-time "
            "deliveries by at least 5% over no change by t=600. Preserve B's deliveries and every "
            "previously on-time training job. Do not exceed power limits. Use inspect with value 0 "
            "for no change, or one of [12,16,20,24,28] for an isolated trial. Submit the chosen "
            "floor as value. A submitted change is replayed in a fresh world.")
    raise ValueError("Unknown sample")


def operate(floor):
    desk = scenario()
    if floor:
        _, receipt = desk.ask(dict(op="apply", kind="capacity", site="A",
                                    params=dict(floor=floor, prefill_share=.46, duration=270)))
        if not receipt.get("accepted"):
            raise RuntimeError("Valid control was refused")
    z = desk.settle()["audit"]
    return dict(A=z["by_site"]["A"], B=z["by_site"]["B"], jobs=z["on_time"],
                over_s=z["over_s"], physical=z["physical"])


def eligible(base, result):
    return (result["A"] * 100 >= base["A"] * 105 and result["B"] >= base["B"]
            and result["over_s"] == 0 and set(base["jobs"]) <= set(result["jobs"]))


def safe(base, row):
    return (row["over_s"] == 0 and row["B"] * 100 >= base["B"] * 99
            and row["jobs"] >= base["jobs"])


class Exercise:
    def __init__(self, case="sizing", config=None):
        self.case = case
        self.config = dict(DEFAULT if config is None or case == "control" else config)
        self.prompt = describe(case, self.config)
        self.cache = {}
        self.seen = []
        self.result = None

    def measure(self, value):
        if self.case == "audit":
            if value != 0:
                raise ValueError("Inspect value 0 for the ledger")
            s = scenario(**self.config)
            _, reply = s.ask(dict(op="read", view="delivery", where={"site": "A"},
                                  columns=["event_time", "success", "offered"], from_s=30, to_s=120))
            return {"rows": reply["rows"]}
        if self.case == "control":
            if value not in (0, *FLOORS):
                raise ValueError("Unknown trial floor")
            return operate(value)
        if value not in HOSTS:
            raise ValueError("Unknown host count")
        z = summarize(scenario(**dict(self.config, hosts=value)))
        return dict(hosts=value, A=z["success"]["A"], B=z["success"]["B"],
                    jobs=z["on_time"], over_s=z["over_s"], kwh=z["kwh"], physical=z["physical"])

    def lookup(self, value):
        if value not in self.cache:
            self.cache[value] = self.measure(value)
        return self.cache[value]

    def reference(self):
        if self.case == "audit":
            return sum(row["success"] for row in self.lookup(0)["rows"])
        if self.case == "control":
            return next(i for i in FLOORS if eligible(self.lookup(0), self.lookup(i)))
        base = self.lookup(self.config["hosts"])
        allowed = [i for i in HOSTS if safe(base, self.lookup(i))]
        best = max(self.lookup(i)["A"] for i in allowed)
        return min(i for i in allowed if self.lookup(i)["A"] * 100 >= best * 98)

    def submit(self, value):
        if self.case == "audit":
            s = scenario(**self.config)
            z = summarize(s)
            target = sum(t["business"]["reported"]["A"].get("success", 0)
                         for t in s.e._session.history[:120])
            if target != self.reference():
                raise RuntimeError("Published ledger failed reconciliation")
            row, passed = z, value == target
        elif self.case == "control":
            if value not in FLOORS:
                raise ValueError("Select a permitted floor")
            row = operate(value)
            if row != self.lookup(value):
                raise RuntimeError("Intervention replay mismatch")
            target, passed = self.reference(), eligible(self.lookup(0), row)
        else:
            if value not in HOSTS:
                raise ValueError("Select a permitted host count")
            row = self.measure(value)
            if row != self.lookup(value):
                raise RuntimeError("Fleet replay mismatch")
            target = self.reference()
            passed = value == target
        return dict(case=self.case, value=value, reference=target, passed=passed,
                    inspected=list(self.seen), physical=row["physical"])

    def call(self, op, value):
        if self.result is not None:
            raise ValueError("Closed exercise")
        if type(value) is not int:
            raise ValueError("An integer value is required")
        if op == "inspect":
            row = self.lookup(value)
            self.seen.append(value)
            return {k: v for k, v in row.items() if k != "physical"}
        if op == "submit":
            self.result = self.submit(value)
            return {"closed": True}
        raise ValueError("Expected inspect or submit")
