"""Time-varying queue rights and finite, restartable production jobs."""
from dataclasses import asdict,dataclass
from collections import Counter
from itertools import combinations
import math
from .allocation import Shares,Allocation,Claim
from .engine import Pool
from .config import fleet,Config
from .operations import Operations,Policy

@dataclass
class Work:
    request:Claim
    phase:str='waiting'
    since:int=0
    attempt:int=0
    done:int=0
    durable:int=0
    saving:int=0
    remaining:int=0
    restore:int=0
    finish:int=-1
    run_s:int=0
    reason:str='pending'
    def reset(self):
        self.done=self.durable
        self.saving=self.remaining=self.restore=self.run_s=0

class Managed(Pool):
    ledger_type=Shares
    def __init__(self,k,n,o,jobs,rule):
        super().__init__(k,n,o)
        self.ledger=self.ledger_type(fleet(k,n),o,rule)
        self.rule=rule
        self.lending=None
        self.jobs={}
        self.upcoming=sorted(jobs,key=lambda j:(j.release,j.uid),reverse=True)

    def mark(self,t,x,state,extra=None):
        x.phase=state
        x.since=t
        self.log.append([state,x.request.uid,x.attempt,extra])

    def advance_leases(self,t):
        for uid in list(self.ledger.leases):
            x=self.jobs[uid]
            if x.phase=='draining' and t>=x.since+30:
                self.ledger.free(x.request)
                self.mark(t,x,'waiting' if x.finish<0 else 'complete')
            elif x.phase=='running' and x.finish>=0:
                self.mark(t,x,'draining','finished')
            elif x.phase in ('allocated','loading','ready') and t==x.since+30:
                self.mark(t,x,{'allocated':'loading','loading':'ready','ready':'running'}[x.phase])
                if x.phase=='running' and x.durable:x.restore=x.request.image

    def victims(self,j,usage):
        # A nominal claimant can displace interruptible debt, even if a physical
        # placement exists but the pool-wide entitlement envelope is exhausted.
        if not self.rule.reclaim or usage[j.tenant]+j.size>self.rule.grants[j.tenant]:return ()
        candidates=[]
        for key,(job,_) in self.ledger.leases.items():
            if job.tenant==j.tenant or not job.interruptible or job.priority>=j.priority:continue
            if usage[job.tenant]>self.rule.grants[job.tenant] and self.jobs[key].phase!='draining':
                candidates.append(key)
        candidates.sort(key=lambda u:(self.jobs[u].request.priority,self.jobs[u].done-self.jobs[u].durable,u))
        for n in range(1,len(candidates)+1):
            for group in combinations(candidates,n):
                freed=sum(self.jobs[u].request.size for u in group)
                if sum(usage.values())-freed+j.size>sum(self.rule.grants.values()):continue
                if self.ledger.plan_group(j,group)[0]:return group
        return ()

    def dispatch_jobs(self,t):
        a=self.ledger
        usage=Counter()
        for j,_ in a.leases.values():usage[j.tenant]+=j.size
        queue=sorted((x for x in self.jobs.values()if x.phase=='waiting'),
                     key=lambda x:(-x.request.priority,x.request.due,x.request.release,x.request.uid))
        # Capacity under reclamation stays occupied through the full drain.
        blocked=any(self.jobs[k].phase=='draining' and self.jobs[k].finish<0 for k in a.leases)
        for x in queue:
            j=x.request
            if blocked:
                x.reason='reclaim_in_progress'
                continue
            need=usage[j.tenant]+j.size-self.rule.grants[j.tenant]
            devices=[]
            if need>(self.limit if j.interruptible else 0):reason='tenant_limit'
            elif sum(usage.values())+j.size>sum(self.rule.grants.values()):reason='shared_limit'
            else:devices,reason=a.plan_group(j)
            if devices:
                a.admit(j,devices)
                usage[j.tenant]+=j.size
                x.attempt+=1
                self.mark(t,x,'allocated',devices)
                x.reason=None
                continue
            x.reason=reason
            victims=self.victims(j,usage)
            for uid in victims:
                held=self.jobs[uid]
                self.mark(t,held,'draining',dict(by=j.uid,lost=held.done-held.durable,
                    cancelled_write=held.remaining,cancelled_read=held.restore))
                held.reset()
                blocked=True
        self.usage=dict(usage)

    def before_requests(self,t):
        pass

    def demand(self,t,arrivals):
        self.log=[]
        self.before_requests(t)
        while self.upcoming and self.upcoming[-1].release<=t:
            j=self.upcoming.pop()
            x=self.jobs[j.uid]=Work(j)
            self.mark(t,x,'waiting',asdict(j))
        if t%30==0:
            self.limit=self.lending[1] if self.lending else self.rule.lend
            self.advance_leases(t)
        row=super().demand(t,arrivals)
        if t%30==0:self.dispatch_jobs(t)
        a=self.ledger
        running=[]
        for uid,(j,devices) in a.leases.items():
            x=self.jobs[uid]
            if x.phase!='running' or x.finish>=0:continue
            hosts=[a.hosts[h]for h,_ in devices]
            wide=all(h['sku']=='wide' for h in hosts)
            paths=len(set(h['port']for h in hosts))
            # Bottleneck member step rate. A cross-domain collective pays extra
            # bytes on the same uplink as serving and the incumbent trainer.
            offer=(j.size*75_000_000)*(2 if paths>1 else 1) if j.ranks>1 else 0
            net=0 if x.restore or x.done==j.target else offer
            io=x.restore or x.remaining
            row['net'].append(net)
            row['io'].append(io)
            running.append([uid,100 if wide else 65,'read'if x.restore else 'write'if io else 'none'])
        row['batch']=dict(events=self.log,active=running,hosts=sum(v>0 for v in a.used.values()),
            occupied=sum(a.used.values()),usage=self.usage,grants=self.rule.grants,lend=self.limit)
        return row

    def serve(self,row,net,io):
        a=self.ledger
        a.extra_load.clear()
        b=row['batch']
        reads=writes=0
        util={}
        for i,(uid,speed,op) in enumerate(b['active']):
            x=self.jobs[uid]
            j=x.request
            grant=io[5+i]
            if op=='read':
                x.restore-=grant
                reads+=grant
                continue
            if op=='write':
                x.remaining-=grant
                writes+=grant
                if not x.remaining:
                    x.durable=x.saving
                    x.saving=0
                    if x.durable==j.target:
                        x.finish=row['end']
                        continue
            if x.done==j.target:continue
            offered=row['net'][4+i]
            step=min(j.target-x.done,speed*net[4+i]//offered if offered else speed)
            x.done+=step
            util[uid]=.2+.8*step/speed
            x.run_s+=1
            if not x.remaining and x.done>x.durable and (x.done==j.target or x.run_s%j.interval==0):
                x.saving=x.done
                x.remaining=j.image
        for uid,(j,devices) in a.leases.items():
            for h,_ in devices:a.extra_load[h]+=j.halves/16*util.get(uid,.2)
        b.update(read=reads,written=writes,states={u:[x.phase,x.attempt,x.done,x.durable,x.remaining,x.restore,x.finish,x.reason] for u,x in self.jobs.items()})
        return super().serve(row,net,io)

class Industrial(Operations):
    pool_type=Managed
    action_help={**Operations.action_help,'lending':'Maximum new borrowing per interruptible tenant in half-cards. limit integer 0..pool grant total, duration 30..900 s in 30s units. Existing leases continue.'}
    def __init__(self,tape,contracts,policy=Policy(),outages=(),config=Config(),jobs=(),rules=None):
        super().__init__(tape,contracts,policy,outages,config)
        self.rules=rules or {k:Allocation()for k in self.pools}
        if set(self.rules)!=set(self.pools) or len(set(j.uid for j in jobs))!=len(jobs):raise ValueError('pools or duplicate claim')
        if any(j.tenant not in self.rules[j.site].grants for j in jobs):raise ValueError('unknown tenant')
        self.pools={k:self.pool_type(k,p.n,config,[j for j in jobs if j.site==k],self.rules[k]) for k,p in self.pools.items()}
        self.changes_due={}

    def schedule(self,site,kind,**params):
        if kind!='lending':return super().schedule(site,kind,**params)
        if site not in self.pools or set(params)!={'duration','limit'} or any(type(v)is not int for v in params.values()):raise ValueError('lending parameters')
        d=params['duration'];limit=params['limit'];p=self.pools[site]
        if not 0<=limit<=sum(p.rule.grants.values()) or not 30<=d<=900 or d%30:raise ValueError('invalid entitlement')
        start=math.ceil(self.t/30)*30
        if (start,site) in self.changes_due or (p.lending and p.lending[0]>start):raise ValueError('overlapping change')
        self.changes_due[start,site]=(start+d,limit)
        return dict(accepted=True,kind=kind,site=site,effective=start,expires=start+d)

    def controller(self,t):
        super().controller(t)
        for k,p in self.pools.items():
            if p.lending and p.lending[0]==t:
                self.changes.append([k,'lending_expired',t])
                p.lending=None
            if (t,k) in self.changes_due:
                p.lending=self.changes_due.pop((t,k))
                self.changes.append([k,'lending',dict(until=p.lending[0],limit=p.lending[1])])

    def probe_snapshot(self):
        twin=super().probe_snapshot()
        for p in twin.pools.values():p.upcoming=[]
        return twin
