import json,re
from collections import Counter
from .common import BUDGET,wire,digest,pack
from .accounting import totals
from . import directory as old

class Desk(old.Desk):
    def __init__(self,c):
        super().__init__(c)
        self.use=Counter()
        self.keys={}
        self.restored=None

    def ask(self,q):
        if type(q)!=dict or type(q.get('op'))!=str:q={'op':'invalid'}
        op=q['op']
        x=self.e._session
        # The sealed gateway supports pages of 500, samples of 90s and one RPC.
        # Its counters are request-local scratch space. Never compare accrued use.
        n=self.issued
        self.issued=0
        for k,v in BUDGET.items():setattr(x,k,v)
        try:
            key=q.get('request_id') if op=='apply' else None
            if op=='history':
                off,limit=q.get('offset',0),q.get('limit',100)
                if type(off)!=int or type(limit)!=int or off<0 or not 1<=limit<=500:
                    return self.local(q,dict(error='offset>=0, limit 1..500'))
                rows=[dict(ref=z['ref'],at=z['at'],request=z['request']) for z in self.steps[off:off+limit]]
                return self.local(q,dict(rows=rows,next=off+limit if off+limit<len(self.steps) else None))
            if key is not None:
                if not isinstance(key,str) or not key:return self.local(q,dict(error='invalid request_id'))
                if key in self.keys:
                    ref,sha=self.keys[key]
                    return self.local(q,dict(original=ref,result=self.D[ref]) if digest(q)==sha else dict(error='request_id conflict'))
            if op=='python' and self.restored is not None:
                self.F,self.restored=self.restored['files'],None
                return self.local(q,self.saved_answer)
            req={k:v for k,v in q.items() if k!='request_id' or op!='apply'}
            tag,a=super().ask(req)
            self.steps[-1]['request']=q
            if key is not None:self.keys[key]=(tag,digest(q))
            a.pop('remaining',None)
            if op=='catalog' and 'views' in a:
                a.pop('budget',None)
                a['operations'].append('history')
                a['wait']['effect']='Advance simulated time, including controllers and pending operations.'
                a['turnaround']['scope']='Independent tests freeze present conditions and exclude future arrivals. Analysis is metered per test.'
            if a.get('error') in ('budget','row_budget','request budget spent'):
                raise AssertionError('RPC adapter incompatible with new operation')
            if op=='python' and len(a.get('stdout',''))>=16000:a['display_limit_reached']=True
            return tag,a
        finally:
            self.issued+=n
            self.use.update({k:v-getattr(x,k) for k,v in BUDGET.items()})

    def settle(self):
        out=super().settle()
        out.update(credits_spent=self.use['credits'],analysis_s=self.use['deadline'],
                   read_rows=self.use['rows'],statistics=totals(self.e._session.history))
        return out

def strict(raw):
    if not isinstance(raw,str):raise ValueError
    raw=raw.strip()
    if raw.startswith('```') and raw.endswith('```'):raw=re.sub(r'^```(?:json)?\s*','',raw[:-3])
    def distinct(pairs):
        if len(dict(pairs))!=len(pairs):raise ValueError
        return dict(pairs)
    obj=json.loads(raw,object_pairs_hook=distinct)
    pack(obj).encode()
    if type(obj)!=dict:raise ValueError
    return obj

def parse(msg):
    native=msg.get('tool_calls') or []
    if native:
        entries=[]
        for item in native:
            fn=item['function']
            if fn['name']!='factory':raise ValueError
            entries.append(strict(fn['arguments']))
    else:entries=[strict(msg['content'])]
    calls=[]
    for obj in entries:
        if 'calls' in obj:
            if set(obj)!={'calls'} or type(obj['calls'])!=list or not obj['calls']:raise ValueError
            calls.extend(obj['calls'])
        elif 'op' in obj:calls.append(obj)
        elif 'values' in obj:calls.append(dict(obj,op='submit'))
        else:
            if not obj or set(obj)-{'forecast','final'}:raise ValueError
            if 'forecast' in obj:calls.append(dict(obj['forecast'],op='forecast'))
            if 'final' in obj:calls.append(dict(obj['final'],op='submit'))
    if not calls:raise ValueError
    for i,q in enumerate(calls):
        if not isinstance(q,dict) or type(q.get('op'))!=str:raise ValueError
        if q['op']=='submit' and (i!=len(calls)-1 or type(q.get('values'))!=dict):raise ValueError
    return calls

def feedback(s,msg,steps,note):
    receipts=[]
    for step in steps:
        a=old.preview(step,s.display)
        if len(pack(a))>7000:a=dict(preview=pack(a)[:6900],truncated=True,full='D')
        receipts.append([step['ref'],a])
    info=dict(t=s.t,watermark=s.watermark,forecast=s.lock,receipts=receipts)
    if s.case['actions']:
        info.update(forecast_by=s.case['deadline'],accepted=[r['ref'] for r in s.steps if r['request']['op']=='apply' and r['answer'].get('accepted')])
    if note:info.update(notice=note)
    tc=msg.get('tool_calls') or []
    if not tc:return [dict(role='user',content=pack(info))]
    return [dict(role='tool',tool_call_id=v['id'],content=pack(info) if not i else '本轮回执合并于首项') for i,v in enumerate(tc)]

