"""One time owner and one resource ledger per pool. No reference answers or question names."""
import json
from . import operations
from collections import Counter
from .sources import CONFIG,trace
from .plant.allocation import Allocation,Claim
from .plant.operations import Contract,Policy
from .plant.production import Process
from .plant.incident import Reliability
from .plant.intake import Intake,offers
from .plant.borrowing import SharedReceivers
from .plant.withdrawal import Cooperative
from .backends import Cooling,Pool,GuardedPool

def topology(world):
    rows=[]
    for site,p in world.pools.items():
        a=p.ledger
        for i,h in enumerate(a.hosts):
            rack,j=i//8,i%2
            if h['branch']!=j or h['rack']!=site+'/r'+str(rack):raise ValueError('invalid mapping')
            rows.append(dict(host=h['host'],role_class=h['sku'],switch=h['port'],rack=h['rack'],branch=j,
                        watts=a.limit(j),cores=h['cores'],slots=h['slots'],cooling=None if not a.zone else a.zone.group(rack,j)))
    if len(set(r['host'] for r in rows))!=len(rows):raise ValueError('host id')
    return rows

def margin(a,h):
    i,j=h//8,h%2
    return min(a.limit(j)-3200-a.usage[i,j]-a.background(i,j),
               49000-6400-sum(a.usage[i,k]+a.background(i,k)for k in (0,1)))

class World(Reliability):
    def __init__(self,*args,guard=False,placement='native',cooling=None,**kwargs):
        if type(guard)!=bool or placement not in ('native','power','locality'):raise ValueError('policy')
        self.pool_type=GuardedPool if guard else Pool
        super().__init__(*args,**kwargs)
        self.preference=placement
        self.ordering=tuple(self.pools['A'].watch.order)
        for site,params in (cooling or {}).items():
            a=self.pools[site].ledger
            a.zone=Cooling(a.n,self.config.efficiency,**params)
        self.topology=topology(self)
    industry=False
    def schedule(self,site,kind,**params):
        if self.industry and kind in ('handover','recall','sync'):
            return operations.schedule(self,site,kind,params)
        return super().schedule(site,kind,**params)
    def step(self):
        if self.industry:operations.opening(self)
        if self.t>=30 and self.t%30==0 and self.preference!='native':
            p=self.pools['A'];a=p.ledger
            counts=Counter(a.hosts[h]['port']for h,v in a.assigned.items()
                            if v['state']=='serving' and v['role']!='train')
            def key(h):
                locality=counts[a.hosts[h]['port']] if self.preference=='locality' else 0
                return -locality,-margin(a,h)
            p.watch.order=tuple(sorted(self.ordering,key=key))
        tick=super().step()
        for row in tick['rows']:
            z=self.pools[row['site']].ledger.zone
            if z:z.account(row)
        return tick

class DemandWorld(Intake,World):
    """Existing optional intake life cycle surrounds the very same World.step."""
    pass

class BorrowingWorld(SharedReceivers,World):
    pass

class BorrowingDemand(Intake,BorrowingWorld):
    action_help={**Intake.action_help,**SharedReceivers.action_help}

class CooperativeWorld(Cooperative,World):
    pass

class CooperativeDemand(Intake,CooperativeWorld):
    action_help={**Intake.action_help,**Cooperative.action_help}

def create(config):
    c=dict(config)
    industry=c.pop('industry',None)
    tape,options,provenance=trace(c)
    for k in ('span','pulse','options'):c.pop(k,None)
    spec=c.pop('work',None) or json.loads((CONFIG/'jobs.json').read_text())
    jobs=[Claim(**j)for j in spec['jobs']]
    rules={k:Allocation(**v)for k,v in spec['rules'].items()}
    contracts=[Contract(**v)for v in c.pop('contracts',[dict(client='dialogue',home='A',deadline_s=60),dict(client='code',home='B',deadline_s=30)])]
    kwargs=dict(policy=Policy(**c.pop('policy',dict(diverted_bp=10000,max_miss=.1))),
        outages=tuple(tuple(t)for t in c.pop('outages',())),config=options,jobs=jobs,rules=rules,
        process=Process(**c.pop('process',{})))
    cls=World
    if 'cohorts' in c:
        cls=DemandWorld
        kwargs['optional']=tuple(sorted(r for spec in c.pop('cohorts') for r in offers(**spec)))
        kwargs['default_rates']=c.pop('default_rates',None)
    if 'withdrawal' in c:
        if 'receive_gib' not in kwargs:
            if 'receive_gib' not in c:raise ValueError('withdrawal requires receive_gib')
            kwargs['receive_gib']=c.pop('receive_gib')
        kwargs['withdrawal']=c.pop('withdrawal')
        cls=CooperativeDemand if 'optional' in kwargs else CooperativeWorld
    if set(c)-{'conditions','guard','placement','cooling'}:raise ValueError('unknown settings')
    world=cls(tape,contracts,**kwargs,**c)
    if industry is not None:
        operations.attach(world,dict(industry))
        provenance['operations']={k:vars(p.ops).copy() for k,p in world.pools.items()}
    return world,provenance

