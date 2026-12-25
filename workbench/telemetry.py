

"""Additional public projections. No task state, answers, future events or private actions.
All derived fields use the current closed journal or a declared synthetic accounting model.
"""
from collections import Counter, defaultdict
from aifactory_env.interface.projection import stable
from math import ceil
DOC={
 'client_cache':'调用端入场批次分组。n份请求共用每份cached、miss（输入Token）；负值为未上报。call_group区分批次。服务侧另有完整入场账。',
 'rpc_tail':'按原属站、接入分片和成功窗统计端到端耗时。只留请求量和最近秩P99毫秒。分片内原始延迟、原始请求到达时间不可见。',
 'node_meter':'按asset记录OOB整机交流输入窗均瓦，离线桶不插值。每台机八卡，记账需映射到同窗的分配状态。柜内非主机负载另算。',
 'port_log':'站点上行物理计数的多集群副本。时间窗内端口计费字节bytes，名义可用字节quota。physical为同一物理端口，collector只是采集集群。旧版未采集部分字段。不能分解到单台机器。',
 'wiring':'按资产登记的合成布线台账。peer为物理直连交换机，domain为接入域标签。逻辑端口不保证等于物理交换机，端口管理状态未上报时为null。',
 'sandbox':'CPU沙盒分角色30秒均值。mcores为毫核，rss_bytes为字节，trial是沙盒尝试；根据生成、校验负载计算的外置资源估算，不占训练卡。',
 'trial_join':'同窗sandbox trial到main trial的归属，不可跨窗替换。只覆盖已配对尝试。',
 'trainer_gpu':'主训练实例同窗并发训练物理卡峰值，排除未承流主机。不含沙盒与其他作业。',
 'trace_sample':'合成样本元数据，按生成时刻归窗，每行是n条同类轨迹；turns和calls按条，truncated为该类达到外部步数上限，不等同于训练时样本过期。'
}
def publish(s,cfg):
    lens=s.lens
    if lens.access=='reader' or lens.spatial!='service':return
    if lens.schema!='A' or lens.period!=30:raise ValueError('v1 telemetry requires 30s site labels')
    enabled=cfg.get('views',list(DOC))
    for key in enabled:
        s.catalog[key]=DOC[key]
        s.tables[key]=[]
    starts={};latency=defaultdict(list)
    for tick in s.history:
        end=tick['end']
        for ev,uid,site,n,*a in tick['business']['orders']:
            if ev=='order':starts[uid]=a[0]
            elif ev=='success' and uid in starts:
                latency[site,uid%3].append((end*1000-starts[uid],n))
        if end%30:continue
        for i,last in enumerate(tick['rows']):
            site=last['site']
            rows=[x['rows'][i] for x in s.history[end-30:end]]
            def put(view,**fields):
                if view not in enabled:return
                s.tables[view].append(dict(site=site,valid_from=end-30,valid_to=end,event_time=end,
                    observation_time=end+1,available_time=end+1+lens.lag+cfg.get('lag',{}).get(view,0),
                    source='derived_simulation',quality='observed',window_s=30,revision=1,**fields))
            for key in sorted(latency):
                if key[0]!=site:continue
                array=sorted(latency[key]);n=sum(x[1]for x in array)
                upto=0
                for delay,c in array:
                    upto+=c
                    if upto>=ceil(.99*n):break
                put('rpc_tail',shard=key[1],n=n,p99_ms=delay)
            for j in (0,1):
                for r in rows:
                    for uid,n,tokens,hit,_ in r['traffic'][j]['staging']['admissions']:
                        if not n:continue
                        good=(uid*7+end+13*j)%cfg.get('report_every',5)!=0
                        put('client_cache',service=j,call_group=uid,n=n,cached=hit if good else -1,
                            miss=tokens-hit if good else -1)
            for k,node in enumerate(last['operations']['frame']):
                asset=stable(['asset',node['host']])[:14]
                level=sum(node['cards'])/8
                # Integrate the original affine board & auxiliary AC laws over a completed window.
                power=(740+5160*level)/s.world.config.efficiency
                if end not in cfg.get('oob_gap',{}).get(site,[]):put('node_meter',asset=asset,mean_w=power)
                label=s.world.topology[sum(p.n for p in list(s.world.pools.values())[:i])+k]['switch']
                # Leaf within logical access domain. This naming is inventory only, not a link failure model.
                put('wiring',asset=asset,domain=label,peer=f'{label}/leaf{k//8%2}',nic='nic0',
                    admin=None if end<cfg.get('port_since',120) else 'up')
            for collector in (['region','site'] if site==cfg.get('mirror','A') else ['site']):
                put('port_log',collector=collector,physical=site+'/up',bytes=sum(sum(r['grant']) for r in rows),
                    quota=sum(r['condition']['nominal'] for r in rows) if end>=cfg.get('port_since',120) else None)
            # Explicit read-only accounting workload. No implication of a measured hardware speedup.
            main=site+'-M'
            trial=site+'-SB'+str((end-1)//cfg.get('trial_s',180))
            put('trainer_gpu',main=main,peak_cards=8*max(r['live'][4]for r in rows))
            put('trial_join',trial=trial,main=main)
            classes=Counter()
            for r in rows:
                for j in range(r['job']['generated']):
                    v=(r['start']*19+j*53+i*3+int(s.world.config.seed))%29
                    length=1+v%11;cap=cfg.get('turn_cap',8)
                    classes[(min(length,cap),v%5,int(length>cap))]+=1
            for (turns,calls,cut),n in sorted(classes.items()):put('trace_sample',main=main,turns=turns,calls=calls,truncated=cut,n=n)
            for role,count in [('rollout',sum(r['job']['generated']for r in rows)),('judge',sum(r['job']['reward']['verified']for r in rows))]:
                work=count/30
                put('sandbox',trial=trial,role=role,mcores=round(work*(650 if role=='rollout'else 300)),
                    rss_bytes=round((1+work*(.5 if role=='rollout'else .25))*2**30))
        latency.clear()
