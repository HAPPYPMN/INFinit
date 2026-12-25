"""Adapted from frozen R30.1 resources.py. Local integer placement, leases, and modeled AC."""
from collections import Counter,defaultdict
ROLES=('p0','d0','p1','d1','train')
STATE=('allocated','loading','ready','serving','draining','released')
def maxmin(offers,budget):
    """Weighted demand already expressed in shared physical byte quanta."""
    result=[0]*len(offers)
    for index,j in enumerate(sorted(range(len(offers)),key=offers.__getitem__)):
        result[j]=min(offers[j],budget//(len(offers)-index))
        budget-=result[j]
    return result

def split(n,r):
    # Each stage has an independent integer host request, no virtual borrowing of an extra card.
    p=min(n-2,max(2,round(n*r)))
    a=max(1,min(p-1,round(.25*p)))
    b=max(1,min(n-p-1,round(.54*(n-p))))
    return [a,b,p-a,n-p-b]

class Ledger:
    def __init__(self,hosts,opt):
        self.hosts=hosts;self.opt=opt;self.site=hosts[0]['site'];self.n=len(hosts)
        self.reserved=int(opt.reserve*self.n)
        available=self.n-self.reserved
        self.order=list(range(available))
        if opt.affinity=='spread':
            # Whole-domain round robin, retaining the same host and facility identities.
            by=defaultdict(list)
            for i in self.order:by[hosts[i]['port']].append(i)
            self.order=sorted(self.order,key={i:(j,d) for d,l in by.items()for j,i in enumerate(l)}.__getitem__)
        self.racksize=Counter(i//8 for i in range(self.n))
        self.usage=Counter()
        self.assigned={}
        self.tickets={}
        self.events=[]
        self.serial=0
        self.denied=0
        self.last_hot=set()
        self.plan=split(max(4,round(self.n*.53)),opt.pd_ratio)+[max(1,round(.28*self.n))if opt.training else 0]
        self.counters=Counter()
        self.epoch=0
        self.aux=Counter()
        self.place(-90-opt.route_delay,True)
    def emit(self,h,at,state):
        z=self.assigned[h]
        prev=z['state']
        self.counters[z['role'],prev]-=1
        z.update(since=at,state=state)
        self.counters[z['role'],state]+=1
        self.events.append((at,z['lease'],h,z['role'],state,z['epoch']))
        if state=='released':
            self.usage[h//8,h%2]-=z['premium'];del self.assigned[h]
    def settle(self,t):
        for h,lease,state in self.tickets.pop(t,[]):
            z=self.assigned.get(h)
            if z and z['lease']==lease and z['state']!='draining':
                self.emit(h,t,state)
            elif z and z['lease']==lease and state=='released':self.emit(h,t,state)
    def amounts(self,states=('serving',)):
        return [sum(self.counters[r,s] for s in states)for r in ROLES]
    def drain(self,h,t):
        if self.assigned[h]['state']!='draining':
            self.emit(h,t,'draining')
            self.tickets.setdefault(t+30,[]).append((h,self.assigned[h]['lease'],'released'))
    def background(self,i,j):
        # Auxiliary feed on the last rack. Redistribution preserves rack total.
        return self.aux[i,j]+((2500+(1-2*j)*self.opt.bias) if i==self.n//8-1 else 0)
    def eligible(self,h,role):
        return h in self.order and (role not in ('p1','d1') or self.hosts[h]['sku']=='wide')
    def speed(self,role):
        return sum(100 if self.hosts[h]['sku']=='wide' else 65
                   for h,z in self.assigned.items() if z['state']=='serving' and z['role']==role)
    def fit(self,h,premium):
        i,j=h//8,h%2
        other=self.usage[i,1-j]
        after=self.usage[i,j]+premium
        return ((i,j)not in self.last_hot and after+4*800+self.background(i,j)<=self.limit(j) and other+after+self.racksize[i]*800+sum(self.background(i,k) for k in range(2))<=49000)
    def limit(self,j):return int((20000 if j==0 else 26000)*self.opt.branch_limit)
    def whole_reservation(self,role):
        return 4510 if role=='train' else 3980
    def place(self,t,initial=False):
        if not initial:
            for role,want in zip(ROLES,self.plan):
                held=[h for h,z in self.assigned.items()if z['role']==role and z['state']!='draining']
                for h in held[want:]:self.drain(h,t)
        have=self.amounts(STATE[:4])
        self.denied=0
        for j,(role,want)in enumerate(zip(ROLES,self.plan)):
            missing=want-have[j]
            if missing<=0:continue
            premium=self.whole_reservation(role)
            for h in self.order:
                if h in self.assigned:continue
                if not self.eligible(h,role) or not self.fit(h,premium):
                    self.denied+=1
                    continue
                self.serial+=1
                ident=f'{self.site}-{self.serial}'
                self.assigned[h]=dict(role=role,lease=ident,epoch=self.epoch,since=t,premium=premium,state='allocated')
                self.usage[h//8,h%2]+=premium
                self.events.append((t,ident,h,role,'allocated',self.epoch))
                self.counters[role,'allocated']+=1
                for delay,state in [(30,'loading'),(60,'ready'),(60+self.opt.route_delay,'serving')]:
                    if initial:self.emit(h,t+delay,state)
                    else:self.tickets.setdefault(t+delay,[]).append((h,ident,state))
                missing-=1
                if not missing:break
    def geography(self):
        d={r:Counter()for r in ROLES}
        for h,z in self.assigned.items():
            if z['state']=='serving':d[z['role']][self.hosts[h]['port']]+=1
        def outside(a,b):
            n=sum(a.values())*sum(b.values())
            return (n-sum(v*b.get(i,0)for i,v in a.items()))*10000//n if n else 0
        return [outside(d['p'+str(j)],d['d'+str(j)])for j in range(2)]+[outside(d['train'],d['train'])]
    def power(self,util):
        # DC already covers eight virtual boards on each synthetic host.
        ac=Counter();dc=Counter();aux=Counter()
        for h in range(self.n):
            z=self.assigned.get(h)
            load=(util[z['role']] if z['state']=='serving' else .20)if z else getattr(self,'extra_load',{}).get(h,0)
            board=8*(55+605*load);extra=300+320*load
            k=h//8,h%2
            dc[k]+=board;aux[k]+=extra;ac[k]+=(board+extra)/self.opt.efficiency
        for (i,j) in ac:ac[i,j]+=self.background(i,j)
        rows=[];hot=set()
        for (i,j),a in ac.items():
            if a>self.limit(j):hot.add((i,j))
            rows.append((i,j,a,dc[i,j],aux[i,j],a+ac.get((i,1-j),0),self.limit(j),self.background(i,j)))
        self.last_hot=hot
        return rows
