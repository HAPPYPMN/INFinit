"""Synthetic workload inputs. No traces, prior files, or keys required."""
from functools import lru_cache


def support():
    return {}, (32, 64, 144, 256, 380, 725)


@lru_cache(None)
def load(part):
    if part == "priors":
        return {s: support() for s in ("A", "B", "service")}
    if part != "synthetic":
        raise KeyError(part)
    arrivals = {}
    for side in ("A", "B"):
        rows = []
        for i in range(4800):
            tick = i // 8
            length = (640, 2400, 9216)[(i * 7 + tick) % 3]
            rows.append([tick * 1000 + (i % 8) * 100, i, int(length >= 8192), length, []])
        arrivals[side] = [side, rows]
    return arrivals
