"""Node availability, redundant transport and release-specific decode work.
The monitor is an independent consumer of hardware heartbeats, never of a client lens.
"""
from dataclasses import dataclass
from collections import Counter
import math
from .production import Production,ProductionPool,Release
from .flow import Stream,D_RATE

@dataclass(frozen=True)
class Down:
    site:str
    host:int
    since:int
    ms:int
    def __post_init__(self):
        if self.site not in ('A','B') or type(self.host)is not int or self.host<0:
            raise ValueError('node')
        if type(self.since)is not int or type(self.ms)is not int or self.since<0 or self.ms<=0:raise ValueError('outage')
    def active(self,t):return 0<=(t-self.since)*1000<self.ms

@dataclass(frozen=True)
class Fade:
    site:str
    since:int
    until:int
    residual_bp:int
    def __post_init__(self):
        if self.site not in ('A','B') or not all(type(x)is int for x in (self.since,self.until,self.residual_bp)):
            raise ValueError('path')
        if not 0<=self.since<self.until or not 0<=self.residual_bp<=10000:raise ValueError('path limits')

@dataclass(frozen=True)
class CapacityWindow:
    """Absolute shared capacity on [since, until). Operations uses one-second ticks."""
    resource:str
    since:int
    until:int
    bytes_s:int
    def __post_init__(self):
        if self.resource not in ('network','backend') or not all(type(v)is int for v in (self.since,self.until,self.bytes_s)):
            raise ValueError('shared resource')
        if not 0<=self.since<self.until or self.bytes_s<0:raise ValueError('shared capacity')

@dataclass(frozen=True)
class Runtime:
    site:str
    version:int
    units:int
    def __post_init__(self):
        if self.site not in ('A','B') or type(self.version)is not int or self.version<=0 or type(self.units)is not int or not 1<=self.units<=128:
            raise ValueError('revision')

class Watch:
    """A lost heartbeat is sampled every 10 s. Local fencing precedes monitor publication."""
    def __init__(self,ledger):
        self.order=tuple(ledger.order)
        self.last=set()
        self.held=set()
        self.misses=Counter()
        self.success=Counter()
        self.alarmed=set()

    def opening(self,pool,t,down):
        a=pool.ledger
        log=[]
        if t%30:a.settle(t)
        for h in sorted(down-self.last):
            self.held.add(h);self.success[h]=0
            if h in a.assigned:a.drain(h,t)
            log.append(['fenced',h])
        for h in sorted(self.last-down):log.append(['reachable',h])
        if not t%10:
            for h in sorted(self.held):
                if h in down:
                    self.misses[h]+=1
                    if self.misses[h]==2:
                        log.append(['alarm',h]);self.alarmed.add(h)
                else:
                    self.misses[h]=0
                    self.success[h]+=1
                    if self.success[h]==1:log.append(['checking',h])
                    if self.success[h]>=3:
                        self.held.remove(h)
                        self.alarmed.discard(h)
                        log.append(['eligible',h])
        self.last=down
        a.order=[h for h in self.order if h not in self.held]
        return dict(down=sorted(down),fenced=sorted(self.held),alarms=sorted(self.alarmed),events=log)

class Isolatable(Release):
    """Temporary routing constraint. Does not rewrite prior trial results or the artifact."""
    excluded=0
    def bind(self,uid,seed,n):
        if self.stage=='trial' and self.candidate==self.excluded:
            return self.stable,False
        if self.stable and self.stable==self.excluded:
            v,trial=super().bind(uid,seed,n)
            return (v,True) if trial else (0,False)
        return super().bind(uid,seed,n)

class IncidentPool(ProductionPool):
    def before_requests(self,t):
        # A hardware failure interrupts even nominally non-preemptible groups.
        for key,(j,devices) in self.ledger.leases.items():
            x=self.jobs[key]
            failed=[h for h,s in devices if h in self.watch.last]
            if not failed or x.phase=='draining' or x.finish>=0:continue
            self.mark(t,x,'draining',dict(hardware=failed,lost=x.done-x.durable,
                cancelled_write=x.remaining,cancelled_read=x.restore))
            x.reset()
    def demand(self,t,arrivals):
        row=super().demand(t,arrivals)
        nominal=row['local']
        spare=nominal//4
        primary=(nominal-spare)*self.residual//10000
        split=self.split
        # Each bundle stripes traffic at a configured ratio. Round the spare
        # path's charge down once per site tick and charge the rest to primary.
        cap=nominal
        if split<10000:cap=min(cap,primary*10000//(10000-split))
        if split:cap=min(cap,((spare+1)*10000-1)//split)
        row['local']=cap
        row['condition']=dict(nodes=self.node_log,nominal=nominal,primary=primary,spare=spare,split=split,
            excluded=self.release.excluded,runtime=self.bound_cost)
        return row
    def serve(self,row,net,io):
        z=row['condition'];spare=sum(net)*self.split//10000
        z.update(used_primary=sum(net)-spare,used_spare=spare)
        return super().serve(row,net,io)

class Reliability(Production):
    pool_type=IncidentPool
    action_help={**Production.action_help,
        'stripe':'Set share sent on the second lane. secondary_bp integer 0..10000. Pool-wide. Default 2500. Duration 30..900 s in 30s units, next dispatch boundary.',
        'quarantine':'Suspend new assignments to a positive known version, leaving existing work intact. version integer, duration 30..900 s in 30s units, next dispatch boundary. No change to promotion history.'}
    def __init__(self,*args,conditions=None,**kw):
        super().__init__(*args,**kw)
        cfg=conditions or {}
        if set(cfg)-{'unavailable','link','versions','shared','reserve'}:raise ValueError('unknown condition')
        self.reserve=None
        if 'reserve'in cfg:
            from .reservation import Reserve
            self.reserve=Reserve(cfg['reserve'])
            if self.reserve.terms:self.action_help={**self.action_help,'reserve':self.reserve.public()}
        self.shared=tuple(sorted((CapacityWindow(**v)for v in cfg.get('shared',())),key=lambda r:(r.resource,r.since)))
        if any(a.resource==b.resource and a.until>b.since for a,b in zip(self.shared,self.shared[1:])):
            raise ValueError('overlapping capacities')
        self.down=[Down(**v)for v in cfg.get('unavailable',[])]
        if any(d.host>=self.pools[d.site].n for d in self.down):
            raise ValueError('node outside configured inventory')
        self.links=[Fade(**v)for v in cfg.get('link',[])]
        versions=[Runtime(**v)for v in cfg.get('versions',[])]
        self.cost={(v.site,v.version):v.units for v in versions}
        if len(self.cost)!=len(versions):raise ValueError('version conflict')
        self.windows={}
        self.operating={}
        for k,p in self.pools.items():
            p.release=Isolatable(k,self.process)
            p.watch=Watch(p.ledger)
            p.split=2500;p.residual=10000
            for stream in p.flows:stream.decode_cost={}
    def schedule(self,site,kind,**params):
        if kind=='reserve':
            if site not in self.pools:raise ValueError('unknown pool')
            if self.reserve is None:raise ValueError('reserve disabled')
            return self.reserve.request(self.t,site,params)
        if kind not in ('stripe','quarantine'):return super().schedule(site,kind,**params)
        field='version' if kind=='quarantine' else 'secondary_bp'
        if site not in self.pools or set(params)!={field,'duration'} or not all(type(v)is int for v in params.values()):raise ValueError('action parameters')
        v=params[field];length=params['duration']
        if length%30 or not 30<=length<=900:raise ValueError('duration')
        if kind=='stripe':
            if not 0<=v<=10000:raise ValueError('invalid split')
        else:
            r=self.pools[site].release
            if v<=0 or v not in (r.candidate,r.stable):raise ValueError('unavailable version')
        at=math.ceil(self.t/30)*30
        if (at,site,kind)in self.windows or self.operating.get((site,kind),(-1,0))[0]>at:raise ValueError('overlap')
        self.windows[at,site,kind]=(at+length,v)
        return dict(accepted=True,site=site,kind=kind,effective=at,expires=at+length)
    def controller(self,t):
        super().controller(t)
        if self.reserve is not None:self.changes.extend(self.reserve.changes(t))
        for k,p in self.pools.items():
            for kind in ('stripe','quarantine'):
                if self.operating.get((k,kind),(-1,0))[0]==t:
                    del self.operating[k,kind]
                    self.changes.append([k,kind+'_expired',t])
                if (t,k,kind)in self.windows:
                    stop,value=self.operating[k,kind]=self.windows.pop((t,k,kind))
                    self.changes.append([k,kind,dict(until=stop,value=value)])
            p.split=self.operating.get((k,'stripe'),(None,2500))[1]
            p.release.excluded=self.operating.get((k,'quarantine'),(None,0))[1]
    def dispatch(self,t,incoming):
        for k,p in self.pools.items():
            down={e.host for e in self.down if e.site==k and e.active(t)}
            p.node_log=p.watch.opening(p,t,down)
            p.residual=min((e.residual_bp for e in self.links if e.site==k and e.since<=t<e.until),default=10000)
            p.bound_cost=[]
        dispatch=super().dispatch(t,incoming)
        versions={u:(k,v)for u,k,d,v,_,_ in self.bound}
        for k,streams in dispatch.items():
            p=self.pools[k]
            for i,stream in enumerate(streams):
                for request,n in stream:
                    uid=request[1]
                    factor=self.cost.get(versions[uid],1)
                    if factor>1:
                        p.flows[i].decode_cost[uid]=factor
                        p.bound_cost.append([uid,factor])
        return dispatch
    def shared_capacity(self,t,network,backend):
        for event in self.shared:
            if event.since<=t<event.until:
                if event.resource=='network':network=event.bytes_s
                else:backend=event.bytes_s
        if self.reserve is None:return network,backend
        return network+self.reserve.extra(t,'network'),backend+self.reserve.extra(t,'backend')

    def probe_snapshot(self):
        # Freeze conditions actually seen by the last physical close. Never carry
        # future repair dates, new outages, arrival tapes or unreleased builds.
        twin=super().probe_snapshot()
        twin.shared=tuple(CapacityWindow(e.resource,self.t,self.t+300,e.bytes_s)for e in self.shared
                          if e.since<self.t<=e.until)
        twin.links=[Fade(k,self.t,self.t+300,p.residual)for k,p in self.pools.items()]
        twin.down=[Down(k,h,self.t,300000)for k,p in self.pools.items()for h in p.watch.last]
        twin.cost={key:v for key,v in self.cost.items()if key[1]<=self.pools[key[0]].release.seen}
        return twin

    def benchmark(self,site,version,window,service):
        """Isolated paired replay on the current decode group with fixed test inputs."""
        p=self.pools[site];r=p.release
        if type(version)is not int or version<=0 or not (version==r.stable or version==r.candidate and r.stage in ('trial','settle')):
            raise ValueError('version is not loaded')
        if type(service)is not int or service not in (0,1):raise ValueError('service')
        speed=p.ledger.speed('d'+str(service))
        if not speed:raise ValueError('no live decode group')
        cap=speed*D_RATE//100
        def repeat(factor):
            # Independent warm test, one prompt per cohort. No intake from the future.
            probe=Stream(0,None,'unbounded')
            probe.decode_cost={i:factor for i in range(256)}
            batch=[((0,i,service,8,2049,()),1) for i in range(256)]
            n=0
            for i in range(window):
                stats=probe.admit(batch if not i else [])
                row=probe.advance(i+1,[0,1<<30,1<<34,cap,0],stats)
                n+=row['completed']
            return n
        return dict(mode='isolated_replay',seconds=window,version=version,service=service,
            reference_completed=repeat(1),version_completed=repeat(self.cost.get((site,version),1)),
            scope='256 equal 2049-token outputs on current group, ideal ingress and transport, no future work')
