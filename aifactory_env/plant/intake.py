"""Optional business demand. Signing an offer creates a normal order, never a service guarantee."""
import copy
from collections import Counter
from .incident import Reliability
from .engine import _remember_values


def offers(site, start, end, per_second, inputs, outputs, shared_blocks, first_id, namespace, lot_size=None, block_tokens=512):
    """Generate cohorts of identical copies. Only previous committed prefixes can hit."""
    if (type(block_tokens)is not int or block_tokens<=0 or site not in ('A','B') or not isinstance(namespace,str) or not namespace or
            any(type(x) is not int for x in (start,end,per_second,inputs,outputs,shared_blocks,first_id))
            or not 0<=start<end or min(per_second,inputs)<1 or min(outputs,first_id)<0
            or not 0<=shared_blocks<=inputs//block_tokens):
        raise ValueError('cohort parameters')
    if lot_size is None:lot_size=per_second
    if type(lot_size)is not int or lot_size<=0:raise ValueError('lot size')
    for t in range(start,end):
        uid=first_id+t-start
        keys=tuple(('optional',site,namespace,i,None if i<shared_blocks else uid) for i in range(inputs//block_tokens))
        # Keep content and id of the first copy independent of the amount later accepted.
        for offset in range(0,per_second,lot_size):
            order_id=uid+(offset//lot_size)*(end-start)
            yield (1000*t,order_id,int(inputs>=8192),inputs,outputs,keys,site,min(lot_size,per_second-offset))


class Intake(Reliability):
    action_help={**Reliability.action_help,
        'intake':'Accept up to rate additional weighted requests at this origin per dispatch second, FIFO by arrival and id. Nonnegative integer rate, duration 30..900 in 30s units. Next 30s boundary, no carry or overlap. Existing orders unaffected by this limit. Service is shared.'}

    def __init__(self,*args,optional=(),default_rates=None,**kwargs):
        super().__init__(*args,**kwargs)
        width=getattr(self.config,'block_tokens',512)
        if hasattr(self.config,'block_tokens'):
            for p in self.pools.values():
                for flow in p.flows:flow.block_tokens=width
            if any(len(r[5])>r[3]//width for r in self.arrivals):
                raise ValueError('prefix exceeds prompt')
        self.default_rates={k:0 for k in self.pools}
        if default_rates is not None:self.default_rates.update(default_rates)
        if set(self.default_rates)!=set(self.pools) or any(type(n)is not int or n<0 for n in self.default_rates.values()):
            raise ValueError('origin and rate')
        ids={r[1]for r in self.arrivals}
        if len(ids)!=len(self.arrivals):raise ValueError('duplicate order')
        self.optional=tuple(optional)
        previous=(-1,-1)
        for r in self.optional:
            ms,u,kind,x,y,blocks,k,n=r
            if (type(r)is not tuple or any(type(v)is not int for v in (ms,u,kind,x,y,n))
                    or min(ms,u,y)<0 or min(n,x)<1 or kind!=int(x>=8192) or k not in self.pools
                    or type(blocks)is not tuple or len(blocks)>x//width or (ms,u)<=previous or u in ids):
                raise ValueError('invalid, unsorted or repeated offer')
            hash(blocks)
            previous=ms,u
            ids.add(u)
        self.offer_cursor=0
        self.signed_ids=set()
        self.accepted=[]
        self.extra_pending=Counter()
        self.intake_due={}
        self.intake_live={}

    def schedule(self,site,kind,**params):
        if kind!='intake':return super().schedule(site,kind,**params)
        if site not in self.pools or set(params)!={'rate','duration'} or any(type(v)is not int for v in params.values()):
            raise ValueError('intake parameters')
        rate,d=params['rate'],params['duration']
        if rate<0 or not 30<=d<=900 or d%30:raise ValueError('intake rate or duration')
        at=(self.t+29)//30*30
        if (at,site)in self.intake_due or self.intake_live.get(site,(0,0))[0]>at:
            raise ValueError('intake overlap')
        self.intake_due[at,site]=at+d,rate
        return dict(accepted=True,effective=at,expires=at+d,site=site,kind=kind,rate=rate)

    def controller(self,t):
        super().controller(t)
        for k in self.pools:
            if self.intake_live.get(k,(None,))[0]==t:
                del self.intake_live[k]
                self.changes.append([k,'intake_expired',t])
            if (t,k) in self.intake_due:
                until,rate=self.intake_live[k]=self.intake_due.pop((t,k))
                self.changes.append([k,'intake',dict(until=until,rate=rate)])

    def dispatch(self,t,incoming):
        self.signals_in={k:Counter(rate=self.intake_live.get(k,(None,v))[1]) for k,v in self.default_rates.items()}
        streams=[list(s)for s in incoming]
        while self.offer_cursor<len(self.optional) and self.optional[self.offer_cursor][0]<=t*1000:
            row=self.optional[self.offer_cursor]
            self.offer_cursor+=1
            k,n=row[6:]
            signal=self.signals_in[k]
            take=min(n,signal['rate']-signal['signed'])
            signal.update(inquiries=n,signed=take,declined=n-take)
            if take:
                order=(*row[:7],take)
                self.accepted.append(order)
                self.signed_ids.add(row[1])
                self.extra_pending[k]+=take
                streams[row[2]].append(order)
        for s in streams:s.sort(key=lambda r:r[:2])
        return super().dispatch(t,streams)

    def step(self):
        tick=super().step()
        b=tick['business']
        for op,uid,k,n,*_ in b['orders']:
            if uid in self.signed_ids and op in ('success','timeout','rejected','late','late_refusal','terminated'):
                self.signals_in[k][op]+=n
                if op in ('success','timeout','rejected'):self.extra_pending[k]-=n
        for k,counts in self.signals_in.items():
            counts['pending']=self.extra_pending[k]
        b['intake']=self.signals_in
        return tick

    def _snapshot_values(self,memo):
        super()._snapshot_values(memo)
        _remember_values(self.optional,memo)
        # Accepted orders are appended in place. Share eligible rows, never the list.
        for order in self.accepted:
            _remember_values(order,memo)

    def probe_snapshot(self):
        # Discard the unrealized tail *before* the expensive deep copy. The
        # parent snapshot still isolates every mutable queue and pending action.
        past=copy.copy(self)
        past.optional=self.optional[:self.offer_cursor]
        return super(Intake,past).probe_snapshot()
