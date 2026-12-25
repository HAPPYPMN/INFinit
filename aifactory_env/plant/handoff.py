"""Per-service receive region. Reservations cover the prompt, not generated KV or weights."""
from itertools import islice
from .flow import KV


def footprint(tokens):
    return ((tokens + 15) // 16) * 16 * KV


class Receiver:
    def __init__(self, gib, group_gib=None):
        if type(gib) is not int or gib < 1:
            raise ValueError('receive budget in GiB')
        if group_gib is not None and (type(group_gib) is not int or not 1 <= group_gib <= gib):
            raise ValueError('invalid transfer group limit')
        self.capacity = gib << 30
        self.group_limit = (group_gib or gib) << 30
        self.peer = None
        self.borrow_bp = 0
        self.used = self.receiving = self.credit = self.groups = 0

    def lanes(self, x):
        return self.group_limit // footprint(x)

    def offer(self, queue, live):
        # queue contains the partly transmitted prefix and all later unreserved work.
        self.new = []
        self.ceiling = self.capacity
        if self.peer is not None:
            self.ceiling = min(self.capacity + self.capacity * self.borrow_bp // 10000,
                               self.capacity + self.peer.capacity - self.peer.used)
        if live:
            for r, left in islice(queue.q, self.groups, None):
                n, _, uid, x = r[:4]
                charge = n * footprint(x)
                if self.used + charge > self.ceiling:
                    break
                assert left == x * KV * n
                self.new.append([uid, n, charge])
                self.used += charge
                self.receiving += charge
                self.groups += 1
                self.credit += left
        self.waiting = len(queue.q) - self.groups
        return self.credit

    def close(self, sent, arrivals, completions):
        offered = self.credit
        self.credit -= sent
        self.groups -= len(arrivals)
        started = sum(r[0] * footprint(r[3]) for r in arrivals)
        released = sum(r[0] * footprint(r[3]) for r in completions)
        self.used -= released
        self.receiving -= started
        assert 0 <= self.credit <= self.receiving <= self.used <= self.capacity + (self.peer.capacity if self.peer else 0)
        assert self.groups >= 0
        extra = {} if self.peer is None else dict(borrow_bp=self.borrow_bp, ceiling=self.ceiling)
        if getattr(self,'long_first',False):extra['long_first']=True
        return dict(**extra, capacity=self.capacity, used=self.used, receiving=self.receiving,
                    waiting_at_open=self.waiting, issued=self.new, available_payload=offered,
                    entered=started, released=released, left_payload=self.credit)


def install(world, gib, group_gib=None):
    if world.t != 0:
        raise ValueError('initialize before first dispatch')
    for pool in world.pools.values():
        for flow in pool.flows:
            if hasattr(flow, 'receiver'):
                raise ValueError('already configured')
            flow.receiver = Receiver(gib, group_gib)
    return world
