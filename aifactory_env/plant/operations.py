"""Business demand, front-door retries, and fulfilment. No task, client or scorer dependency."""
import math,heapq
from collections import Counter
from dataclasses import dataclass,asdict
from .engine import Factory
from .config import Config, draw

@dataclass(frozen=True)
class Contract:
    client:str
    home:str
    deadline_s:int
    retry_s:int=15
    def __post_init__(self):
        if not self.client or self.home not in ('A','B') or type(self.deadline_s)is not int or type(self.retry_s)is not int or not 0<=self.retry_s<self.deadline_s:
            raise ValueError('invalid service contract')

@dataclass(frozen=True)
class Policy:
    diverted_bp:int=0
    max_miss:float=1.
    def __post_init__(self):
        if type(self.diverted_bp)is not int or not 0<=self.diverted_bp<=10000 or type(self.max_miss)not in (int,float)or not 0<=self.max_miss<=1:
            raise ValueError('invalid routing rule')

class Operations(Factory):
    """Assignment precedes consumption. Only failed admissions, never in-flight work, are retried."""
    action_help={'routing':'site is the home pool. diverted_bp integer 0..10000, max_miss 0..1 protects peer, duration 30..900 in multiples of 30. Changes at the next dispatch boundary.'}
    def __init__(self,tape,contracts,policy=Policy(),outages=(),config=Config()):
        if config.dt!=1 or not config.peer:raise ValueError('operations currently requires two pools and one second ticks')
        super().__init__(tape,config)
        self.contracts={c.home:c for c in contracts}
        if set(self.contracts)!=set(self.pools) or len(contracts)!=2 or len({c.client for c in contracts})!=2:raise ValueError('one distinct tenant per origin')
        if any(k not in self.pools or not 0<=a<b for k,a,b in outages):raise ValueError('bad ingress window')
        self.outages=outages
        self.baseline=policy
        self.overrides={}
        self.scheduled={}
        self.signal={k:None for k in self.pools}
        self.window={k:Counter()for k in self.pools}
        self.open={}
        self.inflight={}
        self.timers=[]
        self.retries=[]
        self.admitted=Counter()
        self.outstanding=Counter()
        self.retry_wait=Counter()

    def schedule(self,site,kind,**params):
        if kind!='routing':return super().schedule(site,kind,**params)
        if site not in self.pools or set(params)!={'duration','diverted_bp','max_miss'}:raise ValueError('routing parameters')
        cfg=Policy(params['diverted_bp'],params['max_miss'])
        duration=params['duration']
        if type(duration)is not int or duration%30 or not 30<=duration<=900:raise ValueError('routing duration')
        at=math.ceil(self.t/30)*30
        if (at,site)in self.scheduled or self.overrides.get(site,(0,None))[0]>at:raise ValueError('overlapping route policy')
        self.scheduled[at,site]=(at+duration,cfg)
        return dict(accepted=True,kind=kind,site=site,effective=at,expires=at+duration)

    def controller(self,t):
        for k in self.pools:
            counts=self.window[k]
            n=counts['success']+counts['timeout']+counts['rejected']
            if n:self.signal[k]=(t,(n-counts['success'])/n)
            self.window[k].clear()
            if k in self.overrides and self.overrides[k][0]<=t:
                del self.overrides[k]
                self.changes.append([k,'expired',t])
            if (t,k) in self.scheduled:
                self.overrides[k]=self.scheduled.pop((t,k))
                until,rule=self.overrides[k]
                self.changes.append([k,'routing',dict(**asdict(rule),until=until)])
        self.sample={k:dict(at=t,observed_terminals=self.recent[k],last_valid=self.signal[k])for k in self.pools}

    def settle(self,uid,n,outcome):
        obj=self.open[uid];k=obj['home']
        if not 0<n<=obj['left']:raise RuntimeError('duplicate service resolution')
        obj['left']-=n
        self.outstanding[k]-=n
        self.counts[k][outcome]+=n
        self.window[k][outcome]+=n
        self.log.append([outcome,uid,k,n])
        if not obj['left']:del self.open[uid]

    def dispatch(self,t,incoming):
        result={k:[[],[]]for k in self.pools}
        queue=[]
        while self.retries and self.retries[0][0]<=t:
            _,r=heapq.heappop(self.retries)
            self.retry_wait[r[6]]-=r[7]
            if r[1] in self.open:queue.append((r,True))
        for stream in incoming:
            for r in stream:
                ms,uid,kind,x,y,blocks,k,n=r
                if uid in self.open or uid in self.inflight:raise ValueError('duplicate id')
                due=ms+1000*self.contracts[k].deadline_s
                self.open[uid]=dict(home=k,left=n,due=due)
                heapq.heappush(self.timers,(due,uid))
                self.outstanding[k]+=n
                self.counts[k]['offered']+=n
                self.log.append(['order',uid,k,n,ms,due,kind,x])
                queue.append((r,False))
        down={key for key,start,stop in self.outages if start<=t<stop}
        for r,retry in queue:
            ms,uid,kind,x,y,blocks,k,n=r
            c=self.contracts[k]
            dest=k
            a=self.counts[k]
            a['attempts']+=n
            if retry:a['retries']+=n
            if k in down:
                if c.retry_s and not retry and (t+c.retry_s)*1000<self.open[uid]['due']:
                    heapq.heappush(self.retries,(t+c.retry_s,r))
                    self.retry_wait[k]+=n
                    a['deferred']+=n
                    self.log.append(['deferred',uid,k,n,t+c.retry_s])
                    continue
                peer='B' if k=='A' else 'A'
                rule=self.overrides.get(k,(None,self.baseline))[1]
                protected=self.signal[peer] is not None and self.signal[peer][1]>rule.max_miss
                possible=draw(self.config.seed,k,uid,'route')%10000<rule.diverted_bp
                if not possible or protected or peer in down:
                    reason='protected' if protected and possible else 'unavailable'
                    a[reason]+=n
                    self.settle(uid,n,'rejected')
                    continue
                dest=peer
                a['diverted']+=n
            self.inflight[uid]=[k,dest,n]
            self.admitted[k]+=n
            a['routed']+=n
            result[dest][kind].append((r[:6],n))
            self.log.append(['route',uid,k,n,dest])
        return result

    def expire(self,through_ms):
        while self.timers and self.timers[0][0]<=through_ms:
            _,uid=heapq.heappop(self.timers)
            if uid in self.open:self.settle(uid,self.open[uid]['left'],'timeout')

    def complete(self,uid,k,n,refused=False):
        home,dest,left=self.inflight[uid]
        if dest!=k or n>left:raise RuntimeError('routing integrity')
        self.inflight[uid][2]-=n
        self.admitted[home]-=n
        if left==n:del self.inflight[uid]
        self.counts[home]['physical_refusal'if refused else 'physical_done']+=n
        if uid in self.open:self.settle(uid,n,'rejected'if refused else 'success')
        else:
            op='late_refusal' if refused else 'late'
            self.counts[home][op]+=n
            self.log.append([op,uid,home,n])
    def step(self):
        self.log=[];self.changes=[];self.sample=None
        self.counts={k:Counter()for k in self.pools}
        if self.t%30==0:
            self.recent={k:sum(c.values())for k,c in self.window.items()}
            self.controller(self.t)
        tick=super().step()
        self.expire(1000*self.t-1)
        for r in tick['rows']:
            for stream in r['traffic']:
                for uid,n,_ in stream['staging']['rejected']:self.complete(uid,r['site'],n,True)
                for uid,_,n,_ in stream['finishes']:self.complete(uid,r['site'],n)
        self.expire(1000*self.t)
        for k,c in self.counts.items():
            c.update(dict(pending=self.outstanding[k],inflight=self.admitted[k],in_backoff=self.retry_wait[k]))
        tick['business']=dict(contracts={k:asdict(c) for k,c in self.contracts.items()},
            reported=self.counts,orders=self.log,feedback=self.sample,changes=self.changes)
        return tick

    def probe_snapshot(self):
        # A paid diagnostic holds the current front-door status constant. It cannot see future incidents.
        twin=super().probe_snapshot()
        # The clock is the next tick. A change at t has not happened yet.
        twin.outages=[(key,self.t,self.t+300)for key,a,b in self.outages if a<self.t<=b]
        return twin
