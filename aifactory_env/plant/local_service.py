"""Conditional service for one co-located replica. Times in ms, integer tokens.
The scheduler observes arrivals and current work. Completion length is a workload
condition consumed by the request, not a scheduling feature.
"""
from dataclasses import dataclass
from math import isfinite

def features(batch,context,inputs,prompts):
    return 1.,batch/64,context/32768,float(inputs>0),inputs/512,prompts/4

@dataclass(frozen=True)
class BatchProfile:
    weights:tuple
    endpoint_ms:float=0.
    depth:int=2
    def __post_init__(self):
        if len(self.weights)!=6 or self.weights[0]<=0 or any(not isfinite(x) or x<0 for x in self.weights):
            raise ValueError('time profile')
        if not isfinite(self.endpoint_ms) or self.endpoint_ms<0 or self.depth not in (1,2):
            raise ValueError('endpoint profile')

class Replica:
    """Submit arrivals in order, advance by completion events. No access to external clocks or labels."""
    def __init__(self,profile):
        self.profile=profile
        self.active={}
        self.ready=self.previous=0.
        self.steps=self.tokens=self.max_batch=0
        self.first={};self.done={}
    @property
    def opening(self):
        return self.previous if self.profile.depth==2 else self.ready
    def dispatch(self,at,incoming):
        if at<self.opening or (not self.active and not incoming):raise ValueError('time or work')
        for uid,x,y in incoming:
            if uid in self.active or uid in self.done or min(x,y)<1:raise ValueError('request')
            self.active[uid]=[x,y,0]
        # One decode slot per active sequence per round, including the
        # outstanding speculative slot while completion feedback is pending.
        batch=len(self.active);context=inputs=prompts=0
        for x,y,z in self.active.values():
            if z:context+=x+z-1
            else:inputs+=x;prompts+=1
        phi=features(batch,context,inputs,prompts)
        span=sum(x*y for x,y in zip(phi,self.profile.weights))
        start=max(at,self.ready)
        self.previous,self.ready=start,start+span
        self.steps+=1
        self.max_batch=max(self.max_batch,batch)
        self.tokens+=inputs+batch-prompts
        end=self.ready+self.profile.endpoint_ms
        exits=[]
        for uid,req in self.active.items():
            req[2]+=1
            if req[2]==1:self.first[uid]=end
            if req[2]==req[1]:
                self.done[uid]=end
                exits.append(uid)
        for uid in [i for i,(_,y,z) in self.active.items() if z>=y+self.profile.depth-1]:
            del self.active[uid]
        return dict(start_ms=start,end_ms=self.ready,requests=batch,inputs=inputs,finished=exits)

def serve(requests,profile):
    unit=Replica(profile)
    pos=0
    while unit.active or pos<len(requests):
        at=unit.opening
        if not unit.active:at=max(at,requests[pos][0])
        incoming=[]
        while pos<len(requests) and requests[pos][0]<=at:
            t,x,y=requests[pos]
            incoming.append((pos,x,y))
            pos+=1
        unit.dispatch(at,incoming)
    assert len(unit.done)==len(requests)
    return unit
