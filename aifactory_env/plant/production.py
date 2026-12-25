"""Operational release from durable work. Outcomes are service outcomes, never model quality."""
from dataclasses import dataclass,asdict
from collections import deque,Counter
import math
from .config import draw
from .flow import Trainer
from .industrial import Industrial,Managed

@dataclass(frozen=True)
class Process:
    reward_rate:int=16
    tolerance:int=0
    enable:bool=True
    minimum:int=100
    check_s:int=10
    image_gib:int=48
    load_s:int=30
    sample_bp:int=2500
    trial_s:int=60
    evidence:int=100
    failure_bp:int=1500
    def __post_init__(self):
        if type(self.enable)is not bool or any(type(v)is not int or v<0 for k,v in vars(self).items()if k!='enable'):
            raise ValueError('process settings')
        if max(self.sample_bp,self.failure_bp)>10000 or not min(self.check_s,self.image_gib,self.load_s,self.trial_s,self.evidence,self.minimum):
            raise ValueError('release limits')

class Learning(Trainer):
    """Separate generation, verification queue and policy-dependent consumption."""
    def __init__(self,process):
        super().__init__()
        self.process=process
        self.ready=deque()
        self.depth={0:0}
        self.parent={0:None}
    def resize(self,n):
        dropped=0
        if n<self.size:
            dropped=sum(v for _,v in self.ready)
            self.ready.clear()
        loss,cancel,discard=super().resize(n)
        return loss,cancel,discard+dropped
    def run(self,t,o,speed,tx,offer,flushed,loss):
        self.pending-=flushed
        if self.saving and not self.pending:
            self.committed,self.saved_version=self.saving
            self.saving=None
        if t%o.sync==0:self.behaviour=self.version
        before=self.version
        verified=0
        while self.samples and verified<self.process.reward_rate:
            v,n=self.samples.popleft()
            k=min(self.process.reward_rate-verified,n)
            self.ready.append((v,k))
            verified+=k
            if n>k:self.samples.appendleft((v,n-k))
        generated,self.remainder=divmod(self.remainder+speed*8,800)
        if generated:self.samples.append((self.behaviour,generated))
        self.compute_credit+=speed*10000*tx//offer if offer else 0
        capacity,self.compute_credit=divmod(self.compute_credit,1000000)
        # Both admitted and expired are charged for verification. Expired samples
        # are removed before the learning compute budget is consumed.
        used=expired=stale=0
        accepted=[]
        while self.ready:
            v,n=self.ready[0]
            age=self.depth[self.version]-self.depth[v]
            assert age>=0
            if age>self.process.tolerance:
                expired+=n
                self.ready.popleft()
                continue
            if used>=capacity:break
            k=min(capacity-used,n)
            used+=k;stale+=k if age else 0
            accepted.append([v,k])
            if k==n:self.ready.popleft()
            else:self.ready[0]=(v,n-k)
        self.work+=100*used
        if (t+1)%30==0 and self.size and self.work>self.published_at:
            self.issued+=1
            self.parent[self.issued]=self.version
            self.depth[self.issued]=self.depth[self.version]+1
            self.version=self.issued
            self.published_at=self.work
        write=0
        if self.size and (t+1)%o.checkpoint==0 and self.saving is None:
            self.pending=write=self.size*24*(1<<30)
            self.saving=(self.work,self.version)
        waiting=sum(k for _,k in self.samples)
        scored=sum(k for _,k in self.ready)
        return dict(work=self.work,progress=used*100,checkpoint=self.committed,version=self.version,
            durable_version=self.saved_version,behaviour=self.behaviour,generated=generated,consumed=used,
            stale=stale,waiting=waiting+scored,lost=loss[0],cancel=loss[1],discard=loss[2]+expired,
            pending=self.pending,flush=flushed,write=write,attempted=offer,tx=tx,hosts=self.size,
            reward=dict(start_version=before,verified=verified,unscored=waiting,ready=scored,
              expired=expired,reset=loss[2],accepted=accepted,capacity=capacity))

class Release:
    """One staged artifact per pool. A trial is pinned at routing, settled at the client."""
    def __init__(self,site,process):
        self.site=site
        self.o=process
        self.stage='idle'
        self.seen=0
        self.candidate=self.stable=0
        self.started=self.until=self.pending=0
        self.observed=Counter()
        self.limit=process.sample_bp
        self.override=None
    def transition(self,stage,at):
        self.stage=stage;self.started=at
        self.events.append([at,stage,self.candidate])
    def decision(self,at,result):
        self.events.append([at,'decision',self.candidate,result,dict(self.observed)])
        if result=='promote':self.stable=self.candidate
        self.transition('idle',at)
        self.candidate=0
    def opening(self,t,pool):
        self.events=[]
        o=self.o
        if self.stage=='check' and t>=self.until:
            if self.source[1]<100*o.minimum:self.decision(t,'insufficient_work')
            elif not self.limit:self.decision(t,'held')
            else:
                self.pending=o.image_gib<<30
                self.transition('read',t)
        if self.stage=='load' and t>=self.until and min(pool.ledger.amounts()[:4])>0:
            if not self.limit:self.decision(t,'held')
            else:
                self.share=self.limit
                self.until=t+o.trial_s
                self.transition('trial',t)
                self.events.append([t,'split',self.candidate,self.share,self.until])
        if self.stage=='trial' and t==self.until:self.transition('settle',t)
        if self.stage=='settle':
            c=self.observed
            if c['routed']==c['success']+c['rejected']+c['timeout']:
                if c['routed']<o.evidence:result='insufficient_traffic'
                elif (c['routed']-c['success'])*10000>c['routed']*o.failure_bp:result='rollback'
                else:result='promote'
                self.decision(t,result)
        job=pool.job
        if self.stage=='idle' and o.enable and job.saved_version>self.seen:
            self.candidate=self.seen=job.saved_version
            self.source=[self.site+'/data/v1',job.committed,job.parent[self.candidate]]
            self.observed.clear()
            self.transition('check',t)
            self.events.append([t,'artifact',self.candidate,*self.source])
            self.until=t+o.check_s

    def bind(self,uid,seed,n):
        if self.stage=='trial' and draw(seed,self.site,uid,'canary')%10000<self.share:
            self.observed['routed']+=n
            return self.candidate,True
        return self.stable,False

    def demand(self,row):
        row['io'].append(self.pending if self.stage=='read'else 0)
        row['net'].append(self.pending if self.stage=='transfer'else 0)
    def advance(self,row,net,io):
        at=row['end']
        if self.stage=='read':
            self.pending-=io
            if not self.pending:
                self.pending=self.o.image_gib<<30
                self.transition('transfer',at)
        elif self.stage=='transfer':
            self.pending-=net
            if not self.pending:
                self.until=at+self.o.load_s
                self.transition('load',at)
        row['publication']=dict(stage=self.stage,candidate=self.candidate,stable=self.stable,limit=self.limit,
            events=self.events,read=io,transfer=net,pending=self.pending)

class ProductionPool(Managed):
    def demand(self,t,arrivals):
        row=super().demand(t,arrivals)
        self.release.demand(row)
        return row
    def serve(self,row,net,io):
        self.release.advance(row,net[-1],io[-1])
        return super().serve(row,net,io)

class Production(Industrial):
    pool_type=ProductionPool
    action_help={**Industrial.action_help,'rollout':'Trial share for new local candidates at opening. share_bp 0..10000. 0 holds. Existing trials retain their assigned share. duration 30..900 s in 30s units.'}
    def __init__(self,*args,process=Process(),**kw):
        super().__init__(*args,**kw)
        self.process=process
        for k,p in self.pools.items():
            p.job=Learning(process)
            p.release=Release(k,process)
        self.bindings={}
        self.splits={}

    def schedule(self,site,kind,**params):
        if kind!='rollout':return super().schedule(site,kind,**params)
        if site not in self.pools or set(params)!={'duration','share_bp'} or any(type(v)is not int for v in params.values()):
            raise ValueError('rollout parameters')
        d=params['duration'];value=params['share_bp']
        start=math.ceil(self.t/30)*30
        prev=self.pools[site].release.override
        if not 0<=value<=10000 or not 30<=d<=900 or d%30:raise ValueError('trial limits')
        if (start,site)in self.splits or prev and prev[0]>start:raise ValueError('overlap')
        self.splits[start,site]=(start+d,value)
        return dict(accepted=True,kind=kind,site=site,effective=start,expires=start+d)

    def controller(self,t):
        super().controller(t)
        for k,p in self.pools.items():
            r=p.release
            if r.override and r.override[0]==t:
                r.limit=r.o.sample_bp;r.override=None
                self.changes.append([k,'rollout_expired',t])
            if (t,k) in self.splits:
                r.override=self.splits.pop((t,k))
                r.limit=r.override[1]
                self.changes.append([k,'rollout',dict(until=r.override[0],share_bp=r.limit)])

    def dispatch(self,t,incoming):
        for p in self.pools.values():p.release.opening(t,p)
        self.bound=[]
        routed=super().dispatch(t,incoming)
        for dest,streams in routed.items():
            for rows in streams:
                for i,(request,n)in enumerate(rows):
                    uid=request[1]
                    home=self.inflight[uid][0]
                    # A fallback site carries the origin's baseline version only.
                    v,trial=self.pools[dest].release.bind(uid,self.config.seed,n)if home==dest else (0,False)
                    if v:
                        keys=tuple((block,home,v)for block in request[5])
                        rows[i]=((*request[:5],keys),n)
                    self.bound.append([uid,home,dest,v,trial,n])
                    self.bindings[uid]=(home,v,trial)
        return routed
    def settle(self,uid,n,outcome):
        super().settle(uid,n,outcome)
        if uid not in self.bindings:return
        site,v,trial=self.bindings[uid]
        if trial:
            r=self.pools[site].release
            assert v==r.candidate and r.stage in ('trial','settle')
            r.observed[outcome]+=n
        if uid not in self.open:del self.bindings[uid]
    def step(self):
        tick=super().step()
        tick['business']['bindings']=self.bound
        for row in tick['rows']:
            row['publication']['trial']=dict(self.pools[row['site']].release.observed)
        return tick
