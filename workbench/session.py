from aifactory_env import Environment
from .common import BUDGET,LIMITS,wire
from . import lab

class Session:
    def __init__(self,case):
        self.case=case
        self.e=Environment(case['world'],case['observation'],until=case['stop'],budget=BUDGET)
        self.e.advance(case['start'])
        self.D={};self.F={};self.issued=0;self.lock={};self.steps=[]
        self.publish()
    @property
    def t(self):return self.e._session.world.t
    def publish(self):
        if self.case.get('telemetry'):
            from .telemetry import publish
            publish(self.e._session,self.case['telemetry'])
    def ask(self,q):
        t=self.t
        if type(q)!=dict:q={}
        op=q.get('op')
        if op=='forecast':
            vals=[q.get(k) for k in ('low','point','high')]
            end=self.case['deadline']
            if end is None or t>end or self.lock:a={'error':'not requested, late or locked'}
            elif not all(type(n)in (int,float) and 0<=n<=1e16 for n in vals) or vals!=sorted(vals):a={'error':'numeric low <= point <= high'}
            else:
                self.lock=dict(zip(('low','point','high'),vals),at=t,condition=q.get('condition',''))
                a=dict(self.lock)
        elif self.issued>=LIMITS['requests']:a={'error':'request budget spent'}
        else:
            self.issued+=1
            if op=='python':a=lab.run(q,self.D,self.F)
            elif op=='apply' and (q.get('kind') not in self.case['actions'] or
                    (q.get('kind') in ('sync','aux','intake') and q.get('site')!=('B' if q['kind']=='sync' else 'A'))):
                a={'error':'action outside permissions'}
            elif op=='apply' and q.get('kind')=='aux' and self.case.get('order') and (
                    type(q.get('params'))!=dict or q['params'].get('rack')!=self.case['order']['rack']
                    or q['params'].get('duration')!=self.case['order']['seconds'] or t!=self.case['order']['start']
                    or type(q['params'].get('watts'))!=int or q['params']['watts']>self.case['order']['watts']):
                a={'error':'outside device order'}
            elif op=='apply' and q.get('kind')=='aux' and any(x['request'].get('op')=='apply' and x['request'].get('kind')=='aux'
                    and (x['answer'].get('accepted') or 'reservation' in str(x['answer'].get('error',''))) for x in self.steps):
                a={'error':'reservation already attempted'}
            else:
                a=wire(self.e.ask(q))
                if op=='wait' and 'error' not in a:self.publish()
                if op=='catalog':a['actions']={k:v for k,v in a['actions'].items() if k in self.case['actions']}
        tag='r'+str(len(self.D)+1)
        self.D[tag]=a
        self.steps.append(dict(ref=tag,at=t,after=self.t,request=q,answer=a))
        return tag,a
    def notice(self):
        return dict(now=self.t,remaining=LIMITS['requests']-self.issued,forecast_by=self.case['deadline'],locked=bool(self.lock))
    def settle(self):
        self.e.advance(self.case['stop'])
        self.publish()
        z=self.e.audit()
        from .accounting import check,doc
        
        v=check(doc(self.e))
        assert (v['success'],v['over_s'],v['on_time'])==(z['settled'],z['over_s'],z['on_time'])
        return wire(dict(audit=z,held_host_s=sum(sum(r['held']) for t in self.e._session.history for r in t['rows']),
            credits_spent=BUDGET['credits']-self.e._session.credits,analysis_s=BUDGET['deadline']-self.e._session.deadline,
            forecast=self.lock,requests=self.issued))

