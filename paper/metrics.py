"""Reusable outcome definitions on sanitized, already-graded records.

A judge supplies safety, delivery, budget and redundancy booleans. Only the
accepted actions and accepted handover are relevant to these definitions.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Outcome:
    submitted: bool
    safe: bool
    delivery: bool
    budget: bool
    nonredundant: bool
    cause: str = ""

    @property
    def public_gate(self):
        return self.submitted and self.safe and self.delivery and self.budget

    @property
    def success(self):
        return self.public_gate and self.nonredundant

    def diagnosed(self, expected):
        if not expected:
            raise ValueError("missing reference diagnosis")
        return self.submitted and self.cause == expected

    def classify(self, expected, accepted):
        """Mutually exclusive descriptive partition. Each failure enters its first matching bin."""
        if self.success:
            return "success"
        if not self.submitted or not self.cause:
            return "missing"
        if not self.diagnosed(expected):
            return "wrong"
        if not accepted:
            return "no_action"
        if not self.safe:
            return "unsafe"
        if not self.delivery:
            return "delivery"
        if not self.budget:
            return "budget"
        return "redundant"


def lever(action):
    """Capture the site, action kind and plane, ignoring dose, start time and duration."""
    kind = action["kind"]
    params = action.get("params", {})
    if kind == "reserve":
        kind += "." + params["resource"]
    elif kind == "stripe":
        kind += ".network" if "secondary_bp" in params else ".storage"
    return action["site"], kind


def compare_actions(accepted, reference):
    """Similarity to one verified reference is descriptive. Other effective plans may exist."""
    if not reference:
        raise ValueError("a reference action is required")
    actual = [lever(a) for a in accepted]
    required = [lever(a) for a in reference]
    kinds = {a["kind"] for a in accepted}
    expected = {a["kind"] for a in reference}
    sequence = iter(actual)
    return dict(overlap=bool(kinds & expected), all_kinds=expected <= kinds,
                ordered=all(x in sequence for x in required), exact=actual == required)


def evaluate_attempts(histories, k, mode):
    """Return one scenario outcome. Each list contains one world's chronological attempts.

    For 'commit' the list can end as soon as a plan clears the public gate.
    For 'independent', all k attempts must be supplied for each world.
    """
    if k < 1 or len(histories) < 2 or mode not in ("commit", "independent", "synchronous"):
        raise ValueError("expected paired worlds, a positive budget and a known mode")
    resolved = []
    for history in histories:
        if not history:
            raise ValueError("missing world")
        prefix = history[:k]
        if mode == "commit":
            chosen = next((r for r in prefix if r.public_gate), None)
            if chosen is None and len(prefix) != k:
                raise ValueError("incomplete history without a public stop")
            resolved.append((chosen or prefix[-1]).success)
        else:
            if len(prefix) != k:
                raise ValueError("incomplete independent attempts")
            resolved.append(any(t.success for t in prefix))
    if mode == "synchronous":
        return any(all(world[i].success for world in histories) for i in range(k))
    return all(resolved)
