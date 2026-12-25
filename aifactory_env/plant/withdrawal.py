"""Customer withdrawal, endpoint notification and cooperative physical retirement."""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from .borrowing import SharedReceivers
from .config import draw
from .flow import KV
from .handoff import footprint

@dataclass(frozen=True)
class Withdrawal:
    # A contract can allow async completion. The service cannot change this mark.
    fraction_bp:int=0
    notice_s:int=2
    poll_s:int=30

    def __post_init__(self):
        if any(type(k)is not int for k in (self.fraction_bp,self.notice_s,self.poll_s)):
            raise ValueError('integer withdrawal configuration')
        if not 0<=self.fraction_bp<=10000 or not 0<=self.notice_s<=600 or not 1<=self.poll_s<=30:
            raise ValueError('invalid withdrawal configuration')

def remove(flow,ids):
    """At a physical opening release unsent work. A posted partial send must drain."""
    receiver=flow.receiver
    log=dict(removed=[],draining=[],source_freed=0,destination_freed=0,withdrawn_write=0)
    if not ids:return log
    waiting=deque()
    for r,n in flow.wait:
        u=r[1]
        if u not in ids:
            waiting.append((r,n))
            continue
        flow.pending_count-=n
        flow.pending_tokens-=r[3]*n
        flow.cancelled+=n
        log['removed'].append([u,n,'wait',0,r[3],0])
    flow.wait=waiting
    for index,stage in enumerate(('read','prefill','transfer','decode')):
        queue=flow.q[index]
        admitted=receiver.groups
        kept=deque()
        for pos,(r,left)in enumerate(queue.q):
            n,_,u,x,_,_,_,write=r
            if u not in ids:
                kept.append([r,left])
                continue
            quota=0
            if stage=='transfer' and pos<admitted:
                if left<n*x*KV:
                    # Remaining bytes still use network bandwidth. No downstream decode.
                    assert pos==0 and u not in flow.fencing
                    kept.append([r,left])
                    flow.fencing.add(u)
                    log['draining'].append([u,n,left])
                    continue
                assert left==n*x*KV
                quota=footprint(x)*n
                receiver.receiving-=quota
                receiver.credit-=left
                receiver.groups-=1
            if stage=='decode':quota=footprint(x)*n
            receiver.used-=quota
            log['destination_freed']+=quota
            # A cache write is independent once enqueued at prefill completion.
            unposted=write*n if index<2 else 0
            log['withdrawn_write']+=unposted
            charge=n*x*KV+unposted
            flow.used-=charge
            log['source_freed']+=charge
            flow.cancelled+=n
            queue.work-=left
            queue.count-=n
            log['removed'].append([u,n,stage,left,x,unposted])
        queue.q=kept
    assert 0<=receiver.credit<=receiver.receiving<=receiver.used
    assert min(receiver.groups,flow.used,flow.pending_count)>=0
    return log

class Cooperative(SharedReceivers):
    """SLO expiry is final on the business ledger. Termination is separate and delayed."""
    action_help={**SharedReceivers.action_help,
        'poll':'Check received customer withdrawals every interval_s (integer 1..30 s, global clock multiples), duration 30..900 s in 30s increments. Destination service only. No change to customer intent.'}

    def __init__(self,*args,withdrawal,**kw):
        super().__init__(*args,**kw)
        if set(withdrawal)!=set(self.pools):raise ValueError('one contract for each origin and endpoint')
        self.withdrawal={k:Withdrawal(**v)for k,v in withdrawal.items()}
        self.notices=defaultdict(list)
        self.mail={k:[] for k in self.pools}
        self.override_poll={}
        for p in self.pools.values():
            for f in p.flows:f.fencing=set()

    def schedule(self,site,kind,**params):
        if kind!='poll':return super().schedule(site,kind,**params)
        if site not in self.pools or set(params)!={'duration','interval_s'} or any(type(v)is not int for v in params.values()):
            raise ValueError('poll fields')
        length,period=params['duration'],params['interval_s']
        if not 30<=length<=900 or length%30 or not 1<=period<=30:
            raise ValueError('poll limits')
        at=(self.t+29)//30*30
        key=at,site,kind
        if key in self.windows or self.override_poll.get(site,(-1,0))[0]>at:
            raise ValueError('poll overlap')
        self.windows[key]=(at+length,period)
        return dict(accepted=True,kind=kind,site=site,effective=at,expires=at+length)

    def controller(self,t):
        super().controller(t)
        for k in self.pools:
            if self.override_poll.get(k,(-1,0))[0]==t:
                del self.override_poll[k]
                self.changes.append([k,'poll_expired',t])
            if (t,k,'poll')in self.windows:
                stop,interval=self.override_poll[k]=self.windows.pop((t,k,'poll'))
                self.changes.append([k,'poll',dict(interval_s=interval,until=stop)])

    def retire(self,u,dest,n):
        home,k,left=self.inflight[u]
        assert dest==k and 0<n<=left and u not in self.open
        self.admitted[home]-=n
        self.inflight[u][2]-=n
        if n==left:del self.inflight[u]
        self.counts[home]['terminated']+=n
        self.log.append(['terminated',u,home,n,dest])

    def dispatch(self,t,incoming):
        dispatch=super().dispatch(t,incoming)
        self.stop_log={}
        for u,home,k,n in self.notices.pop(t,[]):
            self.mail[k].append([u,home,n])
            self.counts[home]['notified']+=n
        for k,p in self.pools.items():
            period=self.override_poll.get(k,(0,self.withdrawal[k].poll_s))[1]
            reads=[]
            if not t%period:reads,self.mail[k]=self.mail[k],[]
            current=Counter()
            for u,home,n in reads:
                left=self.inflight.get(u,(None,None,0))[2]
                assert 0<=left<=n and u not in self.open
                self.counts[home]['obsolete']+=n-left
                if left:current[u]=left
            changes=[]
            for flow in p.flows:
                summary=remove(flow,current)
                for u,n,*_ in summary['removed']:
                    self.retire(u,k,n)
                    current[u]-=n
                for u,n,left in summary['draining']:current[u]-=n
                changes.append(summary)
            assert not any(current.values())
            self.stop_log[k]=dict(interval_s=period,polled=not t%period,checked=reads,
                                  pending=sum(r[2]for r in self.mail[k]),flows=changes)
        return dispatch

    def step(self):
        tick=super().step()
        b=tick['business']
        signals=[]
        for r in tick['rows']:
            k=r['site']
            r['withdrawal']=self.stop_log[k]
            for stream in r['traffic']:
                for u,n in stream['staging']['retired_transfer']:self.retire(u,k,n)
        for event in b['orders']:
            op,u,home,n=event[:4]
            if op!='timeout' or u not in self.inflight:continue
            spec=self.withdrawal[home]
            if draw(self.config.seed,home,u,'withdraw')%10000>=spec.fraction_bp:continue
            origin,dest,left=self.inflight[u]
            assert home==origin and 0<left<=n
            due=self.t+spec.notice_s
            self.notices[due].append([u,home,dest,left])
            signals.append([u,home,dest,left,due])
            self.counts[home]['requested_stop']+=left
        for k,c in self.counts.items():c['inflight']=self.admitted[k]
        b['withdrawals']=signals
        return tick
