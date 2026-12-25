import math,json
from .office import Office
from .directory import Desk as Legacy
from .desk import parse,strict,feedback as standard
from .common import wire,pack,digest

def forecast(q):
    def interval(obj,signed=False):
        if type(obj)!=dict:raise ValueError
        a=[obj[k]for k in ('low','point','high')]
        if not all(type(x)in (float,int) and math.isfinite(x)and (signed or x>=0)for x in a) or a!=sorted(a):raise ValueError
        if type(obj.get('censored',False))!=bool:raise ValueError
        return {k:obj[k]for k in ('point','low','high','censored')if k in obj}
    v=interval(q)
    for field in ['baseline','delta']:
        if q.get(field)!=None:v[field]=interval(q[field],field=='delta')
    if 'plan'in q:
        if type(q['plan'])!=list or any(type(a)!=dict for a in q['plan']):raise ValueError
        v['plan']=q['plan']
    v['condition']=q.get('condition','')
    return v

class Study(Office):
    def __init__(self,c,mode='open',eager=False):
        self.versions=[];self.applied=[]
        super().__init__(c,mode,eager)
    def local(self,q,a):
        if q.get('op') in ('python','forecast'):return Legacy.local(self,q,a)
        return super().local(q,a)
    def ask(self,q):
        if type(q)!=dict or type(q.get('op'))!=str:q={'op':'invalid'}
        if q['op']=='forecast':
            if q.get('region',self.home)!=self.home or self.case['deadline'] is None or self.t>self.case['deadline']:
                return self.local(q,dict(error='不在岗位预测范围或已过预测时刻'))
            try:v=forecast(q)
            except (KeyError,ValueError,TypeError,OverflowError):
                return self.local(q,dict(error='各预测需要有限数值 low <= point <= high，仅 delta 可为负。plan 如提供须为操作字典数组。'))
            v.update(at=self.t,version=len(self.versions)+1,after_actions=list(self.applied))
            self.versions.append(v)
            if not self.applied:self.lock=v
            return self.local(q,dict(v,ex_ante=not self.applied))
        if q['op']=='sql' and ('regions'in q and type(q['regions'])is list and any(type(x)!=str for x in q['regions'])):
            return self.local(q,dict(error='regions 为地域名数组或 *'))
        n=len(self.steps)
        try:
            tag,a=super().ask(q)
        except (KeyError,ValueError,IndexError,TypeError,OverflowError,AttributeError):
            if q['op']not in ('assets','api','metric','kb','regions','sql') or len(self.steps)!=n:raise
            return self.local(q,dict(error='无效查询类型或数字范围，检查接口说明'))
        if q['op']=='apply' and a.get('accepted'):self.applied.append(tag)
        return tag,a
    def settle(self):
        z=super().settle()
        z.update(forecasts=self.versions,accepted_refs=self.applied,tool_count=len(self.steps))
        return z

def feedback(s,msg,steps,note):
    answer=standard(s,msg,steps,note)
    a=json.loads(answer[0]['content'])
    a['history_size']=len(s.steps)
    if s.lock:
        a['forecast']={k:v for k,v in s.lock.items() if k in ('at','version','point','low','high')}
    if s.versions:a['last_forecast_version']=len(s.versions)
    if s.t==s.case['stop']:a['status']='已到业务结算时刻。仍可查已公布数据、计算及交接。'
    answer[0]['content']=pack(a)
    return answer

def decode(msg):
    if not msg.get('tool_calls'):
        obj=strict(msg.get('content'))
        if 'final' in obj and 'checks' in obj and isinstance(obj['final'],dict):
            if 'checks' in obj['final'] and obj['final']['checks']!=obj['checks']:raise ValueError
            obj['final']['checks']=obj.pop('checks')
            msg=dict(content=pack(obj))
    return parse(msg)

def handle(s,msg,finish):
    if finish in ('length','max_tokens','incomplete'):
        return None,'本次输出被服务端截断，本批未执行。保留先前的回执与文件，分段发完整请求。'
    try:calls=decode(msg)
    except (ValueError,KeyError,TypeError,RecursionError,AttributeError):
        return None,'本批未执行。请发完整 factory calls 数组，每项含 op。交接时最后一项 submit 含 values 字典。'
    for q in calls:
        if q['op']=='submit':return {k:v for k,v in q.items() if k!='op'},''
        s.ask(q)
    return None,''

def process(s,ans,stored=None):
    start=len(s.steps)
    msg=ans['message']
    if stored and stored.get('notebooks') is not None:
        it=iter(stored['notebooks'])
    notebooks=[]
    ask=s.ask
    def capture(q):
        py=q['op']=='python'
        if py and stored is not None:
            v=next(it)
            s.restored=v
            s.saved_answer=v['answer']
        result=ask(q)
        if py:notebooks.append(dict(answer=result[1],files=wire(s.F)))
        return result
    s.ask=capture
    try:final,note=handle(s,msg,ans['finish'])
    finally:del s.ask
    steps=s.steps[start:]
    sent=[] if final is not None else feedback(s,msg,steps,note)
    turn=dict(steps=steps,notebooks=notebooks,sent=sent,final=final)
    if stored is not None:assert digest(stored)==digest(turn),'recovery divergence'
    return turn

