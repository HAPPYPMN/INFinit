"""Public synthetic field notes. Private source mapping is held separately by the researcher."""
NOTES=[
('inference','traffic','请求到达与完成属于不同队列时刻。窗口内完成量可高于到达量，应连同期初积压核算。'),
('inference','queues','预填充处理未命中输入并生成首个输出，后续输出由解码处理。阶段交接会等待物理步边界，不能据此推算毫秒时延。'),
('inference','deployment','服务身份用池和服务号联合定位。新目标版本可与旧工作实例并存，角色相同也需核对租约生效期。'),
('training','job','进度单位为每个训练样本 100 个工作单位。累计进度需减去抢占损失才得到当前工作量。'),
('training','job','检查点发起后异步写入，全部完成才成为可恢复版本。待写字节不能加入已提交进度。'),
('training','policy','样本生成时绑定行为版本，消费时比较学习版本。策略同步与发布的周期独立，队列为空不保证没有消费旧样本。'),
('scheduling','inventory','物理插槽按主机去重。长上下文角色 p1、d1 要求 wide 主机。compact 可承担短请求和训练，合成速度为 wide 的 65%。'),
('scheduling','lease','分配、加载、就绪和路由是独立状态。初始暖机可在时间零点前启动。排空期间仍占用主机。'),
('scheduling','event','释放后租约结束。按主机复原状态时必须使用完整事件顺序，同一时刻先释放再分配。'),
('network','path','服务把预填充阶段产生的 KV 传到解码端。跨接入域产生额外链路负担，路径收费字节与有效载荷不同。'),
('network','fabric','各池有接入上限，池间共用上游，先在池间再在流间进行最大最小公平分配。按窗重复申报的积压不能当作新增字节。'),
('network','inventory','接入域是逻辑路径边界，网卡标识不代表真实物理端口。计数器无重置和聚合说明时不推断新增量。'),
('storage','cache','前缀块按服务隔离。只有完整且已提交的连续命中可复用，每块 512 个 token，至少保留一个输入位置参与计算。'),
('storage','cache','本配置每输入 token 估算 KV 为 131072 字节。读取复用 KV 消耗后端吞吐，命中节省的算力不等于网络节省。'),
('storage','backend','缓存读、异步写与训练检查点共用容量。设备层写放大和健康计数未观测，逻辑写入不提供寿命预测。'),
('power','rack','柜级入电为各支路 AC 之和。最大支路可能越限，柜级总量不能识别各支路负载。越限不等同于跳闸。'),
('power','meter','板卡和其他设备采用 DC 口径，主机 AC 含转换损耗。额外设施负载只在支路端计入。'),
('power','branch','支路准入按每台主机 800 W 基础预留及租约增量计费。训练增量 4510 W，其余 3980 W。上一刻过热会阻止新准入。'),
('capacity','cost','占用费用按分配至释放的主机秒计算，另按入电千瓦时计费。没有完成量时，单位完成成本未定义。'),
('capacity','control','服务控制每 120 秒检查一次，训练每 180 秒检查一次，读取至少滞后 30 秒的内部信号。外部发布配置不影响控制器。'),
('capacity','placement','请求可能等待资格、供电和排空。空闲总数不能证明同域整组可行，也不能承诺立即承流。'),
('capacity','deployment','模拟变更设置服务最小主机目标和预填充份额。目标不能覆盖预留或绕过生命周期，比较时须计入启动时间。'),
('inference','traffic','迟到的完成量先标为未发布，随后以修订版发布。时间窗为左闭右开，标签为窗末时刻。'),
('scheduling','event','跨来源同名主机若有效期无交集，不能作为配对测量。未知保留空值，零代表观测值。'),
('capacity','cost','本环境使用合成积分。每主机秒费率为 0.0003，每千瓦时费率为 0.12。')]
DOCS=[dict(key='note'+str(i),domain=d,view=v,text=t,revision=1,valid_from=0,available_time=0)
      for i,(d,v,t)in enumerate(NOTES)]
DOCS.append(dict(DOCS[-1],revision=2,valid_from=240,available_time=270,
                 text=DOCS[-1]['text']+' 在容量变更后的比较中，排空阶段也计入主机秒。'))

DOCS.extend([dict(key='staging'+str(i),domain='storage',view='staging',text=t,revision=1,valid_from=0,available_time=0)
 for i,t in enumerate([
    '中转空间以每个已准入请求的输入 KV 和可选待写副本分别预留。待准入仅排请求元数据，暂存量不包含新增解码 KV。',
    '完成解码释放输入预留，持久化完整一笔后释放对应待写副本。空间紧张时允许跳过可选写，后续复用可能下降。',
    '缓存节省发生在准入时刻。按准入 token 计复用率，按到达 token 统计只能称当窗暴露比例。'])])
DOCS.extend([dict(key='control-'+str(i),domain='capacity',view='control',text=t,revision=1,valid_from=0,available_time=0)
 for i,t in enumerate([
    '解码压力使用本步可运行而未完成的请求数乘折算量，默认每请求 256 token。这是策略权重，不能用来推断实际待生成长度。',
    '每 30 秒取最大归一化可运行余量。若压力超过 0.12 则服务目标提高，低于 0.015 且无暂存等待则降低。新到下一阶段的工作从下一步才有服务资格。',
    '检查点未落盘、压力偏高或最近窗口暂存等待超过 15 秒都会降低训练目标。每次缩小在役训练组均按最近提交恢复。'])])


def operational_notes(world,docs):
    """Published rules depend on deployed policy. Never read future events or private demand."""
    samples=list(world.pools.values())
    if not samples:return docs
    out=list(docs)
    if hasattr(world.config,'freeze_service'):
        out.append(dict(key='scoped-targets',domain='capacity',view='control',revision=1,valid_from=0,available_time=0,
            text='control.mode 字段中 endogenous 为两个目标自动调节，fixed 为两个目标固定，service_fixed 只固定服务，training_fixed 只固定常驻训练。临时配置和实际放置仍会变化。'))
        out.append(dict(key='recall',domain='capacity',view='placement',revision=1,valid_from=0,available_time=0,
            text='优先级较高且有名义配额的作业可收回其他租户可中断的借用。调度器先核实移走借户后能否整组放置，上一刻过热的支路不接收新分配。每 30 秒调度，排空仍占用 30 秒。'))
    width=getattr(samples[0].flows[0],'block_tokens',512)
    if width!=512:
        out=[dict(d,text=d['text'].replace('每块 512 个 token',f'每块 {width} 个 token'))
             if d['view']=='cache' and d['domain']=='storage' else d for d in out]
    if hasattr(samples[0].ledger,'increment'):
        out=[dict(d,text='峰值预留策略。每台主机 800 W 空闲预算，满载增量按 5160 W 除以配置效率向上取整。整机全计，分配半卡的作业按占用比例向上取整，排空期间继续预留。')
             if d['view']=='branch' and d['domain']=='power' else d for d in out]
    if hasattr(samples[0].flows[0],'receiver'):
        out.append(dict(key='destination',domain='storage',view='staging',revision=1,valid_from=0,available_time=0,
            text='接收区按输入向上取整到 16 token 块。在解码角色在线且接收空间足够时才发起跨阶段传输。接收区在物理完成时归还，业务超时不会提前释放。'))
    if 'receive_loan'in getattr(world,'action_help',{}):
        order='1 后服务 0' if world.long_first else '0 后服务 1'
        out.append(dict(key='destination-loan',domain='storage',view='staging',revision=1,valid_from=0,available_time=0,
            text='receive_limit_bytes 为名义份额。额外可借比例按另一服务的名义额度计算，只能借当时空闲部分。每步先服务 '+order+'。到期不再新借，既有占用不被强制撤销。'))
    if 'poll'in getattr(world,'action_help',{}):
        out.append(dict(key='withdrawals',domain='storage',view='staging',revision=1,valid_from=0,available_time=0,
            text='客户超时可另行发出撤回。目的站按全局秒数的整数倍检查已到通知，检查时已完成的不能撤回。已部分发送的要传完再释放接收区，跳过后续解码。已排入缓存写队的继续写。客户履约仍归原站点。'))
    return out
