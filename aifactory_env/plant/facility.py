"""Alternative admission envelope for the existing synthetic AC model."""
from math import ceil
from .allocation import Shares
from .incident import IncidentPool, Reliability


class EnvelopeLedger(Shares):
    def __init__(self, hosts, opt, policy):
        if (8 * 55 + 300) / opt.efficiency > 800:
            raise ValueError('idle allowance insufficient for efficiency')
        self.increment = ceil((8 * 605 + 320) / opt.efficiency)
        super().__init__(hosts, opt, policy)

    def whole_reservation(self, role):
        return self.increment

    def premium(self, job):
        parts = 16 if self.policy.exclusive else job.halves
        return (self.increment * parts + 15) // 16


class EnvelopePool(IncidentPool):
    ledger_type = EnvelopeLedger

    def serve(self, row, net, io):
        super().serve(row, net, io)
        ledger = self.ledger
        row['reservation_w'] = [3200 + ledger.usage[i, j] + ledger.background(i, j)
                                for i, j, *_ in row['meters']]
        return row


class Conservative(Reliability):
    pool_type = EnvelopePool
