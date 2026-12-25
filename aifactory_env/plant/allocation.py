"""Atomic placement of equal ranks. A half-card is a synthetic reservation quantum."""
from dataclasses import dataclass,field
from collections import Counter,defaultdict
from .resources import Ledger

@dataclass(frozen=True)
class Claim:
    uid:str
    site:str
    tenant:str
    release:int
    due:int
    priority:int
    ranks:int
    halves:int
    cores:int
    target:int
    local:bool=False
    sku:str='any'
    interruptible:bool=True
    interval:int=60

    def __post_init__(self):
        if self.site not in ('A','B') or not all(type(x)is str and x for x in (self.uid,self.tenant)):
            raise ValueError('owner or site')
        if any(type(x)is not int or x<0 for x in (self.release,self.due,self.priority,self.ranks,
                                                  self.halves,self.cores,self.target,self.interval)):
            raise ValueError('nonnegative integers')
        if not (self.release<self.due and self.halves in (1,2,8,16) and min(self.ranks,self.cores,self.target,self.interval)>0):
            raise ValueError('workload parameters')
        if type(self.local)is not bool or type(self.interruptible)is not bool or self.sku not in ('any','wide','compact','H20'):
            raise ValueError('placement constraint')
    @property
    def size(self):return self.halves*self.ranks
    @property
    def image(self):return self.size*(1<<30)

@dataclass(frozen=True)
class Allocation:
    grants:dict=field(default_factory=lambda:{'research':32,'delivery':32})
    lend:int=32
    reclaim:bool=True
    exclusive:bool=False
    crossed:bool=True
    cpu_busy:int=0
    def __post_init__(self):
        if any(type(x)is not int or x<0 for x in [self.lend,self.cpu_busy,*self.grants.values()]) or not self.grants:
            raise ValueError('grant')
        if not all(type(x)is bool for x in (self.reclaim,self.exclusive,self.crossed)):
            raise ValueError('configuration')

def units(used,n):
    """Whole cards require two free halves of the same device."""
    if n==1:return next(([j]for j in range(16) if j not in used),None)
    free=[j for j in range(0,16,2) if j not in used and j+1 not in used]
    if len(free)*2>=n:return [v for j in free[:n//2]for v in (j,j+1)]

def select(job,inventory,order,cpu,busy,exclusive=False,power=None):
    """Choose distinct hosts in one cluster, optionally one known access domain.
    power[h] gives (branch, branch slots, rack, rack slots) for this rank's premium.
    Each added rank occupies one slot under two nested power limits.
    """
    selected=defaultdict(list)
    occupied=Counter()
    stage=Counter()
    for h in order:
        stage['hosts']+=1
        z=inventory[h]
        if job.sku!='any' and job.sku!=z['sku']:continue
        stage['sku']+=1
        if cpu.get(h,0)+job.cores>z['cores']:continue
        stage['cpu']+=1
        slots=units(busy.get(h,()),16 if exclusive else job.halves)
        if slots is None:continue
        stage['device']+=1
        if job.local and z['port'] is None:continue
        domain=(z['site'],z['port'] if job.local else None)
        stage['domain']+=1
        stage[domain]+=1
        if power is not None:
            b,nb,r,nr=power[h]
            if occupied[domain,0,b]>=nb or occupied[domain,1,r]>=nr:continue
            occupied[domain,0,b]+=1
            occupied[domain,1,r]+=1
        selected[domain].append((h,slots))
        if len(selected[domain])==job.ranks:return selected[domain],'ok'
    for name in ('hosts','sku','cpu','device','domain'):
        if stage[name]<job.ranks:return [],name
    return [],'power' if any(stage[k]>=job.ranks for k in stage if isinstance(k,tuple)) else 'domain'

class Shares(Ledger):
    def __init__(self,hosts,opt,policy):
        self.policy=policy
        self.extra_load=Counter()
        self.leases={}
        self.used=Counter()
        self.background_cpu={i:policy.cpu_busy for i in range(len(hosts))}
        for i,h in enumerate(hosts):
            h['cores']=192 if i%3 else 224
            h['other_cores']=policy.cpu_busy
            if policy.crossed:h['port']=h['site']+'/sw'+str((i%8+i//8)%(len(hosts)//8))
        super().__init__(hosts,opt)

    def eligible(self,h,role):
        return not self.used[h] and super().eligible(h,role)

    def premium(self,job):
        return 4510 if self.policy.exclusive else (4510*job.halves+15)//16

    def plan_group(self,job,omit=()):
        busy=defaultdict(set)
        cpu=self.background_cpu.copy()
        loads=self.usage.copy()
        for key,(request,devices) in self.leases.items():
            for h,slots in devices:
                if key in omit:loads[h//8,h%2]-=self.premium(request)
                else:
                    busy[h].update(slots)
                    cpu[h]+=request.cores
        order=sorted((h for h in self.order if h not in self.assigned),key=lambda h:-len(busy.get(h,())))
        p=self.premium(job)
        limits={}
        for h in order:
            i,j=h//8,h%2
            branch=self.limit(j)-3200-loads[i,j]-self.background(i,j)
            rack=49000-6400-sum(loads[i,k]+self.background(i,k)for k in (0,1))
            limits[h]=((i,j),0 if (i,j) in self.last_hot else branch//p,i,rack//p)
        return select(job,self.hosts,order,cpu,busy,self.policy.exclusive,limits)

    def admit(self,job,devices):
        assert job.uid not in self.leases and len(devices)==job.ranks
        self.leases[job.uid]=(job,devices)
        for h,slots in devices:
            self.used[h]+=len(slots)
            self.usage[h//8,h%2]+=self.premium(job)

    def free(self,job):
        _,devices=self.leases.pop(job.uid)
        for h,slots in devices:
            self.used[h]-=len(slots)
            self.usage[h//8,h%2]-=self.premium(job)
