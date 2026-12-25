"""Derive extra aggregate observations solely from past records, with the original ACL, lag, gaps and costs."""
from .interface.turnaround import TimedIntakeSession
from .interface.health import missing
from .interface.gateway import require
from .records import Warehouse,adjust,DOC

def totals(streams):
    n=hit=inputs=reused=read=write=0
    for s in streams:
        for _,m,x,h,_ in s['staging']['admissions']:
            n+=m;hit+=m*(h>0);inputs+=m*x;reused+=m*h
        read+=s['spent'][0];write+=s['spent'][4]
    return dict(admitted=n,hit_requests=hit,input_tokens=inputs,reused_tokens=reused,
        request_ratio=hit/n if n else None,token_ratio=reused/inputs if inputs else None,
        read_bytes=read,write_bytes=write)

class Session(TimedIntakeSession):
    def __init__(self,w,h,lens,*,publication=None,**kw):
        if publication and not w.industry:raise ValueError('publication needs industry profile')
        self.warehouse=Warehouse(lens,publication or {}) if w.industry else None
        super().__init__(w,h,lens,**kw)
        if self.warehouse and self.warehouse.cfg.documents:
            self.docs=list(self.docs)+[dict(key='source-'+v,domain='systems',view='inventory',text=v+' '+DOC[v],
                revision=1,valid_from=0,available_time=0) for v in self.warehouse.allowed]
        if self.modern and self.lens.access!='reader':
            guard=all(hasattr(p.ledger,'increment') for p in w.pools.values())
            rule=('峰值策略按每机 800 W 加满载增量向上预留。' if guard else '估计策略按每机 800 W 加角色增量预留，运行可能越线。')
            self.docs=list(self.docs)+[dict(key='facilities-policy',domain='power',view='meter',valid_from=0,available_time=0,revision=1,
                text='aux 为支路 AC 负载，只在当前30秒边界提交，持续时间内后续放置也必须计入。机柜有0和1两路，合计不超过49000 W。feed 的 reserved_w 是采样时支路总预留，含背景、有绝对误差，mean_w 是过去运行均值。'+rule),
                dict(key='deployment-time',domain='capacity',view='deployment',valid_from=0,available_time=0,revision=1,
                text=f'分配后30秒进入加载，就绪还取决于权重和初始化。之后路由再等{w.config.route_delay}秒。排空持续30秒。有限作业最终写完后在下一调度边界进入排空。')]
    @property
    def modern(self):
        return self.warehouse and self.warehouse.cfg.protocol==2

    def dispatch(self,q):
        wh=self.warehouse
        if wh and q['op'] in ('describe','query','fetch'):
            return wh.execute(self,q)
        if self.modern:
            if q['op'] in ('schema','read') and q.get('view') in wh.allowed:
                require(False,'partition_source: use describe(source) or query(source) and fetch(ticket)')
            if q['op']=='probe' and q.get('kind')=='feed' and self.lens.probe and self.lens.access!='reader':
                require(type(q.get('rack'))==type(q.get('branch'))==int and q['branch'] in (0,1),
                    'feed requires top-level integer rack and branch (0 or 1)')
        ans=super().dispatch(q)
        if self.modern and q['op']=='catalog':
            ans['protocol']=2
            if 'feed' in ans['instruments']:
                ans['instruments']['feed']['fields']='top-level site, rack integer, branch integer 0|1, window integer 30|60|90'
            if 'aux' in ans['actions']:
                ans['actions']['aux']='params: rack int, branch int 0|1, watts positive int, duration 30..900 multiple 30. Submit at current 30s boundary. Search aux for admission policy.'
            if wh.allowed:
                ans['source_access']='Use describe and query for sources. Use schema and read for views. Integer s labels. Fetch uses query ticket, collect uses probe ticket.'
        if wh and q['op']=='catalog' and wh.allowed:
            ans['operations']+=['describe','query','fetch']
            ans['sources']=wh.allowed
            ans['partitions']=dict(query='describe(source) gives fields. query(source,from_s?,to_s?,where?,fresh?,history?,asof?) pins end labels, closed interval, exact equality. Use wait then fetch(ticket,offset?,limit?<=100).',
                timing='Cache by exact query including explicit asof. fresh=true bypasses it. history=true includes corrections. Coverage lists [site,end,expected,received] before object filters.',
                ttl_s=wh.cfg.ttl_s,latency_s=wh.cfg.latency_s,expiry_s=wh.cfg.expiry_s)
            ans['actions']['capacity']='floor hosts within current quota, prefill_share [0.1,0.9], duration 30s multiples through 900s at least 60s + route delay. Cold start may outlast this duration.'
        return ans

    def refresh(self):
        super().refresh()
        if self.warehouse:
            adjust(self)
            self.warehouse.refresh(self.history)
        if self.lens.access=='reader':return
        name='cache_account'
        self.catalog[name]='按实际入场统计。request_ratio 是至少命中一个前缀的请求占比，token_ratio 是复用输入 Token 占比。读写按本窗实际消耗字节，不保证来自本窗入场组。'
        self.tables[name]=[]
        field='site' if self.lens.schema=='A'else 'cluster'
        for source in self.tables['cache']:
            site=source[field]
            keys=(field,'service','qid','valid_from','valid_to','event_time','available_time','observation_time',
                  'quality','window_s','revision','source')
            row={k:source[k]for k in keys if k in source}
            selection=self.history[row['valid_from']:row['valid_to']]
            streams=(s for tick in selection for p in tick['rows']if p['site']==site
                     for j,s in enumerate(p['traffic']) if self.lens.spatial=='site' or j==row['service'])
            row.update(totals(streams))
            if row['quality']=='missing':missing(row)
            self.tables[name].append(row)

