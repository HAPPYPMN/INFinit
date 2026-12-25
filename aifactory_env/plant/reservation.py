"""A finite prepaid option for temporary bandwidth on a shared resource."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Option:
    resource:str
    lead_s:int
    max_bytes_s:int
    allowance_bytes:int
    def __post_init__(self):
        if self.resource not in ('network','backend') or not all(type(x)is int for x in (self.lead_s,self.max_bytes_s,self.allowance_bytes)):
            raise ValueError('option fields')
        if self.lead_s<0 or self.max_bytes_s<=0 or self.allowance_bytes<=0:raise ValueError('option limits')

@dataclass(frozen=True)
class Booking:
    sponsor:str
    submitted:int
    start:int
    stop:int
    rate:int

class Reserve:
    def __init__(self,policies):
        self.terms={};self.bank={};self.book={}
        for p in policies:
            contract=Option(**p);k=contract.resource
            if k in self.terms:raise ValueError('duplicate resource option')
            self.terms[k]=contract
            self.bank[k]=contract.allowance_bytes;self.book[k]=[]
    def public(self):
        lines=['Temporary prepaid headroom shared by all sites. Site names the sponsor. Parameters resource, bytes_s, duration (30..900 s, multiples of 30). Effective at first dispatch boundary on or after submission plus lead. Charged bytes_s times duration on acceptance. No overlapping reservations per resource.']
        for k,p in self.terms.items():
            lines.append(f'{k} lead_s={p.lead_s} max_bytes_s={p.max_bytes_s} initial_allowance_bytes={p.allowance_bytes}')
        return ' '.join(lines)
    def request(self,t,site,fields):
        if set(fields)!={'resource','bytes_s','duration'}:raise ValueError('reserve arguments')
        k=fields['resource'];v=fields['bytes_s'];d=fields['duration']
        if type(k)is not str or k not in self.terms:raise ValueError('reserve resource')
        option=self.terms[k]
        if type(v)is not int or not 1<=v<=option.max_bytes_s or type(d)is not int or not 30<=d<=900 or d%30:
            raise ValueError('reserve limits')
        start=(t+option.lead_s+29)//30*30
        if any(b.stop>start and b.start<start+d for b in self.book[k]):raise ValueError('reserve overlap')
        if self.bank[k]<v*d:raise ValueError('reserve balance')
        self.book[k].append(Booking(site,t,start,start+d,v))
        self.bank[k]-=v*d
        return dict(accepted=True,kind='reserve',site=site,resource=k,effective=start,expires=start+d,
                    bytes_s=v,charged_bytes=v*d,remaining_bytes=self.bank[k])
    def changes(self,t):
        for k,book in self.book.items():
            for b in book:
                if t==b.start or t==b.stop:
                    yield [b.sponsor,'reserve'if t==b.start else 'reserve_expired',
                           dict(resource=k,submitted=b.submitted,from_s=b.start,until=b.stop,bytes_s=b.rate)]
    def extra(self,t,k):
        return sum(b.rate for b in self.book.get(k,())if b.start<=t<b.stop)
