from .session import Session as Base
from .common import LIMITS

class Session(Base):
    """Project the existing per-lane counters onto already published windows only."""
    def publish(self):
        super().publish()
        s=self.e._session
        if s.lens.access=='reader' or 'transport' not in s.tables:return
        s.catalog['transport']+=' primary_limit_bytes、secondary_limit_bytes 是当窗各通道逐秒容量之和（字节）。'
        for r in s.tables['transport']:
            idx='AB'.index(r['site'])
            for col,n in [('primary','primary'),('secondary','spare')]:
                r[col+'_limit_bytes']=None if r['quality']=='missing' else sum(t['rows'][idx]['condition'][n] for t in s.history[r['valid_from']:r['valid_to']])
    def ask(self,q):
        if isinstance(q,dict) and q.get('op')=='apply' and self.issued<LIMITS['requests']:
            violation=q.get('site')!=self.case['site']
            if q.get('kind')=='reserve' and any(x['request'].get('kind')=='reserve' and x['answer'].get('accepted') for x in self.steps):violation=True
            if violation:
                tag='r'+str(len(self.D)+1);a={'error':'outside authorized site or one reservation already accepted'}
                self.issued+=1;self.D[tag]=a
                self.steps.append(dict(ref=tag,at=self.t,after=self.t,request=q,answer=a))
                return tag,a
        return super().ask(q)

