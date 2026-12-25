"""Temporary access to idle receive memory. Already-reserved prompts remain pinned."""
import math
from .handoff import install
from .incident import Reliability


class SharedReceivers(Reliability):
    action_help={**Reliability.action_help,
        'receive_loan':'Temporary permission to use idle peer receive memory in this pool. service 0 or 1, borrow_bp 0..10000 of peer limit. 30..900 s in 30s increments. No recall of existing reservations.'}

    def __init__(self, *args, receive_gib, long_first=False, **kwargs):
        super().__init__(*args, **kwargs)
        install(self, receive_gib)
        if type(long_first)is not bool:raise ValueError('receiver order')
        self.long_first=long_first
        self.loans={}
        for p in self.pools.values():
            if long_first:p.receive_order=(1,0)
            for j,flow in enumerate(p.flows):
                if long_first:flow.receiver.long_first=True
                flow.receiver.peer=p.flows[1-j].receiver

    def schedule(self, site, kind, **params):
        if kind!='receive_loan':
            return super().schedule(site,kind,**params)
        if (site not in self.pools or set(params)!={'service','borrow_bp','duration'} or
                any(type(v)is not int for v in params.values())):
            raise ValueError('invalid lease fields')
        length,service,share=params['duration'],params['service'],params['borrow_bp']
        if not (30<=length<=900 and length%30==0 and service in (0,1) and 0<=share<=10000):
            raise ValueError('invalid lease limits')
        at=math.ceil(self.t/30)*30
        if site in self.loans and self.loans[site][1]>at:
            raise ValueError('already on loan')
        # The old permission may expire at exactly the next opening.
        token=(at,site,kind)
        if token in self.windows:
            raise ValueError('pending change')
        self.windows[token]=(at+length,(service,share))
        return dict(accepted=True,kind=kind,site=site,effective=at,expires=at+length)

    def controller(self,t):
        super().controller(t)
        for site,p in self.pools.items():
            if site in self.loans and self.loans[site][1]==t:
                service,_=self.loans.pop(site)
                p.flows[service].receiver.borrow_bp=0
                self.changes.append([site,'receive_loan_expired',t])
            key=(t,site,'receive_loan')
            if key in self.windows:
                stop,(service,share)=self.windows.pop(key)
                self.loans[site]=(service,stop)
                p.flows[service].receiver.borrow_bp=share
                self.changes.append([site,'receive_loan',dict(until=stop,service=service,borrow_bp=share)])
