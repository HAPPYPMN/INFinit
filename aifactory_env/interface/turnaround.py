"""Deferred instrument readout, independent of task, client and plant code."""
from .gateway import require
from .session import Session
from .intake import IntakeSession

class DeferredInstruments:
    """A receipt is local to the session. Costs apply on sampling and on collection."""
    def __init__(self,*args,**kwargs):
        self._instruments={}
        self._sequence=0
        super().__init__(*args,**kwargs)

    def dispatch(self,q):
        op=q['op']
        if op=='collect':
            require(set(q)=={'op','ticket'} and type(q['ticket'])is str,'ticket')
            require(self.lens.probe and self.lens.access!='reader','forbidden')
            require(self.credits>=self.lens.price,'budget')
            self.credits-=self.lens.price
            ticket=q['ticket']
            require(ticket in self._instruments,'unknown_ticket')
            start,ready,answer=self._instruments[ticket]
            require(self.world.t>=ready,'not_ready')
            del self._instruments[ticket]
            return dict(ticket=ticket,sampled_at=start,available_time=ready,collected_at=self.world.t,result=answer)
        if op=='catalog':
            info=super().dispatch(q)
            if info['instruments']:
                info['operations'].append('collect')
                info['turnaround']=dict(usage='probe returns a session ticket. Use wait to advance the live clock. collect requires only ticket, once at or after available_time.',
                   fee='Analysis charged when sampling. Each collection attempt costs the base price and one call.',
                   timing='Feed is ready after 5 seconds. Decode waits its window. Uplink starts on the next 30 s boundary (now if aligned), then waits its window.',
                   scope='Independent tests freeze current conditions and exclude future arrivals. Concurrent tests each consume their analysis budget.')
            return info
        if op!='probe':return super().dispatch(q)
        t=self.world.t
        delay_budget=self.deadline
        result=super().dispatch(q)
        # A branch is conditional on the sample, irrespective of actions taken after it.
        ready=t+(delay_budget-self.deadline)
        if result.get('mode')=='active_branch':ready=max(ready,result['window'][1])
        self._sequence+=1
        ticket='sample-'+str(self._sequence)
        self._instruments[ticket]=(t,ready,result)
        return dict(ticket=ticket,sampled_at=t,available_time=ready)

class TimedSession(DeferredInstruments,Session):
    pass

class TimedIntakeSession(DeferredInstruments,IntakeSession):
    pass
