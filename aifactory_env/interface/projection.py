"""One-way projection from past events. No plant import, no physical RNG."""
from dataclasses import dataclass
from collections import defaultdict
import hashlib,json
from .knowledge import DOCS

def stable(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

@dataclass(frozen=True)
class Lens:
    spatial:str='service'
    period:int=30
    access:str='operator'
    lag:int=5
    reliability:float=1.
    price:int=1
    probe:bool=True
    schema:str='A'
    def __post_init__(self):
        if self.access not in ('operator','reader','facilities') or self.spatial not in ('service','site') or self.schema not in ('A','B'):raise ValueError('lens')
        if self.period not in (1,5,10,30,60,120) or self.lag<0 or not 0<=self.reliability<=1 or self.price<=0:raise ValueError('lens')
PRESETS={'standard':Lens(),'field':Lens(access='facilities',lag=0,price=2,schema='B'),
         'limited':Lens('site',60,'reader',30,.8,2,False,'B')}
VIEWS=dict(staging='服务中转容量、窗末占用、待准入与拒绝，独立于持久缓存',inventory='主机、卡位、资格和接入域',event='工作实例和租约变更日志，按发生顺序',placement='池级可用与拒配检查',
    lease='各角色目标和阶段主机数，窗末状态与时间积分',deployment='推理部署目标与路由',traffic='请求、完成和输入 token 窗口合计',
    queues='阶段队列峰值与已处理 token',cache='复用和存储流量，窗末积压',path='各流网络路径和实际搬运',
    fabric='上游容量与接入容量，按池记录，上游预算跨池不可重复相加',backend='读写和检查点，上游预算跨池不可重复相加',
    job='训练进度、回滚和检查点',policy='样本生产与版本',control='控制信号及动作',rack='柜级平均和峰值',
    meter='功率边界，窗内均值',branch='支路均值、峰值和准入信息',cost='成本分项和费率')
PRIVATE={'inventory','event','placement','lease','job','policy','cost','meter','control'}
ROLES=('p0','d0','p1','d1','train')
def accessible(lens):
    return {k:v for k,v in VIEWS.items() if (k!='branch' or lens.access=='facilities') and (k not in PRIVATE or lens.access!='reader')}

def notes(at,lens,source=DOCS):
    entries={}
    for d in source:
        if max(d['valid_from'],d['available_time'])>at or d['view'] not in accessible(lens):continue
        if d['revision']>entries.get(d['key'],{}).get('revision',0):entries[d['key']]=d
    return [dict(v,event_time=v['valid_from'],observation_time=v['available_time'],valid_to=None,source='synthetic_policy') for k,v in sorted(entries.items())]

def materialize(data,lens,industrial=False):
    tables={key:[]for key in accessible(lens)}
    if industrial:
        from .claims import catalog,publish
        tables.update({k:[]for k in catalog(lens)})
    cfg=data['config']
    def put(view,key,t,**row):
        if view not in tables:return
        static=view=='inventory'
        instant=static or view=='event'
        # The snapshot at t is closed before processing opening events at t.
        # An opening transition can first be observed on the following physical close.
        observed=t+(0 if static or row.get('effective',0)<0 else dt if view=='event' else 1)
        width=0 if instant else lens.period
        if lens.schema=='B':
            for name in list(row):
                if name.endswith('_w'):row[name[:-2]+'_kw']=row.pop(name)/1000
        row.update({'site' if lens.schema=='A' else 'cluster':key},event_time=t,observation_time=observed,
                   available_time=observed+(0 if static else lens.lag),window_s=width,
                   valid_from=row.get('effective',t-width),valid_to=None if instant else t,revision=1,source='simulated')
        u=int(stable([key,view,t])[:12],16)/16**12
        row['quality']='observed'
        if not instant and u>=lens.reliability:
            row['quality']='missing'
            for name in row:
                if name not in ('quality','site','cluster','event_time','observation_time','available_time','window_s','valid_from','valid_to','revision','service','role','rack','feed','source','flow','qid'):row[name]=None
        elif view in ('rack','meter','branch') and lens.reliability<1:
            for k in list(row):
                if k.endswith(('_kw','_w')) and 'limit' not in k:row[k]*=1+(2*u-1)*.01
            row['quality']='bounded_1pct'
        tables[view].append(row)
    dt=cfg['dt']
    width=lens.period
    if width%dt:raise ValueError('period incompatible with physical resolution')
    step=int(width//dt)
    for index,(site,hosts) in enumerate(data['infrastructure'].items()):
        requests,leases={},{}
        eligible=len(hosts)-int(cfg['reserve']*len(hosts))
        for i,h in enumerate(hosts):put('inventory',site,0,**{k:v for k,v in h.items() if k!='site'},reserved=i>=eligible)
        events=data['events'][site]
        for t,uid,h,role,state,epoch in events:
            put('event',site,max(t,0),lease=uid,worker='pod/'+uid,host=hosts[h]['host'],role=role,
                state=state,effective=t,epoch=epoch,qid=None if role=='train' else site+'/s'+role[-1])
        cursor=0;occupied={}
        for end in range(step,len(data['history'])+1,step):
            group=data['history'][end-step:end]
            t=group[-1]['end']
            rows=[tick['rows'][index]for tick in group]
            last=rows[-1]
            while cursor<len(events) and events[cursor][0]<t:
                ts,uid,h,role,state,epoch=events[cursor]
                if state=='released':del occupied[h]
                else:occupied[h]=role
                cursor+=1
            if industrial:publish(put,lens,site,t,rows,hosts,requests,leases)
            held=len(occupied)+last.get('batch',{}).get('hosts',0)
            put('placement',site,t,held=held,free=eligible-held,reserved=len(hosts)-eligible,
                denied=sum(r['denied']for r in rows if r['start']%30==0))
            for j,role in enumerate(ROLES):
                put('lease',site,t,role=role,requested=last['plan'][j],held=last['held'][j],ready=last['ready'][j],
                    serving=last['live'][j],ready_s=sum(r['ready'][j]*dt for r in rows),
                    serving_s=sum(r['live'][j]*dt for r in rows),desired_s=sum(r['plan'][j]*dt for r in rows))
            for keys in ([(0,),(1,)] if lens.spatial=='service' else [(0,1)]):
                ident=dict(service=keys[0],qid=site+'/s'+str(keys[0])) if len(keys)==1 else {}
                streams=[r['traffic'][j]for r in rows for j in keys]
                put('deployment',site,t,**ident,target_epoch=last['epoch'],
                    prefill=sum(last['live'][2*j]for j in keys),decode=sum(last['live'][2*j+1]for j in keys),
                    desired=sum(sum(last['plan'][2*j:2*j+2]) for j in keys))
                put('traffic',site,t,**ident,**{k:sum(s[k]for s in streams)for k in ('arrivals','inputs','completed')})
                put('queues',site,t,**ident,**{k:max(sum(r['traffic'][j]['queued'][l]for j in keys)for r in rows)
                    for l,k in enumerate(('read_peak','p_peak','link_peak','d_peak'))},
                    prefill_tokens=sum(s['spent'][1] for s in streams),
                    **{('decode_work' if 'condition'in last else 'decoded_tokens'):sum(s['spent'][3]for s in streams)})
                mem=[last['traffic'][j]['staging']for j in keys]
                extra={}
                if lens.access!='reader' and 'handoff'in mem[0]:
                    regions=[m['handoff']for m in mem]
                    extra=dict(receive_limit_bytes=sum(m['capacity']for m in regions),
                            receive_held_bytes=sum(m['used']for m in regions),
                            receive_transit_bytes=sum(m['receiving']for m in regions),
                            receive_wait_s=sum(dt for r in rows if any(r['traffic'][j]['staging']['handoff']['waiting_at_open']for j in keys)))
                    if 'ceiling'in regions[0]:
                        extra.update(receive_excess_bytes=sum(max(0,m['used']-m['capacity'])for m in regions))
                        if lens.spatial=='service':
                            extra.update(receive_permission_bp=regions[0]['borrow_bp'])
                put('staging',site,t,**ident,**extra,used_bytes=sum(m['used']for m in mem),
                    capacity_bytes=sum(m['capacity'] for m in mem)if all(m['capacity']is not None for m in mem)else None,
                    waiting=sum(m['waiting']for m in mem),waiting_tokens=sum(m['waiting_inputs']for m in mem),
                    admitted_tokens=sum(a[1]*a[2]for s in streams for a in s['staging']['admissions']),
                    rejected=sum(a[1]for s in streams for a in s['staging']['rejected']),
                    bypassed_bytes=sum(s['staging']['skipped_bytes']for s in streams))
                put('cache',site,t,**ident,backend='shared-store',saved=sum(s['saved']for s in streams),
                    evictions=sum(s['evictions']for s in streams),read_bytes=sum(s['spent'][0]for s in streams),
                    write_bytes=sum(s['spent'][4]for s in streams),backlog_bytes=sum(last['traffic'][j]['after'][4]for j in keys))
            for i,k in enumerate(['s0','s1','train']):
                put('path',site,t,flow=k,remote_bp=last['distance'][i],payload_bytes=sum(r['tx'][i]for r in rows),
                    charged_bytes=sum(r['grant'][i]for r in rows),cross_bytes=sum((r['tx'][i]*r['distance'][i]+9999)//10000 for r in rows))
            put('fabric',site,t,upstream_bytes=sum(g['network_budget']for g in group),local_bytes=sum(r.get('condition',{}).get('nominal',r['local'])for r in rows),
                charged_bytes=sum(sum(r['grant']) for r in rows),busy_s=sum(dt for r in rows if sum(r['grant'])<sum(r['net'])),
                excess_peak_bytes=max(sum(r['net'])-r.get('condition',{}).get('nominal',r['local']) for r in rows))
            put('backend',site,t,backend='shared-store',capacity_bytes=sum(g['backend_budget'] for g in group),
                served_bytes=sum(sum(r['flush'])for r in rows),written_bytes=sum(sum(r['flush'][2:])-r.get('batch',{}).get('read',0)-r.get('publication',{}).get('read',0)for r in rows),
                device_bytes=None,device_status='not_collected')
            job=last['job']
            put('job',site,t,job=site+'/trainer',backend='shared-store',**{k:job[k] for k in ['work','checkpoint','pending','durable_version']},
                **{k:sum(r['job'][k]for r in rows)for k in ['lost','progress','cancel','write','flush']},
                pending_s=sum(dt for r in rows if r['job']['pending']))
            put('policy',site,t,job=site+'/trainer',version=job['version'],behaviour=job['behaviour'],
                **{k:sum(r['job'][k]for r in rows)for k in ['generated','stale','consumed']})
            locks=tuple(cfg['fixed'] or site in cfg.get(name,'') for name in ('freeze_service','freeze_trainer'))
            mode={(False,False):'endogenous',(True,False):'service_fixed',(False,True):'training_fixed',(True,True):'fixed'}[locks]
            put('control',site,t,mode=mode,debt=last['signal']['debt'] if last['signal'] else None,
                blocked_s=sum(r['signal']['blocked_s'] for r in rows if r['signal']) if any(r['signal']for r in rows)else None,changes=[x for r in rows for x in r['events']])
            for i in range(len(hosts)//8):
                loads=[r['meters'][2*i][5] for r in rows]
                put('rack',site,t,rack=i,mean_w=round(sum(loads)/step,6),peak_w=round(max(loads),6),limit_w=49000)
                for j in (0,1):
                    m=[r['meters'][2*i+j] for r in rows]
                    put('branch',site,t,rack=i,feed=j,mean_w=sum(v[2]for v in m)/step,peak_w=max(v[2]for v in m),
                        limit_w=m[-1][6],external_w=m[-1][7],hot_s=sum(dt for v in m if v[2]>v[6]),
                        isolated_hot_s=sum(dt for v in m if v[2]>v[6] and v[5]<=49000))
            all_m=[m for r in rows for m in r['meters']]
            put('meter',site,t,board_dc_w=sum(m[3]for m in all_m)/step,other_dc_w=sum(m[4]for m in all_m)/step,
                host_ac_w=sum(m[2]-m[7]for m in all_m)/step)
            put('cost',site,t,host_s=sum((sum(r['held'])+r.get('batch',{}).get('hosts',0))*dt for r in rows),
                kwh=round(sum(m[2]for m in all_m)*dt/3600000,10),host_rate=.0003,kwh_rate=.12)
    return tables

def visible(rows,at,view):
    for source in rows:
        if source['available_time']>at:continue
        row=source.copy()
        if view=='traffic' and row['quality']!='missing':
            if row['available_time']+30>at:
                row.update(completed=None,quality='completed_unpublished')
            else:
                row['revision']=2
                row['available_time']+=30
        yield row
