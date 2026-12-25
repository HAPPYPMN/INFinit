"""Local compute, shared network and storage, closed-loop controllers. No reads from clients."""
from dataclasses import replace
from collections import deque
import copy,math
from .config import Config,draw,fleet,prior
from .resources import Ledger,ROLES,STATE,split,maxmin
from .flow import Stream,Trainer,P_RATE,D_RATE

def ratio(x,y):
    return x/y if y else 0.

class Pool:
    def __init__(self,site,n,o):
        self.site,self.n,self.o=site,n,o
        self.ledger=Ledger(fleet(site,n),o)
        self.flows=[Stream(o.cache_size,(o.staging_gib<<30)*n//2,o.write_policy)for _ in range(2)]
        self.job=Trainer()
        self.history=deque(maxlen=2)
        self.target=sum(self.ledger.plan[:4])
        self.train=self.ledger.plan[4]
        self.policy=None
        self.reservation=None
        self.profile=None
        self.pressure=self.score=0.
        self.saturated=0
        self.blocked_seconds=0

    def control(self,t):
        a=self.ledger
        a.settle(t)
        signal=self.history[0] if len(self.history)==2 else None
        events=[]
        if self.policy and t>=self.policy['until']:
            events.append(['policy_expired',t])
            self.policy=None
        if self.reservation and t>=self.reservation['until']:
            a.aux.clear()
            events.append(['aux_released',t])
            self.reservation=None
        if self.profile and t>=self.profile['until']:self.profile=None
        if signal and not self.o.fixed:
            assert signal['at']<=t-30
            if t%120==0 and self.site not in getattr(self.o,'freeze_service',''):
                direction=1 if signal['debt']>.12 else -1 if signal['debt']<.015 and not signal['blocked_s'] else 0
                self.target=min(round(.85*self.n),max(4,self.target+direction*max(1,round(.09*self.n))))
                events.append(['serve',signal['at'],direction,self.target])
            if self.o.training and t%180==0 and self.site not in getattr(self.o,'freeze_trainer',''):
                factor=.12 if signal['debt']>.12 or signal['pending'] or signal['blocked_s']>15 else (.34 if signal['eff']>.85 else .23)
                self.train=max(1,round(self.n*factor))
                events.append(['training',signal['at'],factor,self.train])
        target=self.target
        pd=self.o.pd_ratio
        if self.policy:
            target=max(target,self.policy['floor'])
            pd=self.policy['prefill_share']
        training=min(self.train,self.n-a.reserved-target)
        if self.o.preempt>=0 and self.o.preempt<=t<self.o.preempt+150:training=0
        desired=split(target,pd)+[training]
        if desired[:4]!=a.plan[:4]:a.epoch+=1
        a.plan=desired
        a.place(t)
        return events

    def prepare(self,arrivals):
        o=self.o
        out=[]
        for i,flow in enumerate(self.flows):
            weighted=[]
            for request in arrivals[i]:
                ms=request[0]
                factor=o.growth if o.burst_at*1000<=ms<o.burst_end*1000 else 1.
                shock=draw(o.seed,self.site,ms//300000,i)%11
                mult=round(self.n*o.scale*factor*(95+shock)/100)
                if o.length_mode=='conditional':
                    y=prior(o.seed,self.site,request[1],request[3])
                    request=(*request[:4],y,request[5])
                elif request[4]<1:raise ValueError('missing shape for replay')
                weighted.append((request,mult))
            out.append(weighted)
        return out

    def demand(self,t,arrivals):
        a=self.ledger
        o=self.o
        events=self.control(t) if t%30==0 else []
        live=a.amounts()
        lost=self.job.resize(live[4])
        speed=[a.speed(r) for r in ROLES]
        draws=[draw(o.seed,self.site,int(t//300),j)%11 for j in range(2)]
        stats=[flow.admit(weighted) for flow,weighted in zip(self.flows,arrivals)]
        dist=a.geography()
        payload=[0,0,int(live[4]*o.dt*1200000000)]
        for i in getattr(self,'receive_order',(0,1)):
            f=self.flows[i]
            payload[i]=f.receiver.offer(f.q[2],live[2*i+1]) if hasattr(f,'receiver') else f.q[2].work
        offers=[(v*(10000+d)+9999)//10000 for v,d in zip(payload,dist)]
        offers.append((int(self.profile['bytes_s']*(t+o.dt))-int(self.profile['bytes_s']*t)) if self.profile else 0)
        io=[f.q[0].work for f in self.flows]+[f.q[4].work for f in self.flows]+[self.job.pending]
        local=int(self.n*o.dt*o.uplink*7e9)
        return dict(site=self.site,start=t,end=t+o.dt,live=live,ready=a.amounts(('ready',)),
                    held=a.amounts(STATE[:5]),denied=a.denied,plan=a.plan.copy(),epoch=a.epoch,
                    events=events,draws=draws,speed=speed,lost=lost,stats=stats,distance=dist,
                    offered=payload,net=offers,local=local,io=io)

    def serve(self,row,net,io):
        o=self.o
        t=row['start']
        a=self.ledger
        speed=row['speed']
        payload=[min(v,g*10000//(10000+d))for v,g,d in zip(row['offered'],net,row['distance'])]
        traffic=[]
        util={}
        for i,flow in enumerate(self.flows):
            p=(int(speed[i*2]*P_RATE*row['end'])//100-int(speed[i*2]*P_RATE*t)//100)
            d=(int(speed[i*2+1]*D_RATE*row['end'])//100-int(speed[i*2+1]*D_RATE*t)//100)
            z=flow.advance(t+o.dt,[io[i],p,payload[i],d,io[i+2]],row['stats'][i])
            util['p'+str(i)]=ratio(z['spent'][1],p)
            util['d'+str(i)]=ratio(z['spent'][3],d)
            # Post-grant work that was dispatchable, excluding new stage arrivals.
            for j,cap in enumerate([self.n*o.storage*4.3e9,p/o.dt,self.n*o.bandwidth*4.6e9,d/o.dt]):
                debt=z['blocked_decode']*o.decode_weight if j==3 else z['eligible_debt'][j]
                self.pressure=max(self.pressure,debt/max(1,30*cap))
            traffic.append(z)
        job=self.job.run(t,o,speed[4],payload[2],row['offered'][2],io[4],row['lost'])
        util['train']=.25+.75*ratio(payload[2],row['offered'][2]) if row['live'][4] else 0
        if any(z['staging']['waiting'] for z in traffic):self.blocked_seconds+=o.dt
        self.score+=job['progress']
        self.saturated+=speed[4]*o.dt
        signal=None
        if (t+o.dt)%30==0:
            signal=dict(at=t+o.dt,blocked_s=self.blocked_seconds,debt=self.pressure,eff=ratio(self.score,self.saturated),pending=job['pending'])
            self.history.append(signal)
            self.score=self.pressure=self.saturated=self.blocked_seconds=0
        row.update(grant=net,flush=io,tx=payload,traffic=traffic,job=job,util=util,
                   meters=a.power(util),signal=signal)
        return row

def _remember_values(value,memo):
    """Share only tuple trees of built-in scalar values, including repeated prefix keys."""
    if type(value) in (int,float,str,bytes,bool,type(None)):
        return True
    if type(value) is not tuple:
        return False
    if id(value) in memo:
        return memo[id(value)] is value
    if not all(_remember_values(child,memo) for child in value):
        return False
    memo[id(value)]=value
    return True

class Factory:
    def __init__(self,arrivals,config=Config()):
        self.config=config
        self.t=0
        self.cursor=0
        self.arrivals=arrivals
        self.pools={'A':Pool('A',config.hosts_a,config)}
        if config.peer:self.pools['B']=Pool('B',config.hosts_b,config)
        self.pending={}
    def _snapshot_values(self,memo):
        _remember_values(self.arrivals,memo)

    def snapshot(self):
        # Keep future assignments for counterfactuals. Input containers may be mutable.
        memo={}
        self._snapshot_values(memo)
        return copy.deepcopy(self,memo)

    def probe_snapshot(self):
        # A diagnostic is conditioned only on completed steps. Do not copy future input.
        seen=copy.copy(self)
        seen.arrivals=self.arrivals[:self.cursor]
        twin=seen.snapshot()
        # An external training interruption is latent, unlike a submitted reservation.
        # Freeze the last closed tick for the entire instrument (alignment plus <=90 s).
        start=self.config.preempt
        if start>=0:
            active=start<self.t<=start+150
            origin=int(self.t//30)*30 if active else -1
            twin.config=replace(twin.config,preempt=origin)
            for pool in twin.pools.values():
                pool.o=pool.ledger.opt=twin.config
        return twin
    def schedule(self,site,kind,**params):
        if site not in self.pools:raise ValueError('unknown pool')
        keys={'capacity':{'floor','prefill_share'},'aux':{'rack','branch','watts'},'profile':{'bytes_s'}}
        if kind not in keys or set(params)!=keys[kind]|{'duration'}:raise ValueError('unknown parameters')
        if not all(type(x) is int for k,x in params.items() if k!='prefill_share'):raise ValueError('integer required')
        duration=params['duration']
        if duration%30 or not 30<=duration<=900:raise ValueError('duration')
        p=self.pools[site]
        a=p.ledger
        start=math.ceil(self.t/30)*30
        if (start,site,kind) in self.pending:raise ValueError('pending change')
        if kind=='capacity':
            share=params['prefill_share']
            if type(share) not in (int,float) or not .1<=share<=.9 or not 4<=params['floor']<=p.n-a.reserved:raise ValueError('outside quota')
            if duration<60+self.config.route_delay:raise ValueError('duration shorter than startup')
        elif kind=='profile':
            if not 0<params['bytes_s']<=200_000_000_000:raise ValueError('invalid rate')
        else:
            i=params['rack'];j=params['branch'];w=params['watts']
            if j not in (0,1) or not 0<=i<p.n//8 or w<=0:raise ValueError('invalid feed')
            if p.reservation:raise ValueError('existing reservation')
            if start!=self.t:raise ValueError('requires current dispatch boundary')
            if (i,j) in a.last_hot or a.usage[i,j]+3200+a.background(i,j)+w>a.limit(j):raise ValueError('inadequate branch reservation')
            if 6400+w+sum(a.usage[i,k]+a.background(i,k) for k in (0,1))>49000:raise ValueError('inadequate rack reservation')
        self.pending[start,site,kind]=dict(**params,until=start+duration)
        return dict(accepted=True,effective=start,expires=start+duration,kind=kind,site=site)
    def dispatch(self,t,incoming):
        return {k:p.prepare(incoming) for k,p in self.pools.items()}

    def shared_capacity(self,t,network,backend):
        """Physical byte budgets for this tick, independent of controller reference scales."""
        return network,backend

    def step(self):
        o=self.config;t=self.t
        actions=[]
        for key in list(self.pending):
            when,site,kind=key
            if when!=t:continue
            params=self.pending.pop(key)
            p=self.pools[site]
            if kind=='capacity':p.policy=params
            elif kind=='profile':p.profile=params
            else:
                p.reservation=params
                p.ledger.aux[params['rack'],params['branch']]=params['watts']
            actions.append([site,kind,params])
        incoming=[[],[]]
        while self.cursor<len(self.arrivals) and self.arrivals[self.cursor][0]<=t*1000:
            r=self.arrivals[self.cursor]
            incoming[r[2]].append(r)
            self.cursor+=1
        dispatch=self.dispatch(t,incoming)
        rows=[p.demand(t,dispatch[k])for k,p in self.pools.items()]
        # The shared backbone uses the original 56-host reference budget.
        # Change bandwidth or storage separately when adding hosts or removing a peer.
        net=int(o.dt*56*4.6e9*o.bandwidth)
        store=int(o.dt*56*4.3e9*o.storage)
        net,store=self.shared_capacity(t,net,store)
        net_grant=maxmin([min(sum(r['net']),r['local']) for r in rows],net)
        io_grant=maxmin([sum(r['io']) for r in rows],store)
        for r,n,i in zip(rows,net_grant,io_grant):
            self.pools[r['site']].serve(r,maxmin(r['net'],n),maxmin(r['io'],i))
        self.t+=o.dt
        return dict(end=self.t,network_budget=net,backend_budget=store,actions=actions,rows=rows)
    def run(self,until):
        if type(until) is not int or until<self.t or (until-self.t)%self.config.dt:raise ValueError('end time')
        return [self.step() for _ in range(int((until-self.t)//self.config.dt))]
    def events(self):
        return {s:sorted(p.ledger.events,key=lambda e:e[0])for s,p in self.pools.items()}
