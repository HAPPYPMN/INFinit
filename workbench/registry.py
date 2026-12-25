

"""Optional accounting plane for a two-service deployment.

Physical pools retain their native service index. The business beneficiary of each
pool is a time-varying assignment, not a change in request lengths or hardware.
No imports from the question bank, scorer, model client or evaluation harness.
"""
from dataclasses import dataclass
from aifactory_env.interface.projection import stable
QIDS=('vela.helper.main','violet.lookup.main')
DOC={
    'directory':'业务目录。qid 是业务方服务名，app_id 仅在 site 内唯一。event_time=0 的登记持续有效。',
    'rolepod':'调度平台每30秒关窗快照。service 是执行池槽号，owner_app 是当窗计费用的应用，qid 是框架进程名。丢失归属时 owner_app 为空。',
}
GUIDANCE={
    '身份与计费':'QID 即业务服务标识。directory 按站点把业务 QID 解析为 app_id。rolepod 中 owner_app 对应此 ID。平台 qid、其他表里的 A/s0 一类资源简写都不是业务名。各站独立。每窗两业务和两个执行池一一对应，交接只改核算归属。快照对应 [event_time-30,event_time)，当窗 p0/d0 都属 service=0，p1/d1 属1。P 是预填充，D 是解码，租约状态和实际流量分开记。',
    '带外计量':'OOB 是带外设备管理。node_meter 按 asset 记录整机交流输入平均瓦数。以同站同窗的 mapping 连接主机，再按窗末绑定分账。W×秒除以3600000得到kWh。机柜输入另含背景，不能相互替代。',
    '缓存口径':'cache_account 为执行池入场记录，hit_requests 计至少一次命中的请求。输入词元占比用 reused_tokens 之和除以 input_tokens 之和。client_cache 的 cached、miss 按每个请求记录，n 为同类请求数，负值表示未报，不能记作零。接收显存见 staging.receive_*，与持久缓存无关。',
    '训练样本和持久化':'posttrain 的 generated、consumed、expired、reset 是窗内增量，waiting 是窗末库存。样本过期和重置发生在消费前。版本落后过多会导致过期，调高同步频率可减小版本差。job.work 是计算进度，只有 checkpoint 成功写完后才可恢复。',
    '共享基础设施':'fabric.upstream_bytes 和 backend.capacity_bytes 为两站共同的上游和存储后端整窗容量，在各站重复出现。charged_bytes 和 served_bytes 各属本站。按十进制 GB/s 计，先除窗口秒数再除1e9。单站传输通道限制另见 transport。预约额按速率乘持续时间预付，无退费。',
    '发布安全':'rollout_log 中 artifact 表示检查点工件，trial 是有限流量试用，decision 是自动裁决。revision 按业务归属统计，destination 为执行站。自动裁决按试用的交付率进行，未做等输入速度比较。decode 探针以当前解码组隔离重放同样的请求，version_completed 和 reference_completed 单位都是份。quarantine 暂停新派发，不取消旧请求，也不撤销晋升记录。',
}
@dataclass(frozen=True)
class Directory:
    # List of (effective second, slot receiving the first business' charges).
    assignments:dict
    namespace:str
    disclosure:str='public'
    lag:int=1
    def __post_init__(self):
        if self.disclosure not in ('public','escrow','withheld'):raise ValueError('access')
        if set(self.assignments)!=set('AB') or self.lag<0:raise ValueError('invalid scope')
        for rules in self.assignments.values():
            if not rules or rules[0][0]!=0 or any(t<0 or t%30 or slot not in (0,1)for t,slot in rules) or [t for t,_ in rules]!=sorted({t for t,_ in rules}):raise ValueError('schedule')
    def application(self,site,qid):
        return 'app-'+stable([self.namespace,site,qid])[:8]
    def slot(self,site,end):
        return next(k for t,k in reversed(self.assignments[site])if t<end)
    def snapshot(self,site,end,private=False):
        disclose=self.disclosure=='public' or private
        for k in (0,1):
            qid=QIDS[k^self.slot(site,end)]
            yield dict(site=site,event_time=end,service=k,qid='podline.fabric.runner',
                       owner_app=self.application(site,qid) if disclose else None)
    def install(self,s):
        if s.lens.access=='reader' or s.lens.spatial!='service':return
        if s.lens.schema!='A' or s.lens.period!=30:raise ValueError('needs standard 30s snapshots')
        s.catalog.update(DOC)
        s.tables['directory']=[];s.tables['rolepod']=[]
        for site in self.assignments:
            for name in QIDS:
                s.tables['directory'].append(dict(site=site,qid=name,app_id=self.application(site,name),
                    event_time=0,observation_time=0,available_time=0))
            for end in range(30,s.world.t+1,30):
                for row in self.snapshot(site,end):
                    s.tables['rolepod'].append(dict(row,observation_time=end+self.lag,available_time=end+self.lag+s.lens.lag))
        info={'public':'平台直报归属，无需额外授权。','escrow':'平台不显示归属。可用 lookup(site,end) 调度签名核对一个历史窗。','withheld':'平台不显示归属，签名审计也未授权。不可从应用名推断执行池。'}[self.disclosure]
        docs=dict(GUIDANCE,归属授权=info)
        s.docs=[d for d in s.docs if d.get('domain')!='federation']+[
            dict(key=k,text=v,view='inventory',domain='federation',valid_from=0,available_time=0,revision=1)
            for k,v in docs.items()]

