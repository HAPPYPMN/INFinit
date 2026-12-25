"""Trusted local service. Only JSON request/reply crosses the client boundary."""
import json,copy,math
from dataclasses import asdict
from .projection import accessible,materialize,visible,notes,stable,Lens
from .knowledge import DOCS,operational_notes

class Refused(ValueError):pass
def require(condition,reason):
    if not condition:raise Refused(reason)

def journal(w,history):
    return dict(config=asdict(w.config),history=history,events=w.events(),
                infrastructure={k:p.ledger.hosts for k,p in w.pools.items()})

def unit(k):
    if k.endswith('_kw'):return 'kW'
    if k.endswith('_w'):return 'W'
    if k.endswith('_s') or k.endswith('_time') or k in ('effective','valid_from','valid_to'):return 's'
    if k.endswith('_bytes'):return 'byte'
    if k in ('saved','inputs') or k.endswith('_tokens'):return 'token'
    if k=='kwh':return 'kWh'
    if k.endswith('_bp'):return 'bp'
    return 'field'

class Gateway:
    def __init__(self,world,history,lens=Lens(),credits=120,calls=60,rows=25000,deadline=180,docs=DOCS,uncertainty=50,gaps=()):
        self.gaps=tuple(gaps)
        self.world=world
        self.history=history
        self.lens=lens
        self.credits,self.calls,self.rows,self.deadline=credits,calls,rows,deadline
        self.docs=operational_notes(world,docs)
        self.error=uncertainty
        self.log=[]
        self.refresh()
    def refresh(self):
        self.extra_actions=getattr(self.world,'action_help',{})
        industrial='lending' in self.extra_actions
        self.tables=materialize(journal(self.world,self.history),self.lens,industrial)
        self.catalog=accessible(self.lens)
        if self.lens.access!='reader' and any(hasattr(s,'receiver')for p in self.world.pools.values()for s in p.flows):
            self.catalog['staging']+='。receive 为独立的目的端提示 KV 额度、窗末占用及其中在传预留。receive_wait_s 是开窗后各步开始时仍有待接收批的累计时间，按站点合并时取并集。'
        if industrial:
            from .claims import catalog
            self.catalog.update(catalog(self.lens))
        if 'rollout'in self.extra_actions:
            from . import publication
            self.tables.update(publication.publish(self.history,self.lens))
            self.catalog.update(publication.catalog(self.lens))
        if 'routing'in self.extra_actions:
            from .delivery import project
            self.tables['delivery']=project(self.history,self.lens)
            self.catalog['delivery']='按原业务所在池计数。success 按期成功，timeout 到期未交付，rejected 拒绝。late 为超时后物理完成，不能再次加到成功。pending 为期末未决，inflight 含超时仍占资源的请求。'
            if 'poll'in self.extra_actions:
                self.catalog['delivery']+=' terminated 为此前已超时、现因客户撤回而停止的份数，不能再次扣分。'
                if self.lens.access!='reader':
                    self.catalog['delivery']+=' requested_stop 为客户发出的份数，notified 为已送达份数，obsolete 为处理时已失效的份数。不同窗口不可直接相减。'
        self.diagnostic='stripe' in self.extra_actions
        if self.diagnostic:
            from . import health
            health.extend(self.tables,self.catalog,self.history,self.lens,self.gaps)
        elif self.gaps:raise ValueError('collector conditions require monitored world')
    def advance(self,until):
        # Trusted simulation driver only. The request protocol does not expose this method.
        self.history.extend(self.world.run(until))
        self.refresh()
    def ask(self,q):
        before=[self.credits,self.calls,self.rows,self.deadline]
        try:
            require(self.calls>0,'budget')
            self.calls-=1
            require(type(q)is dict and len(json.dumps(q,allow_nan=False))<=8192,'bad_request')
            answer=self.dispatch(q)
        except Refused as e:answer=dict(error=str(e))
        except (KeyError,TypeError,ValueError,OverflowError,RecursionError):answer=dict(error='bad_request')
        answer=copy.deepcopy(answer)
        after=[self.credits,self.calls,self.rows,self.deadline]
        proof=dict(time=self.world.t,before=before,after=after,request=q,response=answer)
        try:token=stable(proof)
        except (ValueError,TypeError,RecursionError):
            proof['request']=None
            token=stable(proof)
        self.log.append(copy.deepcopy(dict(proof,id=token)))
        return dict(**answer,id=token,remaining=after,at=self.world.t)
    def dispatch(self,q):
        op=q['op']; lens=self.lens
        at=q.get('asof',math.floor(self.world.t))
        require(type(at)is int and 0<=at<=self.world.t,'time')
        allowed={'read':{'view','from_s','to_s','where','columns','offset','limit','aggregate','asof'},
                 'schema':{'view','asof'},'search':{'term','asof','offset','limit'},'catalog':set(),
                 'probe':{'kind','site','rack','branch','window','bytes_s'},'apply':{'kind','site','params'}}
        concurrent=getattr(self,'concurrent_tests',False)and self.diagnostic and len(self.world.pools)>1
        simultaneous=concurrent and q.get('kind')=='concurrent'
        if simultaneous:allowed['probe']={'kind','loads','window'}
        if self.diagnostic and q.get('kind')=='uplink':allowed['probe'].add('secondary_bp')
        if self.diagnostic and q.get('kind')=='decode':allowed['probe']={'kind','site','window','version','service'}
        require(op in allowed and set(q)<=(allowed[op]|{'op'}),'unknown_operation')
        price=lens.price
        delay=0
        if op in ('read','schema'):
            view=q['view']
            require(view in self.tables,'forbidden_or_unknown')
        if op=='probe':
            require(lens.probe and lens.access!='reader','forbidden')
            require(simultaneous or q['kind'] in ('feed','uplink') or self.diagnostic and q['kind']=='decode','unknown_instrument')
            w=q['window']
            require(type(w)is int and w in (30,60,90) and w<=self.world.t,'window')
            price+=5 if q['kind']=='feed' else 8*w//30
            delay=5 if q['kind']=='feed' else w
            if q['kind']=='decode':price+=3
            if simultaneous:price+=8*w//30*(len(self.world.pools)-1)
        if op=='apply':
            require(lens.access!='reader','forbidden')
            require(q['kind'] in ('capacity','aux',*self.extra_actions) and type(q['params'])is dict,'action')
            price+=3
        require(price<=self.credits and delay<=self.deadline,'budget')
        self.credits-=price
        self.deadline-=delay
        if op=='catalog':
            instruments={'feed':dict(unit='W',readout='mean AC, present reservations, limit, last overload flag',scope='site, rack, branch',extra=5,delay=5,bound=self.error),
                         'uplink':dict(unit='byte',readout='controlled competing load; conditional branch without future arrivals',scope='site, bytes_s up to 2e11',extra_per_30s=8,delay='window')}
            if concurrent:
                instruments['concurrent']=dict(unit='byte',extra_per_30s=8*len(self.world.pools),delay='window',
                    scope='loads maps every site to integer bytes/s from 1 to 200000000000. Uplink tests on one branch, one channel, start aligned to 30 seconds. All charged bytes include other traffic. No new arrivals.')
            extra=self.extra_actions.copy()
            if self.diagnostic:
                instruments['uplink']['optional']='secondary_bp 0..10000 for a stripe change on the isolated branch only'
                if 'rollout_log'not in self.tables:extra.pop('quarantine',None)
            if self.diagnostic and 'rollout_log'in self.tables:
                instruments['decode']=dict(scope='site, service 0 or 1, visible positive version, window',unit='requests',
                    readout='equal-input comparison on isolated current group. No shared queue or transport.',extra=3,extra_per_30s=8,delay='window')
            return dict(views=self.catalog,operations=list(allowed),config=asdict(lens),
                        instruments=instruments if lens.probe and lens.access!='reader' else {},
                        windows=[30,60,90],base_cost=price,
                        actions={} if lens.access=='reader' else dict(capacity='floor hosts within quota, prefill_share [0.1,0.9], duration 30s multiples through 900s covering startup',
                         aux='rack, branch, watts, duration in 30s multiples through 900s. Current dispatch boundary only.',**extra),
                        clock='seconds; snapshot, [start,end); read from_s and to_s inclusive of labels',budget='credits,calls,rows,analysis seconds')
        if op=='probe':
            if simultaneous:
                from .concurrent import concurrent_sample
                return concurrent_sample(self.world,q)
            return self.instrument(q)
        if op=='apply':
            if q['kind']=='quarantine':
                from .health import known
                require(known(self,q['site'],q['params'].get('version')),'unpublished_version')
            try:return self.world.schedule(q['site'],q['kind'],**q['params'])
            except ValueError as e:raise Refused('rejected: '+str(e))
        if op=='search':
            term=q.get('term','')
            require(type(term)is str and len(term)<=120,'bad_term')
            rows=[d for d in notes(at,lens,self.docs)if term.lower() in json.dumps(d,ensure_ascii=False).lower()]
        else:
            rows=list(visible(self.tables[view],at,view))
            keys=sorted(set().union(*(r.keys() for r in rows)))
            if op=='schema':return dict(view=view,fields={k:unit(k)for k in keys},status='observed_schema' if keys else 'unpublished')
            lo=q.get('from_s',0);hi=q.get('to_s',at)
            require(type(lo)is int and type(hi)is int and 0<=lo<=hi<=at,'time')
            where=q.get('where',{});cols=q.get('columns',keys)
            require(type(where)is dict and type(cols)is list and (cols or not keys),'bad_filter')
            require(not keys or set(where)|set(cols)<=set(keys),'field')
            rows=[{k:r[k]for k in cols}for r in rows if lo<=r['event_time']<=hi and all(r[k]==v for k,v in where.items())]
            if 'aggregate' in q:
                agg=q['aggregate']
                require(type(agg)is dict and len(agg)>0 and all(k in cols and v in ('sum','count','mean','max','min')for k,v in agg.items()),'aggregate')
                summary={}
                for k,fn in agg.items():
                    values=[r[k] for r in rows if r[k] is not None]
                    require(fn=='count' or all(type(v)in (int,float) for v in values),'non_numeric')
                    v=len(values) if fn=='count' else None if not values else {'sum':sum,'max':max,'min':min,'mean':lambda z:sum(z)/len(z)}[fn](values)
                    summary[k]=dict(value=v,known=len(values),missing=len(rows)-len(values))
                rows=[summary]
        offset=q.get('offset',0);limit=q.get('limit',100)
        require(type(offset)is int and type(limit)is int and 0<=offset and 0<limit<=500,'page')
        page=rows[offset:offset+limit]
        require(len(page)<=self.rows,'row_budget')
        self.rows-=len(page)
        more=offset+len(page)<len(rows)
        return dict(rows=page,status='truncated' if more else 'ok' if page else 'no_records',next=offset+len(page)if more else None)
    def instrument(self,q):
        key=q['site'];win=q['window'];t=self.world.t
        require(key in self.world.pools,'unknown_pool')
        p=self.world.pools[key]
        if q['kind']=='decode':
            from .health import known
            require(known(self,key,q['version']),'unpublished_version')
            try:return self.world.benchmark(key,q['version'],win,q['service'])
            except ValueError as exc:raise Refused('rejected: '+str(exc))
        if q['kind']=='feed':
            i,j=q['rack'],q['branch']
            require(type(i)is int and type(j)is int and 0<=i<p.n//8 and j in (0,1) and 'bytes_s' not in q,'target')
            a=p.ledger
            idx=list(self.world.pools).index(key)
            samples=[r['rows'][idx]['meters'][2*i+j][2] for r in self.history if t-win<r['end']<=t]
            value=a.usage[i,j]+3200+a.background(i,j)
            delta=(int(stable([key,i,j,t,win])[:8],16)%(2*self.error+1))-self.error
            return dict(mode='passive',window=[t-win,t],measurement_time=t,turnaround_s=5,reserved_w=value+delta,
                        mean_w=round(sum(samples)/len(samples))+delta,absolute_error_w=self.error+1,limit_w=a.limit(j),hot=(i,j)in a.last_hot)
        require(not {'rack','branch'}&set(q),'target')
        twin=self.world.probe_snapshot() if hasattr(self.world,'probe_snapshot')else self.world.snapshot()
        twin.arrivals=twin.arrivals[:twin.cursor]
        try:
            out=twin.schedule(key,'profile',duration=win,bytes_s=q['bytes_s'])
            if 'secondary_bp'in q:twin.schedule(key,'stripe',duration=win,secondary_bp=q['secondary_bp'])
        except ValueError as e:raise Refused('rejected: '+str(e))
        history=twin.run(int(out['expires']))
        test=[r for x in history for r in x['rows'] if r['site']==key and r['start']>=out['effective']]
        return dict(mode='active_branch',window=[out['effective'],out['expires']],assumption='no new arrivals',
            offered_bytes=win*q['bytes_s'],served_bytes=sum(r['grant'][3]for r in test),
            completed=sum(s['completed']for r in test for s in r['traffic']),uncertainty='conditional model only')
