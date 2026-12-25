"""Optional customers that submit follow-ups only after a prior service outcome."""
from .intake import Intake
from .prefix import rows

def links(path,start,span):
    # A predecessor outside this window imposes no delay. Hierarchies are source-local.
    ids={};edges={}
    for i,row in enumerate(rows(path)):
        t=row['timestamp']
        if t<start:continue
        if t>=start+span:break
        u=row['chat_id'];parent=row['parent_chat_id']
        if u in ids or u==-1:raise ValueError('invalid source id')
        if parent in ids:edges[2*i]=ids[parent]
        ids[u]=2*i
    return edges

class Dialogue(Intake):
    """Order due dates start at release. Earliest intent and abandonment stay on the private ledger."""
    def __init__(self,*args,parents,continuation,**kwargs):
        super().__init__(*args,**kwargs)
        if continuation not in ('reply','timely'):raise ValueError('customer policy')
        self.continuation=continuation
        self.parents=dict(parents)
        roster={r[1]:(r[0],r[6],r[7])for r in self.arrivals}
        for child,parent in self.parents.items():
            if type(child)is not int or type(parent)is not int or child not in roster or parent not in roster:
                raise ValueError('missing member')
            t,k,n=roster[child];a,b,m=roster[parent]
            if (a,parent)>=(t,child) or k!=b or n!=1 or m!=1:
                raise ValueError('expected ordered single-customer turns')
        self.predecessors=set(self.parents.values())
        self.terminal={}
        self.waiting={}
        self.releases=[]

    def dispatch(self,t,incoming):
        current=[[],[]]
        journal=[]
        for stream in incoming:
            for r in stream:
                if r[1] in self.parents:self.waiting[r[1]]=r
                else:current[r[2]].append(r)
        # Propagate an abandonment down currently waiting descendants, including same-tick siblings.
        for u in sorted(self.waiting,key=lambda x:self.waiting[x][:2]):
            r=self.waiting[u]
            parent=self.parents[u]
            if parent not in self.terminal:continue
            prior=self.terminal[parent]
            if prior is None:
                self.terminal[u]=None
                journal.append([u,parent,r[0],None])
            else:
                ms=max(r[0],1000*prior)
                if ms>t*1000:raise RuntimeError('future completion')
                current[r[2]].append((ms,*r[1:]))
                journal.append([u,parent,r[0],ms])
            del self.waiting[u]
        self.releases=journal
        return super().dispatch(t,current)

    def step(self):
        tick=super().step()
        b=tick['business']
        for op,u,*_ in b['orders']:
            if u not in self.predecessors or u in self.terminal:continue
            if op in ('success','late'):self.terminal[u]=self.t
            elif op in ('rejected','late_refusal') or (op=='timeout' and self.continuation=='timely'):
                self.terminal[u]=None
        b['continuation']=dict(events=self.releases,waiting=len(self.waiting),rule=self.continuation)
        return tick

    def probe_snapshot(self):
        twin=super().probe_snapshot()
        # Unreleased customer intents are external to an isolated diagnostic.
        twin.waiting.clear()
        twin.parents.clear()
        twin.predecessors.clear()
        twin.terminal.clear()
        twin.releases=[]
        return twin
