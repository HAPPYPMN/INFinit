from dataclasses import dataclass
import hashlib,json
from typing import ClassVar

@dataclass(frozen=True)
class Config:
    # Historical default configurations keep their original serialization.
    hosts_a:ClassVar[int]=32
    hosts_b:ClassVar[int]=24
    seed:int=31
    length_mode:str='conditional'
    decode_weight:int=256
    dt:float=1
    scale:float=.50
    growth:float=2.5
    burst_at:int=120
    burst_end:int=360
    reserve:float=.04
    affinity:str='pack'
    pd_ratio:float=.46
    route_delay:int=30
    efficiency:float=.94
    branch_limit:float=1.
    bias:int=0
    bandwidth:float=1.
    uplink:float=1.
    storage:float=1.
    cache_size:int=3072
    staging_gib:int=128
    write_policy:str='reserve' 
    checkpoint:int=120
    sync:int=90
    fixed:bool=False
    preempt:int=-1
    peer:bool=True
    training:bool=True
    def __post_init__(self):
        if type(self.dt)not in (int,float) or self.dt not in (.125,.25,.5,1,2,5) or self.affinity not in ('spread','pack'): raise ValueError('grid/affinity')
        if not 0<self.efficiency<=1 or not 0<=self.reserve<=.5 or not .1<=self.pd_ratio<=.9:raise ValueError('limits')
        if any(x<=0 or x%30 for x in (self.checkpoint,self.sync,self.route_delay)):raise ValueError('event time')
        if self.preempt!=-1 and (self.preempt<0 or self.preempt%30):raise ValueError('preempt')
        if min(self.scale,self.growth,self.bandwidth,self.uplink,self.storage,self.cache_size)<0 or abs(self.bias)>2500 or self.branch_limit<.6:raise ValueError('capacity')
        if type(self.staging_gib)is not int or self.staging_gib<0 or self.write_policy not in ('reserve','bypass','unbounded'):raise ValueError('staging')
        if self.length_mode not in ('conditional','replay') or type(self.decode_weight)is not int or self.decode_weight<0:raise ValueError('service')
        json.dumps(vars(self),allow_nan=False)

@dataclass(frozen=True)
class FleetConfig(Config):
    """Inventory is independent of external demand, tenant quotas and upstream links."""
    hosts_a:int=Config.hosts_a
    hosts_b:int=Config.hosts_b

    def __post_init__(self):
        super().__post_init__()
        for n in (self.hosts_a,self.hosts_b):
            if type(n)is not int or n<8 or n%8:
                raise ValueError('each pool must have one or more complete racks of eight hosts')

@dataclass(frozen=True)
class FeedbackConfig(FleetConfig):
    """Lock selected *targets*, never actual placements, leases or queues."""
    freeze_service:str=''
    freeze_trainer:str=''

    def __post_init__(self):
        super().__post_init__()
        for sites in (self.freeze_service,self.freeze_trainer):
            if type(sites)is not str or sites not in ('','A','B','AB') or ('B' in sites and not self.peer):
                raise ValueError('unknown or inactive target scope')
        if self.fixed and (self.freeze_service or self.freeze_trainer):
            raise ValueError('choose either global or scoped target lock')
        if self.freeze_trainer and not self.training:
            raise ValueError('trainer disabled')

def configuration(options):
    if {'freeze_service','freeze_trainer'} & options.keys():return FeedbackConfig(**options)
    cls=FleetConfig if {'hosts_a','hosts_b'} & options.keys() else Config
    return cls(**options)

def draw(seed,site,t,tag):
    return int.from_bytes(hashlib.blake2b(f'{seed}/{site}/{t}/{tag}'.encode(),digest_size=4).digest(),'big')

def fleet(site,n):
    # All edges synthetic. A few older machines have lower throughput and cannot host long contexts.
    return [dict(site=site,host=f'{site}/h{i}',slots=8,rack=f'{site}/r{i//8}',branch=i%2,
                 nic=f'{site}/h{i}/nic0',port=f'{site}/sw{i//8}',sku=('compact' if i%5==1 or (site=='B' and i%3==2) else 'wide')) for i in range(n)]


from functools import lru_cache
from store import support
_support=lru_cache(1)(support)
def prior(seed,site,ident,x):
    groups,fallback=_support()
    pool=groups.get(x.bit_length()-1,fallback)
    return pool[draw(seed,site,ident,'stop')%len(pool)]

