"""Operational extensions to the common fleet. All times are simulated seconds."""
from collections import Counter, deque
from dataclasses import dataclass,replace
from .plant.config import draw
from .plant.resources import maxmin

@dataclass(frozen=True)
class Operations:
    signal_lag: int = 30
    signal_ttl: int = 180
    loss_bp: int = 0
    image_mib: int = 4096
    startup: str = 'configured'
    handover_s: int = 90
    def __post_init__(self):
        if any(type(x)!=int or x<0 for k,x in vars(self).items() if k!='startup'):
            raise ValueError('operations units')
        if (self.signal_lag<30 or self.signal_ttl<self.signal_lag or self.loss_bp>10000 or
            self.handover_s<60 or self.handover_s%30 or self.startup not in ('configured','cohort','validation')):
            raise ValueError('operating policy')

# Conditional on observed eight-device records. Censored rows are not successes.
# Transfer assumption: use the bin upper edge as a minimum provisioning delay,
# merge first two bins into 60s to preserve the existing staging clock.
COHORT = {'cohort':(2527,2882,4324,4913,4918), 'validation':(2963,3727,5061,5830,5885)}
def lead(a,lease):
    method=a.ops.startup
    if method=='configured':return a.ready_s
    counts=COHORT[method]
    rank=draw(a.opt.seed,a.site,lease,'provision')%counts[-1]
    return next(s for s,n in zip((60,120,300,600,1200),counts) if rank<n)

def attach(w,config):
    policies=config.pop('sites',{})
    if set(policies)-w.pools.keys():raise ValueError('unknown operations site')
    w.action_help={**w.action_help,
        'sync':'period_s and duration, 30..900 in multiples of 30. Absolute cadence at multiples of period_s. Next dispatch boundary, no overlap.',
        'handover':'count integer standby hosts. One lot per site at a time. Checks then joins scheduling inventory, no immediate delivery.',
        'recall':'job string, attempt positive integer, hold_s 30..900 multiple 30. At next dispatch validate interruptible over-grant tenant and same live attempt. Drain at least 30s before release. Sponsor may resume after hold from last checkpoint.'}
    for k,p in w.pools.items():
        a=p.ledger
        p.ops=a.ops=Operations(**{**config,**policies.get(k,{})})
        if any(a.background_cpu[i]>h['cores'] for i,h in enumerate(a.hosts)):raise ValueError('background cores')
        if a.reserved>p.n-round(.85*p.n):raise ValueError('standby exceeds controller design margin')
        p.sync_window=None
        p.lot=None
        p.recalls={}
        p.inbox=[]
        p.sums=[[0.]*8 for _ in a.hosts]
        a.boots={}
        a.holds={}
        p.changes=[]
        p.decisions=[]
        p.commissioned=0
    w.industry=True

def schedule(w,site,kind,params):
    if site not in w.pools:raise ValueError('pool')
    p=w.pools[site]
    at=(w.t+29)//30*30
    result=dict(accepted=True,kind=kind,site=site,effective=at)
    if kind=='sync':
        if (set(params)!={'period_s','duration'} or p.sync_window or
            any(type(x)!=int or x%30 or not 30<=x<=900 for x in params.values())):
            raise ValueError('sync fields or existing window')
        result.update(period_s=params['period_s'],expires=at+params['duration'])
        p.sync_window=result.copy()
    elif kind=='handover':
        n=params.get('count')
        if set(params)!={'count'} or type(n)!=int or not 0<n<=p.ledger.reserved or p.lot:
            raise ValueError('invalid lot or insufficient standby')
        result.update(count=n,transfer_at=at+p.ops.handover_s)
        p.lot=result.copy()
    else:
        uid=params.get('job')
        h=params.get('hold_s')
        attempt=params.get('attempt')
        if (set(params)!={'job','attempt','hold_s'} or type(uid)!=str or not uid or
            type(attempt)!=int or attempt<1 or type(h)!=int or h%30 or not 30<=h<=900 or uid in p.recalls):
            raise ValueError('recall fields or duplicate')
        p.recalls[uid]=dict(result,**params)
    return result

def opening(w):
    t=w.t
    for k,p in w.pools.items():
        p.changes=[]
        p.decisions=[]
        a=p.ledger
        change=p.sync_window
        if change and t==change['effective']:
            p.o=replace(p.o,sync=change['period_s'])
            p.changes.append(['sync',p.o.sync])
        if change and t==change['expires']:
            p.o=replace(p.o,sync=w.config.sync)
            p.changes.append(['sync_expired',p.o.sync])
            p.sync_window=None
        lot=p.lot
        if lot and t>=lot['effective']:
            if t==lot['effective']:p.changes.append(['requested',lot['count']])
            if t==lot['effective']+30:p.changes.append(['checking',lot['count']])
            if t==lot['transfer_at']:
                ids=tuple(range(a.n-a.reserved,a.n-a.reserved+lot['count']))
                p.watch.order+=ids
                if k=='A':w.ordering+=ids
                a.reserved-=len(ids)
                p.commissioned+=len(ids)
                p.changes.append(['transferred',list(ids)])
                p.lot=None
        a.holds={u:end for u,end in a.holds.items() if end>t}

class FleetLedger:
    ops=None
    def plan_group(self,job,omit=()):
        if self.ops and job.uid in self.holds:return [],'recall_hold'
        return super().plan_group(job,omit)

    def stage(self,t):
        ids={v['lease']:h for h,v in self.assigned.items()
             if v['state']=='allocated' and v['since']==t and v['role']!='train'}
        for lease,h in ids.items():
            self.boots[lease]=dict(host=h,earliest=t+lead(self,lease),read=self.ops.image_mib<<20,send=0)
        for at in {t+60,t+60+self.opt.route_delay}:
            if at in self.tickets:
                self.tickets[at]=[z for z in self.tickets[at] if z[1] not in ids or z[2]=='loading']

    def settle(self,t):
        super().settle(t)
        if not self.ops:return
        for lease,b in list(self.boots.items()):
            h=b['host']
            z=self.assigned.get(h)
            if not z or z['lease']!=lease or z['state']=='draining':
                del self.boots[lease]
            elif t>=b['earliest'] and not (b['read'] or b['send']):
                if z['state']!='loading':raise ArithmeticError('provisioning order')
                self.emit(h,t,'ready')
                self.tickets.setdefault(t+self.opt.route_delay,[]).append((h,lease,'serving'))
                del self.boots[lease]

class OperatingPool:
    ops=None
    def before_requests(self,t):
        super().before_requests(t)
        if not self.ops:return
        a=self.ledger
        debt=Counter()
        for j,_ in a.leases.values():debt[j.tenant]+=j.size
        for uid,r in sorted(list(self.recalls.items())):
            if t<r['effective']:continue
            del self.recalls[uid]
            x=self.jobs.get(uid)
            if (uid not in a.leases or x.attempt!=r['attempt'] or x.finish>=0 or x.phase=='draining'):
                outcome='inactive_attempt'
            elif not self.rule.reclaim or not x.request.interruptible or debt[x.request.tenant]<=self.rule.grants[x.request.tenant]:
                outcome='protected'
            else:
                outcome='draining'
                self.mark(t,x,outcome,dict(by='operator',lost=x.done-x.durable,
                    cancelled_write=x.remaining,cancelled_read=x.restore))
                x.reset()
                a.holds[uid]=t+r['hold_s']
                debt[x.request.tenant]-=x.request.size
            self.changes.append(['recall',uid,r['attempt'],outcome])

    def control(self,t):
        if not self.ops:return super().control(t)
        old=self.history
        self.inbox=[s for s in self.inbox if t-s['at']<=self.ops.signal_ttl]
        msg=next((s for s in reversed(self.inbox) if t-s['at']>=self.ops.signal_lag),None)
        self.history=deque([msg,msg] if msg else [],maxlen=2)
        try:
            events=super().control(t)
        finally:
            self.history=old
        self.decisions.append(dict(at=t,signal=msg,changes=events,target=self.target,train=self.train))
        return events

    def demand(self,t,arrivals):
        r=super().demand(t,arrivals)
        if not self.ops:return r
        a=self.ledger
        self.loading=[]
        for lease,b in list(a.boots.items()):
            z=a.assigned.get(b['host'])
            if not z or z['lease']!=lease or z['state']=='draining':
                self.changes.append(['cancelled',lease,b['read'],b['send']])
                del a.boots[lease]
            elif z['state']=='loading':self.loading.append(lease)
        # One provisioning flow per pool on each resource, just before the
        # existing publication flow. Within each, max-min sharing across leases.
        for dest,key in [('net','send'),('io','read')]:
            r[dest].insert(-1,sum(a.boots[u][key] for u in self.loading))
        self.progress={u:self.jobs[u].done for u,_,_ in r['batch']['active']}
        return r

    def serve(self,r,net,io):
        if not self.ops:return super().serve(r,net,io)
        a=self.ledger
        boots=[a.boots[u] for u in self.loading]
        read=maxmin([b['read'] for b in boots],io[-2])
        send=maxmin([b['send'] for b in boots],net[-2])
        transfers=[]
        for u,b,x,y in zip(self.loading,boots,read,send):
            b['read']-=x
            b['send']+=x-y
            transfers.append([u,x,y])
        super().serve(r,net,io)
        s=r['signal']
        accepted=None
        if s:
            accepted=draw(self.o.seed,self.site,s['at'],'signal')%10000>=self.ops.loss_bp
            if accepted:self.inbox.append(s.copy())
        # Spatial distribution follows the actual selected devices. Whole-role
        # utilization is a pooled estimate. Fractional work follows rank slots.
        loads={u:.2+.8*(self.jobs[u].done-self.progress[u])/speed for u,speed,_ in r['batch']['active']}
        members={}
        for u,(j,dev) in a.leases.items():
            for h,slots in dev:
                members.setdefault(h,[]).append((u,j,slots))
                for i in slots[:j.halves]:self.sums[h][i//2]+=loads.get(u,.2)/2
        for h,z in a.assigned.items():
            v=r['util'][z['role']] if z['state']=='serving' else .20
            for i in range(8):self.sums[h][i]+=v
        rec=dict(sync_s=self.o.sync,changes=self.changes,decisions=self.decisions,received=accepted,transfers=transfers,
                 standby=a.reserved,transferred=self.commissioned)
        if r['end']%30==0:
            rec['frame']=self.frame(r,members)
            self.sums=[[0.]*8 for _ in a.hosts]
        r['operations']=rec
        return r

    def frame(self,r,members):
        a=self.ledger
        result=[]
        for h,host in enumerate(a.hosts):
            z=a.assigned.get(h)
            ids=[]
            cpu=a.background_cpu[h]
            if z:ids.append([z['lease'],z['role'],z['state'],65535,False])
            for u,j,slots in members.get(h,[]):
                x=self.jobs[u]
                cpu+=j.cores
                eligible=bool(self.rule.reclaim and j.interruptible and x.finish<0 and x.phase!='draining'
                    and self.usage[j.tenant]>self.rule.grants[j.tenant])
                ids.append([u+'#'+str(x.attempt),j.tenant,x.phase,sum(1<<v for v in slots),eligible])
            result.append(dict(host=host['host'],cores_left=host['cores']-cpu if not z else None,
                reservations=ids,cards=[v/30 for v in self.sums[h]],
                pool='standby' if h>=a.n-a.reserved else 'fenced' if h in self.watch.held else 'online'))
        return result
