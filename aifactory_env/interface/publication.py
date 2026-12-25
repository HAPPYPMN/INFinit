"""Release events, measured traffic by bound version, and separate reward counters."""
def catalog(lens):
    basic={'posttrain':'按生成、验证完成、过龄丢弃、缩组清空与入批分别计数，等待为窗末值。无模型质量分数。',
           'release':'权重工件的加载、候选与当前稳定版本，按窗末状态。工件读出和传输为窗口增量。'}
    if lens.access!='reader' and lens.spatial=='service':
        basic.update(revision='按原属、执行位置与接单时绑定版本统计。派发和结算各按事件时间计数，跨窗不能直接相除。仅覆盖已派发请求。',
                     rollout_log='候选、试用与结算决策的实际发生时刻。汇总按窗发布。成功、超时与拒绝均只对试用流量。')
    return basic

def publish(history,lens):
    from collections import defaultdict,Counter
    from .projection import stable
    output={v:[]for v in catalog(lens)}
    routed={}
    def put(view,k,**data):
        if view not in output:return
        ok=int(stable([k,view,end])[:12],16)/16**12<lens.reliability
        row=dict(event_time=end,observation_time=end+1,available_time=end+1+lens.lag,
                 valid_from=end-lens.period,valid_to=end,window_s=lens.period,revision=1,
                 quality='observed'if ok else 'missing',source='simulated')
        row['site'if lens.schema=='A'else 'cluster']=k
        row.update(data if ok else dict.fromkeys(data))
        output[view].append(row)
    for end in range(lens.period,len(history)+1,lens.period):
        group=history[end-lens.period:end]
        versions=defaultdict(Counter)
        for tick in group:
            for u,k,d,v,trial,n in tick['business']['bindings']:
                routed[u]=(k,d,v,trial)
                versions[routed[u]]['routed']+=n
            for kind,u,k,n,*_ in tick['business']['orders']:
                if kind in ('success','rejected','timeout') and u in routed:
                    versions[routed[u]][kind]+=n
        for (k,d,v,trial),count in versions.items():
            put('revision',k,destination=d,version=v,trial=trial,**{m:count[m]for m in ('routed','success','timeout','rejected')})
        for i,k in enumerate('AB'):
            rows=[t['rows'][i]for t in group]
            jobs=[r['job']for r in rows]
            put('posttrain',k,generated=sum(j['generated']for j in jobs),consumed=sum(j['consumed']for j in jobs),
                waiting=jobs[-1]['waiting'],**{name:sum(j['reward'][name]for j in jobs)for name in ('expired','verified','reset')})
            z=rows[-1]['publication']
            fields=dict(active_version=z['stable'],candidate=z['candidate'],share_limit_bp=z['limit']) if lens.access!='reader' else {}
            put('release',k,stage=z['stage'],read_bytes=sum(r['publication']['read']for r in rows),
                transfer_bytes=sum(r['publication']['transfer']for r in rows),**fields)
            for r in rows:
                for t,stage,v,*args in r['publication']['events']:
                    if stage not in ('decision','artifact','split'):continue
                    decision=stage=='decision'
                    counts=args[1] if decision else {}
                    put('rollout_log',k,occurred_s=t,version=v,stage=stage,reason=args[0] if decision else None,
                        data_version=args[0] if stage=='artifact'else None,checkpoint=args[1]if stage=='artifact'else None,
                        share_bp=args[0]if stage=='split'else None,**{m:counts.get(m,0)if decision else None for m in ('routed','success','timeout','rejected')})
    return output
