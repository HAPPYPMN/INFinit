"""Optional, task-independent booking capacity and delivery clock for deferred active instruments."""
from dataclasses import dataclass,asdict
from .gateway import require

@dataclass(frozen=True)
class InstrumentService:
    channels:int=1
    delivery_s:int=0
    def __post_init__(self):
        if type(self.channels)is not int or self.channels<1 or type(self.delivery_s)is not int or self.delivery_s<0:
            raise ValueError('instrument service settings')

class CapacityService:
    """Mixin for DeferredInstruments. Never queries or modifies the physical branch."""
    def __init__(self,*args,service=None,**kwargs):
        if service is not None and not isinstance(service,InstrumentService):raise ValueError('service')
        self.service=service
        self.occupied=[]
        super().__init__(*args,**kwargs)

    def dispatch(self,q):
        if self.service is None:return super().dispatch(q)
        op=q['op'];now=self.world.t
        if op=='catalog':
            info=super().dispatch(q)
            if info.get('instruments'):
                info['turnaround'].update(service=asdict(self.service),timing=(
                    'Feed is ready in 5 s. Decode takes its window. Uplink begins on the next 30 s boundary including now if aligned. '
                    'Decode and uplink share channels, booked from submission through completion, plus delivery_s before collection.'),
                    scope=('A full service refuses an active test with instrument_busy. Only the call is consumed. '
                    'The delivery delay does not occupy a channel. Each experiment uses the sampled state and excludes new arrivals.'))
            return info
        active=op=='probe'and (q.get('kind')in ('uplink','decode')or (getattr(self,'concurrent_tests',False) and q.get('kind')=='concurrent'))
        if active:
            require(self.lens.probe and self.lens.access!='reader','forbidden')
            self.occupied=[t for t in self.occupied if t>now]
            require(len(self.occupied)<self.service.channels,'instrument_busy')
        out=super().dispatch(q)
        if active:
            ticket=out['ticket']
            start,done,report=self._instruments[ticket]
            assert start==now and done==out['available_time']
            self.occupied.append(done)
            ready=done+self.service.delivery_s
            self._instruments[ticket]=(start,ready,report)
            out.update(available_time=ready,completed_at=done)
        return out
