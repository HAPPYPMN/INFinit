"""Optional equipment state; the host ledger remains the only owner of power and capacity."""
import math
from ..operations import FleetLedger,OperatingPool
from ..plant.allocation import Shares
from ..plant.facility import EnvelopeLedger,EnvelopePool
from ..plant.incident import IncidentPool

class Cooling:
    def __init__(self,n,efficiency,cap=31200,period=1,mapping='local'):
        if (not math.isfinite(cap) or cap<=0 or type(period)!=int or period<=0 or
            mapping not in ('local','cross')):raise ValueError('thermal setting')
        from .dynamics import ProportionalController
        self.period=period
        self.mapping=mapping
        self.efficiency=efficiency
        self.n=n//8
        self.temp=[25.]*self.n
        self.removed=[0.]*self.n
        self.g=[1.]*self.n
        self.controllers=[ProportionalController(cap,26.,K_p=10000,heating_max=0.)for _ in self.g]
        self.history=[]
    def group(self,i,j):
        return (i+j)%self.n if self.mapping=='cross' else i
    def account(self,row):
        from .dynamics import thermal_dynamics_step
        watts=[0.]*self.n
        for i,j,ac,dc,aux,_,_,bg in row['meters']:
            if abs(ac-bg-(dc+aux)/self.efficiency)>1e-4:raise ValueError('meter mismatch')
            watts[self.group(i,j)]+=ac-bg
        for k,p in enumerate(watts):
            if row['start']%self.period==0:
                self.removed[k]=float(self.controllers[k].compute_cooling_power(self.temp[k],self.period))
            self.temp[k]=thermal_dynamics_step(self.temp[k],25.,p,self.removed[k],.001,120000,1)
            self.g[k]=max(.5,min(1.,1.-(self.temp[k]-32.)/6))
        self.history.append([watts,self.removed[:],self.temp[:],self.g[:]])

class Capacity(FleetLedger):
    zone=None
    ready_s=60
    rate_pct=100
    def place(self,t,initial=False):
        # Keep the original allocator and lease checks. Change only new inference
        # tickets. An already draining or superseded lease still cannot activate.
        previous=self.serial
        super().place(t,initial)
        if not initial and self.ops:return self.stage(t)
        if initial or self.ready_s==60 or self.serial==previous:return
        ids={v['lease'] for v in self.assigned.values()
             if v['state']=='allocated' and v['since']==t and v['role']!='train'}
        for when in (t+60,t+60+self.opt.route_delay):
            for ticket in self.tickets.get(when,[])[:]:
                if ticket[1] not in ids or ticket[2] not in ('ready','serving'):continue
                self.tickets[when].remove(ticket)
                self.tickets.setdefault(when+self.ready_s-60,[]).append(ticket)
    def speed(self,role):
        v=self.equipment_speed(role)
        return v if self.rate_pct==100 or role=='train' else round(v*self.rate_pct/100)
    def equipment_speed(self,role):
        if self.zone is None or role=='train':return super().speed(role)
        z=self.zone
        return round(sum((100 if self.hosts[h]['sku']=='wide' else 65)*z.g[z.group(h//8,h%2)]
                for h,a in self.assigned.items() if a['state']=='serving' and a['role']==role))

class Standard(Capacity,Shares):pass
class Guarded(Capacity,EnvelopeLedger):pass
class Pool(OperatingPool,IncidentPool):ledger_type=Standard
class GuardedPool(OperatingPool,EnvelopePool):ledger_type=Guarded

