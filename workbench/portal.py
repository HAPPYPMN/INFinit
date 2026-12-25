import json,re,hashlib,copy,math
from .capacity import Session as Parent
from . import lab
from .common import BUDGET,LIMITS,wire,pack

HORIZON=LIMITS
ACTION={
'capacity':'floor:int>=4, prefill_share:number 0.1..0.9, duration:int。推理最少主机数及预填充份额，有效期至少60秒加路由延迟。不会保证实际就绪。',
'aux':'rack:int, branch:int 0|1, watts:int>0, duration:int。机柜支路负载。仅当下的30秒边界发起。',
'intake':'rate:int>=0, duration:int。每秒新增签入上限，不结转，不可重叠。',
'reserve':'resource:str network|backend, bytes_s:int>0, duration:int。共享资源预付预约，生效提前量和额度见catalog。',
'stripe':'secondary_bp:int 0..10000, duration:int。副路分流万分比，余下走主路，任一路先满都可能卡住传输。',
'quarantine':'version:int>0, duration:int。暂禁向已知版本新派发，既有请求不动，不改控制器决议。',
'rollout':'share_bp:int 0..10000, duration:int。后续新试用开局的候选比例，0暂停，当前试用比例不变。',
'routing':'diverted_bp:int 0..10000, max_miss:number 0..1, duration:int。本地失效时切至对站的比例及对站违约保护阈值。',
'sync':'period_s:int, duration:int。在绝对时间的周期倍数同步行为版本，不可重叠。',
'handover':'count:int>0。移交备用主机，完成检查才进入调度。一站同时一批。',
'lending':'limit:int>=0, duration:int。新借用半卡额度上限，已借的不收回。',
'recall':'job:str, attempt:int>0, hold_s:int。复核指定借用作业及尝试号，符合条件才收回，排空后释放。',
'receive_loan':'service:int 0|1, borrow_bp:int 0..10000, duration:int。允许借用本池另一服务空闲接收区，已占用不强制收回。',
'poll':'interval_s:int 1..30, duration:int。按绝对时间周期检查客户撤回通知。'}

FIELDS={k:{m[0]:m[1]for m in re.findall(r'(\w+):(int|number|str)',v)}for k,v in ACTION.items()}

def apply_error(s,q):
    c=s.case;k=q.get('kind');site=q.get('site')
    if not isinstance(k,str)or k not in c['actions']or site not in c.get('sites',[c['site']]):return '超出岗位变更权限'
    if site not in c.get('by_action',{}).get(k,['A','B']):return '该操作不在本站授权范围'
    p=q.get('params')
    if not isinstance(p,dict)or set(p)!=set(FIELDS[k]):return 'params 须恰好含 '+ACTION[k]
    for field,typ in FIELDS[k].items():
        if type(p[field])not in {'number':(int,float),'int':(int,),'str':(str,)}[typ]:return '参数类型 '+ACTION[k]
    if k=='reserve' and any(x['request'].get('op')=='apply'and x['request'].get('kind')==k and x['answer'].get('accepted')for x in s.steps):return '该工单的临时预约已使用'
    if k=='aux':
        order=c['order']
        if s.t!=order['start'] or p['duration']!=order['seconds']or p['rack']!=order['rack'] or not 0<p['watts']<=order['watts']or p['branch'] not in (0,1):return '与工单的目标柜、时段、支路或允许功率不符'
        if any(x['request'].get('op')=='apply'and x['request'].get('kind')==k and (x['answer'].get('accepted')or 'reservation'in str(x['answer'].get('error')))for x in s.steps):return '本工单已进入一次实体准入'

def reject_future(a,t):
    for r in a.get('rows',[]):
        for key in ('event_time','observation_time','available_time','available','end'):
            if type(r.get(key))in (int,float) and r[key]>t:raise AssertionError(('unclosed row',key,t))
        if 'available'in r and isinstance(a.get('asof'),int):assert r['available']<=a['asof']

class Session(Parent):
    def __init__(self,c):
        super().__init__(c)
        a=self.e._session
        bulletin=c.get('bulletin')
        if bulletin:
            a.docs=list(a.docs)+[dict(key=bulletin['key'],text=bulletin['text'],domain='dispatch',view='inventory',
                                    valid_from=0,available_time=0,revision=1)]
    def ask(self,q):
        if type(q)!=dict or type(q.get('op'))!=str:q={'op':'invalid'}
        t=self.t;op=q['op']
        if op=='forecast':return super().ask(q)
        if self.issued>=HORIZON['requests']:return super().ask(q)
        self.issued+=1;err=apply_error(self,q) if op=='apply' else None
        if err:a={'error':err}
        elif op=='python':
            a=lab.run(q,self.D,self.F)
        elif op=='memo':
            note=q.get('text')
            a={'text':note} if type(note)is str and len(note)<=600 else {'error':'memo text must be <=600 characters'}
        else:
            a=wire(self.e.ask(q))
            if op=='wait'and 'error'not in a:self.publish()
            if op=='catalog'and 'error'not in a:
                a['actions']={k:ACTION[k]+' '+a['actions'][k]for k in self.case['actions']}
                a['work_orders_index']=[self.case['bulletin']['key']] if 'bulletin'in self.case else []
                a['operations']+=['forecast','memo','submit']
                if not a['actions']:a['operations']=[v for v in a['operations']if v!='apply']
            if op in ('read','fetch','search'):reject_future(a,self.t)
            if op=='apply'and 'error'in a:a['parameters']=ACTION.get(q.get('kind'),'')
        tag='r'+str(len(self.D)+1)
        self.D[tag]=a
        self.steps.append(dict(ref=tag,at=t,after=self.t,request=q,answer=a))
        return tag,a

