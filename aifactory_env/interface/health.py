"""Time-bounded monitoring failures in the external channel. No write access to the plant."""
from dataclasses import dataclass
from .projection import visible,stable
@dataclass(frozen=True)
class Gap:
    site:str
    view:str
    start:int
    end:int
    def __post_init__(self):
        if self.view not in ('transport','health','fabric','traffic','queues','delivery','release','posttrain','meter','production'):
            raise ValueError('no periodic collector')
        if self.site not in ('A','B')or type(self.start)is not int or type(self.end)is not int or not 0<=self.start<self.end:
            raise ValueError('measurement interval')

def missing(row):
    row['quality']='missing'
    preserve={'quality','site','cluster','event_time','observation_time','available_time','window_s',
              'valid_from','valid_to','revision','service','rack','source','qid'}
    for name in row:
        if name not in preserve:row[name]=None

def extend(tables,catalog,history,lens,gaps):
    catalog.update(transport='双路径汇总。窗口内两路消耗、配置份额和服务不足的秒数。fabric.local_bytes 为名义容量，不表示即时可用。',
        health='心跳监测的未清告警数和本窗恢复资格数。告警滞后，不等于设备实际不可用数。')
    catalog['queues']='预填充 token，解码基准工作量和各阶段队长峰值。解码工作量与生成 token 可能不同。'
    tables.update(transport=[],health=[])
    field='site' if lens.schema=='A'else 'cluster'
    for end in range(lens.period,len(history)+1,lens.period):
        for i,k in enumerate('AB'):
            rows=[t['rows'][i]for t in history[end-lens.period:end]]
            cond=[r['condition']for r in rows]
            def publish(view,**vals):
                z=dict(event_time=end,observation_time=end+1,available_time=end+1+lens.lag,
                    valid_from=end-lens.period,valid_to=end,window_s=lens.period,revision=1,
                    quality='observed',source='simulated',**{field:k},**vals)
                if int(stable([k,view,end])[:12],16)/16**12>=lens.reliability:missing(z)
                tables[view].append(z)
            extra={}
            if lens.access!='reader' and 'withdrawal'in rows[-1]:
                state=rows[-1]['withdrawal']
                extra=dict(poll_s=state['interval_s'],stop_queue=state['pending'])
                if 'stop_queue' not in catalog['transport']:
                    catalog['transport']+=' 目的站窗末检查间隔 poll_s，已送达尚未检查的份数 stop_queue，含可能过时的通知。'
            publish('transport',**extra,primary_bytes=sum(q['used_primary']for q in cond),
                secondary_bytes=sum(q['used_spare']for q in cond),secondary_bp=cond[-1]['split'],
                constrained_s=sum(sum(r['grant'])<sum(r['net'])for r in rows))
            alarms=cond[-1]['nodes']['alarms']
            key={} if lens.access=='reader' or lens.spatial=='site' else dict(alert_hosts=[k+'/h'+str(j)for j in alarms])
            publish('health',alarms=len(alarms),returned=sum(e[0]=='eligible'for q in cond for e in q['nodes']['events']),**key)
    for z in gaps:
        for row in tables.get(z.view,()):
            if row[field]==z.site and z.start<=row['observation_time']<z.end:missing(row)

def known(g,site,v):
    if type(v)is not int or v<1 or 'rollout_log' not in g.tables:return False
    key='site' if g.lens.schema=='A'else 'cluster'
    return any(row[key]==site and row['version']==v for row in visible(g.tables['rollout_log'],g.world.t,'rollout_log'))
