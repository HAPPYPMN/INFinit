"""Independent partition publishers and snapshot queries. No call into a controller."""
from dataclasses import dataclass,field
from .interface.gateway import require
from .interface.projection import stable
import math

DOC={
 'monitor':'每30秒采样，每张卡在窗中活动率的均值，百分数 0..100。整机同角色按角色池负载估算，半卡作业按实际槽和推进量分摊，含启动与排空负载。peak 是卡均值的最大值。',
 'capacity':'每30秒一次。每台机器和 monitor 同口径的 avg、peak 原始计数使用 pct / 1024。初版窗口可能只收到部分卡，以 sample_cards 为准。低活动不代表有权收回。',
 'period':'每120秒一次。按资产合并4个短窗后计算各卡平均与最忙卡，0..1 比例。不能直接叠加短窗 peak，不能套用短窗倍率。',
 'mapping':'asset 与 endpoint 的双向关系仅在本行 [start,end) 成立。地址可以复用。按同站点、有效期和对象匹配。缺行表示未知。',
 'scheduler':'窗末持有快照。free_halves 是物理空槽，不保证供电、CPU 或同域成组可用。owner 项依次为租约或作业#尝试、角色或租户、状态、半卡位掩码、是否有资格申请回收。只有借用超额且可中断的作业才可能被收回，实际执行要重验。整机独占时 CPU 余量不适用。',
 'supply':'备用是已安装、上电但未移交调度的主机。transferred 是累计移交。窗内变更由 tick 和事件组成，含回收复核。新服务实例在加载期间逐步读出并传输权重，随后等待就绪门槛与路由。移交、申请、就绪、承流不能相加。',
 'supervisor':'控制器在开窗时消费内部信号，signal.at 是其采样窗末。null 表示无合格消息。received 指本窗末消息有没有送进控制器订阅，Agent 视图不改变订阅。',
 'learning':'持续后训练。生成、验证、过期按样本计，work 与 checkpoint 是窗末工作单位。缩组丢失单列，checkpoint 只在写完后推进。同步只更改后续生成的行为版本。',
 'pipeline':'按租约归属列出本窗权重取数和发送量。读取占共享存储，发送占共享网络。上一秒已读的字节才能发送。释放或排空会取消未完成启动。',
}
SCHEMA={
 'monitor':'endpoint cards_pct avg peak',
 'capacity':'asset avg peak sample_cards',
 'period':'asset avg peak',
 'mapping':'asset endpoint host',
 'scheduler':'host pool cores_left free_halves owner',
 'supply':'standby transferred changes boot_read_bytes boot_sent_bytes',
 'supervisor':'received decisions',
 'learning':'generated verified expired consumed discarded work checkpoint lost version behaviour durable_version sync_s',
 'pipeline':'lease read_bytes sent_bytes'
}
LAGS={'mapping':12,'capacity':8,'scheduler':4,'monitor':1,'period':15,'supply':4,'learning':1,'supervisor':5,'pipeline':3}

@dataclass(frozen=True)
class Publication:
    protocol:int=2
    sources:list=field(default_factory=lambda:list(DOC))
    lags:dict=field(default_factory=dict)
    late_bp:int=2000
    repair_s:int=35
    rotate_s:int=180
    ttl_s:int=45
    latency_s:int=3
    expiry_s:int=180
    documents:bool=True
    def __post_init__(self):
        if (self.protocol not in (1,2) or not isinstance(self.sources,list) or len(set(self.sources))!=len(self.sources)
            or (set(self.sources)|set(self.lags))-DOC.keys() or type(self.documents)!=bool
            or any(type(x)!=int or x<0 for x in [*self.lags.values(),self.late_bp,self.repair_s,
                self.rotate_s,self.ttl_s,self.latency_s,self.expiry_s]) or self.late_bp>10000 or
            self.rotate_s%30 or not self.repair_s or self.expiry_s<=self.latency_s):
            raise ValueError('publication settings')

def fraction(*key):
    return int(stable(key)[:12],16)/16**12

class Warehouse:
    def __init__(self,lens,options):
        self.lens=lens
        self.cfg=c=Publication(**options)
        self.allowed=[v for v in c.sources if lens.access!='reader' and
                      (lens.spatial=='service' or v in ('supply','supervisor','learning'))]
        self.store={v:[] for v in self.allowed}
        self.through=0
        self.cache={}
        self.tickets={}
        self.serial=0

    def describe(self,v):
        return dict(fields='site start end available revision '+SCHEMA[v],
            window_s=120 if v=='period' else 30,
            lag_s=self.cfg.lags.get(v,LAGS[v])+self.lens.lag,
            definition=DOC[v] if self.cfg.documents else None,version='1')

    def refresh(self,h):
        for end in range(self.through+30,len(h)+1,30):
            for idx,last in enumerate(h[end-1]['rows']):
                rows=[t['rows'][idx] for t in h[end-30:end]]
                site=last['site']
                layer=last['operations']
                frame=layer['frame']
                size=len(frame)
                rot=(end-1)//self.cfg.rotate_s if self.cfg.rotate_s else 0
                def put(v,**cols):
                    if v not in self.store:return
                    width=120 if v=='period' else 30
                    base=dict(site=site,start=end-width,end=end,
                        available=end+self.cfg.lags.get(v,LAGS[v])+self.lens.lag,revision=1)
                    ident=cols.get('asset',cols.get('endpoint',cols.get('host',cols.get('lease',site))))
                    missing=fraction(site,v,end,ident,'gap')>=self.lens.reliability
                    late=fraction(site,v,end,ident,'late')<self.cfg.late_bp/10000
                    row=dict(**base,**cols)
                    revised=None
                    if missing:row=None
                    elif late and v in ('capacity','mapping'):
                        revised=dict(row,revision=2,available=base['available']+self.cfg.repair_s)
                        if v=='mapping':row=None
                        else:
                            row.update(sample_cards=4,avg=sum(cards[:4])*100/4096,peak=max(cards[:4])*100/1024)
                    self.store[v].append((base,row,revised))
                for i,node in enumerate(frame):
                    asset=stable(['asset',node['host']])[:14]
                    ep=f'{site}-addr-{(i+rot)%size}'
                    cards=node['cards']
                    pct=[100*x for x in cards]
                    put('monitor',endpoint=ep,cards_pct=pct,avg=sum(pct)/8,peak=max(pct))
                    put('capacity',asset=asset,avg=sum(pct)/8192,peak=max(pct)/1024,sample_cards=8)
                    put('mapping',host=node['host'],asset=asset,endpoint=ep)
                    owners=node['reservations']
                    put('scheduler',host=node['host'],pool=node['pool'],cores_left=node['cores_left'],
                        free_halves=16-sum(bin(v[3]).count('1') for v in owners),owner=owners)
                    if not end%120:
                        series=[h[n-1]['rows'][idx]['operations']['frame'][i]['cards'] for n in range(end-90,end+1,30)]
                        means=[sum(x)/4 for x in zip(*series)]
                        put('period',asset=asset,avg=sum(means)/8,peak=max(means))
                moves={}
                for r in rows:
                    for lease,x,y in r['operations']['transfers']:
                        m=moves.setdefault(lease,[0,0])
                        m[0]+=x
                        m[1]+=y
                for u,(x,y) in moves.items():put('pipeline',lease=u,read_bytes=x,sent_bytes=y)
                put('supply',standby=layer['standby'],transferred=layer['transferred'],
                    changes=[[r['start'],ev] for r in rows for ev in r['operations']['changes']],
                    boot_read_bytes=sum(v[0] for v in moves.values()),boot_sent_bytes=sum(v[1] for v in moves.values()))
                put('supervisor',received=layer['received'],decisions=[d for r in rows for d in r['operations']['decisions']])
                put('learning',**{k:sum(r['job'][k] for r in rows) for k in ('generated','consumed','lost')},
                    **{k:sum(r['job']['reward'][k] for r in rows) for k in ('verified','expired')},
                    discarded=sum(r['job']['discard'] for r in rows),
                    **{k:last['job'][k] for k in ('work','checkpoint','version','behaviour','durable_version')},
                    sync_s=layer['sync_s'])
            self.through=end

    def execute(self,s,q):
        t=s.world.t
        op=q['op']
        c=self.cfg
        for key,entry in list(self.tickets.items()):
            if t>entry['expires']:del self.tickets[key]
        for key,(at,_) in list(self.cache.items()):
            if t-at>=c.ttl_s:del self.cache[key]
        require(s.credits>=s.lens.price,'budget')
        if op=='fetch':
            require(set(q)<={'op','ticket','offset','limit'} and q.get('ticket') in self.tickets,'ticket_or_expired')
            x=self.tickets[q['ticket']]
            require(t>=x['ready'],'not_ready')
            start=q.get('offset',0)
            limit=q.get('limit',25)
            require(type(start)==type(limit)==int and start>=0 and 1<=limit<=100,'page')
            rows=x['rows'][start:start+limit]
            require(len(rows)<=s.rows,'row_budget')
            s.rows-=len(rows)
            s.credits-=s.lens.price
            return dict(rows=rows,asof=x['asof'],source=x['source'],count=len(x['rows']),
                next=start+limit if start+limit<len(x['rows']) else None,coverage=x['coverage'])
        v=q.get('source')
        require(v in self.allowed,'forbidden_or_unknown')
        if op=='describe':
            require(set(q)=={'op','source'},'fields')
            s.credits-=s.lens.price
            return self.describe(v)
        require(set(q)<={'op','source','from_s','to_s','where','asof','fresh','history'},'fields')
        at=q.get('asof',t)
        lo,hi=q.get('from_s',0),q.get('to_s',at)
        require(type(lo)==type(hi)==type(at)==int and 0<=lo<=hi<=at<=t,'time')
        where=q.get('where',{})
        require(type(where)==dict and set(where)<=set(self.describe(v)['fields'].split()),'where')
        require(all(type(q.get(k,False))==bool for k in ('fresh','history')),'boolean')
        key=stable({k:x for k,x in q.items() if k!='fresh'})
        hit=key in self.cache and not q.get('fresh',False)
        if hit:_,result=self.cache[key]
        else:
            coverage={}
            rows=[]
            for base,first,second in self.store[v]:
                if base['available']>at or not lo<=base['end']<=hi or where.get('site',base['site'])!=base['site']:continue
                counts=coverage.setdefault((base['site'],base['end']),[0,0])
                counts[0]+=1
                versions=[r for r in (first,second) if r and r['available']<=at]
                if versions:counts[1]+=1
                for r in versions if q.get('history') else versions[-1:]:
                    if all(r[k]==val for k,val in where.items()):rows.append(r)
            result=dict(source=v,asof=at,rows=rows,coverage=[[k,n,*a] for (k,n),a in coverage.items()])
            self.cache[key]=t,result
        s.credits-=s.lens.price
        ready=t+(0 if hit else c.latency_s)
        self.serial+=1
        name='query-'+str(self.serial)
        self.tickets[name]=dict(result,ready=ready,expires=t+c.expiry_s)
        return dict(ticket=name,available_time=ready,expires=t+c.expiry_s,cached=hit,asof=result['asof'])

def adjust(s):
    """Reconcile the inherited summaries without rewriting any stock events."""
    field='site' if s.lens.schema=='A' else 'cluster'
    indexes={k:i for i,k in enumerate(s.world.pools)}
    for view in ('backend','production','placement'):
        for item in s.tables.get(view,()):
            if item['quality']=='missing':continue
            rows=[x['rows'][indexes[item[field]]] for x in s.history[item['valid_from']:item['valid_to']]]
            if view=='backend':item['written_bytes']-=sum(r['flush'][-2] for r in rows)
            if view=='production':item['transfer_bytes']=sum(sum(r['grant'][4:-2]) for r in rows)
            if view=='placement':
                item['reserved']=rows[-1]['operations']['standby']
                item['free']=s.world.pools[item[field]].n-item['reserved']-item['held']
    s.catalog.update({k:s.catalog[k]+note for k,note in {
        'inventory':' reserved 是开局登记，不追溯更改。','placement':' free 计移交后未整机占用者，含可能被隔离者。部分占用主机算入 held。',
        'production':' transfer_bytes 仅含有限作业集合通信。','control':' debt 是信号源读数，实际订阅见 supervisor。'
    }.items() if k in s.catalog})
