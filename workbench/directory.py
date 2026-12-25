from .portal import Session,ACTION
from .registry import Directory
from .common import pack,wire

class Desk(Session):
    def publish(self):
        super().publish()
        self.directory.install(self.e._session)
    def __init__(self,c):
        self.display='open'
        self.directory=Directory(**c['directory'])
        self.replica=c.get('replica',0)
        super().__init__(c)
    @property
    def watermark(self):
        return self.t//self.replica*self.replica if self.replica else self.t
    def local(self,q,a):
        self.issued+=1
        tag='r'+str(len(self.D)+1)
        self.D[tag]=a
        self.steps.append(dict(ref=tag,at=self.t,after=self.t,request=q,answer=a))
        return tag,a
    def ask(self,q):
        op=q.get('op')if isinstance(q,dict)else None
        if self.issued>=108:return super().ask(q)
        x=self.e._session
        if op=='lookup':
            site=q.get('site');end=q.get('end')
            if self.directory.disclosure!='escrow' or x.lens.access=='reader' or not x.lens.probe or 'rolepod'not in x.tables:
                return self.local(q,dict(error='未授权的签名核验'))
            if set(q)!={'op','site','end'} or site not in ('A','B') or type(end)!=int or end<30 or end>self.t or end%30:
                return self.local(q,dict(error='需要站点和已关窗的30秒窗末 end'))
            if x.credits<9 or x.deadline<15 or x.calls<1 or x.rows<2:return self.local(q,dict(error='budget'))
            x.credits-=9;x.deadline-=15;x.calls-=1;x.rows-=2
            x._sequence+=1
            ticket='sample-'+str(x._sequence)
            data=dict(source='rolepod',rows=list(self.directory.snapshot(site,end,True)))
            x._instruments[ticket]=(self.t,self.t+15,data)
            return self.local(q,dict(ticket=ticket,sampled_at=self.t,available_time=self.t+15))
        if op in ('read','schema','search','query') and self.replica:
            stamp=q.get('asof',self.watermark)
            if type(stamp)!=int or not 0<=stamp<=self.t:return self.local(q,dict(error='asof 越界'))
            issued=dict(q,asof=min(stamp,self.watermark))
            if op in ('read','query') and type(q.get('to_s',self.t))==int and q.get('to_s',self.t)<=self.t:
                issued.update(to_s=min(q.get('to_s',self.t),issued['asof']))
            tag,a=super().ask(issued)
            self.steps[-1]['request']=q
            a.update(replica_asof=issued['asof'])
            return tag,a
        tag,a=super().ask(q)
        if op=='catalog' and 'views'in a:
            a['registry']=self.directory.disclosure
            if a['registry']=='escrow':
                a['operations'].append('lookup')
                a['instruments']['lookup']=dict(scope='site,end 核验单个关窗的签名归属，取回用 collect',cost=9,delay_s=15)
        return tag,a

def preview(step,mode):
    a=step['answer'];q=step['request'];op=q['op']
    if 'error'in a:
        fix={'time':'查询上限不能超过当前时刻，整批台账注意watermark。','field':'检查 schema 的可用字段。','fields':'分区查询参数见系统说明，不支持 columns 或 limit。','not_ready':'wait 至票据 available_time 再取。','forbidden_or_unknown':'查目录确认属于视图还是分区。'}
        return dict(a,hint=fix.get(a.get('error'),''))
    if op=='catalog':
        return dict(views=a['views'],sources=a['sources'],registry=a['registry'],instruments=a['instruments'],actions=a['actions'],partitions=a['partitions'])
    if op=='python':
        return dict(a,stdout=a.get('stdout','')[:2800],truncated=len(a.get('stdout',''))>2800)
    if 'rows' not in a:return {k:v for k,v in a.items() if k not in ('id','remaining')}
    rows=a['rows']
    info={k:v for k,v in a.items()if k not in ('rows','id','remaining')}
    if not rows:return dict(info,rows=[])
    meta={'valid_from','valid_to','observation_time','source','window_s','quality','available_time'}
    keys=[k for k in rows[0]if k not in meta or k in (q.get('columns') or []) or k=='quality' and any(x.get(k)!='observed'for x in rows)]
    part=[];length=0
    for r in rows:
        vals=[r.get(k) for k in keys];length+=len(pack(vals))
        if part and length>1100:break
        if mode=='digits':
            vals=[format(value,',') if type(value)==int and abs(value)>=1000000 else value for value in vals]
        part.append(vals)
    return dict(info,columns=keys,preview=part,rows_in_D=len(rows))

