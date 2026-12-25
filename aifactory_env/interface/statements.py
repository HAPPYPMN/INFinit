"""Optional account statements over the observed business journal, isolated from control and scoring."""
from collections import Counter
from dataclasses import dataclass,asdict
from .projection import stable
from .turnaround import TimedIntakeSession

@dataclass(frozen=True)
class StatementPolicy:
    width:int=30
    delay:int=0
    def __post_init__(self):
        if type(self.width)is not int or type(self.delay)is not int or self.width<=0 or self.delay<0:
            raise ValueError('statement clock')

def project(history,accepted,lens,policy):
    if not history or lens.access=='reader':return []
    width=policy.width
    contracts={k:c['deadline_s']for k,c in history[0]['business']['contracts'].items()}
    own={};count=Counter()
    for t,tick in enumerate(history):
        biz=tick['business']
        if tick['end']!=t+1 or {k:c['deadline_s']for k,c in biz['contracts'].items()}!=contracts:
            raise ValueError('requires a contiguous second clock and a stable account term')
        for op,uid,key,n,*extra in biz['orders']:
            if op=='order':
                if uid in own:raise ValueError('duplicate')
                own[uid]=(key,t//width,'incremental'if uid in accepted else 'existing')
            if op in ('order','success','timeout','rejected'):
                source=own[uid]
                if source[0]!=key:raise ValueError('origin')
                count[source,op]+=n
    site='site'if lens.schema=='A'else 'cluster'
    rows=[]
    for k,deadline in contracts.items():
        for b in range(width,len(history)-deadline+1,width):
            for segment in ('existing','incremental'):
                source=(k,b//width-1,segment)
                fields={op:count[source,op]for op in ('order','success','timeout','rejected')}
                if fields['order']!=sum(fields[o]for o in ('success','timeout','rejected')):
                    raise ValueError('unclosed bucket')
                quality='observed'
                if int(stable(['statements',k,segment,b,width])[:12],16)/16**12>=lens.reliability:
                    fields=dict.fromkeys(fields);quality='missing'
                close=b+deadline
                rows.append(dict(event_time=close,observation_time=close+1,available_time=close+1+lens.lag+policy.delay,
                    valid_from=b-width,valid_to=b,window_s=width,revision=1,quality=quality,source='simulated',
                    segment=segment,**{site:k},**fields))
    return sorted(rows,key=lambda r:(r['event_time'],r[site],r['segment']))

class StatementSession(TimedIntakeSession):
    def __init__(self,*args,statements=None,**kw):
        if statements is not None and not isinstance(statements,StatementPolicy):raise ValueError('statement policy')
        self.statements=statements
        super().__init__(*args,**kw)
    def refresh(self):
        super().refresh()
        if self.statements is None or 'intake'not in self.catalog:return
        self.tables['statements']=project(self.history,self.world.signed_ids,self.lens,self.statements)
        self.catalog['statements']=(
            '按原属客户和首次派发窗口 [valid_from, valid_to) 的结算账。segment 为 existing 或 incremental。'
            'order、success、timeout、rejected 均按份数。迟到不再结算。event_time 是窗口上界加合同等待秒数，'
            '筛选时间按 event_time。全窗口关账后发布，未发布不等于没有业务。')
    def dispatch(self,q):
        z=super().dispatch(q)
        if q['op']=='catalog'and 'statements' in self.catalog:z['statements']=asdict(self.statements)
        return z
