

"""Synthetic platform directory and observation plane. No access to a commission or grader."""
from collections import defaultdict,Counter
from aifactory_env.interface.projection import stable
from aifactory_env.plant.config import draw

# keys, system owner, protocol, required right, update semantics, terminology
ASSETS={
 'names':('Luma','api','basic','登记变更','业务接入、技术 QID 与执行集群'),
 'pods':('编排','sql','basic','30s+6','Pod 运行位置与角色、对应的执行服务'),
 'mounts':('存储','api','config','30s+7','QFS 客户端挂载实例与打开时的资源池'),
 'defaults':('存储','api','config','配置生效后2s','集群接入模板历史'),
 'endpoint':('网络','api','basic','上线登记','端点、接入域与设备类型'),
 'access_log':('存储','metric','attribution','30s+12','进程级文件访问流和采集完整性'),
 'nic_total':('网络','metric','basic','30s+5','整机网口累计读写量，含同机业务'),
 'change':('编排','api','basic','30s+7','分批重挂记录'),
 'gpu_alias':('资产','sql','basic','静态','设备插槽、主机与机架归属'),
 'luma_routes':('网关','sql','basic','30s+8','请求归属和实际执行位置，含模型工件版本')}
GUIDES=[
('业务平台','Luma 服务命名',1,0,0,'Luma 是调用推理服务的业务平台。QID 是区分大小写的三段式技术服务标识。按地域、部署 site 和业务线限定，不能只按短名跨集群拼接。技术部署的 QID、执行框架的 QID、结算应用是三类身份。域内执行卷用 svc，底表也叫 service。'),
('编排','角色与租约',1,0,0,'RolePod 按执行卷管理一组实例。p 开头为 prefill，d 为 decode。worker 是 Pod 标识。目标副本、持有、排空及实际服务分开统计。实际承载实例以窗末快照为准。'),
('存储','旧接入说明',1,0,121,'早期单集群使用前端单口接入，设备清单曾按机型标注接入侧。该经验只适用于旧集群，不能外推到混合部署。'),
('存储','QFS 绑定',2,121,0,'QFS 是共享文件存储。KV 外置读写由 P 角色的客户端发起。模板按集群配置，已有进程换模板后可继续持有旧挂载，重挂才换资源池。挂载能说明配置，不能证明有访问。'),
('网络','前端与后端',2,0,0,'本机青口指前端 eth0 的 zRDMA 接入，白口指后端 eth1 及以上的硬件 rLink 接入。两边都能读写。硬件 RDMA 计数可能不含虚拟通道。按同域端点的 link_type 判别。'),
('存储','采集完整性',1,0,0,'访问记录按 client_id 和文件服务端点计字节。正数说明当窗发生访问。采集缺报或越权不能按零算，主机总流量不能分摊成单个 QID 的访问。进程额来自窗口内执行卷 I/O 按在线客户端分配的合成模型，未绑定的余量不分配给其他业务。'),
('设施','计量边界',1,0,0,'设备带外计量是整机交流输入。机柜还含背景功耗。支路准入依当前预留和额定上限判断，历史均值只能说明过去负载。'),
('训练','任务与试验',1,0,0,'一次训练可能有多个尝试。排空完成后资源才可重新分配。成组任务需要不同主机同时有满足核数和卡位要求的资源，半卡总量足够不保证可用。'),
('网关','签入和最终交付',1,0,0,'origin 是原属站，destination 是实际执行站。请求绑定版本只发生在入场时。交付按成功结算窗认领，超时后完成不补按期份额。'),
('推理','处理池',1,0,0,'接收区按完整批次装箱。互借只允许使用对方未占用的空间，已经进入的批次不能强制挤走。控制器按过去的排队和流量调目标，目标下达后还要调度加载。'),
('后训练','持久化和同步',1,0,0,'版本同步按全局时刻进行，不从申请时重新计周期。样本库存会随版本变化过期。累计消耗、当前 work 和最近可恢复检查点都不同。')]
ACCESS={'operator':{'basic','config','attribution'},'platform':{'basic','config'},'observer':{'basic'}}
def docs(at):
    for team,title,ver,lo,hi,txt in GUIDES:
        if lo<=at:
            yield dict(team=team,title=title,version=ver,valid_from=lo,valid_to=hi if hi and hi<=at else None,
                       published=lo,audience='basic',scope='跨集群',body=txt)

def identifier(*items):return stable(list(items))[:12]
def name(region,site,j):
    svc='unit-'+identifier(region,site,j)
    return dict(site=site,business='Luma' if j==0 else 'Quartz',qid='luma.terra.talk' if not j else 'quartz.relist.main',
                svc=svc,cluster=region+'-'+site,service=j)
def plane(site,i,rev):
    return (i+int(site=='B')+rev)%2

def project(cell,region,spec,at):
    """Closed windows only. Topology references use cluster-local IDs, never billing assignments."""
    rows=defaultdict(list)
    seed=spec['revision_seed'];switch=spec.get('change_s',180)
    def add(key,end,lag,**kw):
        if end+lag<=at:rows[key].append(dict(region=region,end=end,published=end+lag,**kw))
    s=cell.e._session
    for site,p in s.world.pools.items():
        for j in (0,1):add('names',0,0,**name(region,site,j))
        for side in (0,1):
            add('endpoint',0,0,site=site,pool=f'fs-{side}',addr='edge-'+identifier(region,site,side),
                ifname='eth1' if side else 'eth0',link_type='rLink' if side else 'zRDMA')
        for rev,t in enumerate((0,switch)):
            add('defaults',t,2,site=site,cluster=region+'-'+site,revision=rev+1,effective=t,pool='fs-'+str(plane(site,seed,rev)))
        for h in p.ledger.hosts:
            for slot in range(h['slots']):
                add('gpu_alias',0,0,site=site,host=h['host'],slot=slot,gpu='card-'+identifier(site,h['host'],slot),rack=h['rack'])
    prior={};cumulative=Counter()
    for end in range(30,min(cell.t,at)+1,30):
        block=s.history[end-30:end]
        routes=Counter()
        for tick in block:
            for _,orig,dest,v,_,n in tick['business']['bindings']:routes[orig,dest,v]+=n
        for (origin,dest,v),n in routes.items():
            add('luma_routes',end,8,origin=origin,destination=dest,version=v,bound=n)
        for z,row in enumerate(block[-1]['rows']):
            site=row['site'];clients=defaultdict(list)
            for h in row['operations']['frame']:
                host=h['host']
                for lease,role,state,_,_ in h['reservations']:
                    if role not in ('p0','p1','d0','d1'):continue
                    j=int(role[1]);worker='pod/'+lease
                    add('pods',end,6,site=site,worker=worker,host=host,role=role,state=state,svc=name(region,site,j)['svc'])
                    if role[0]!='p' or state not in ('serving','draining'):continue
                    # Existing clients may remain on their old pools until the rolling remount reaches them.
                    cut=switch+30*(draw(seed,site,lease,'remount')%spec.get('waves',4))
                    rev=int(end>cut or (lease not in prior and end>switch))
                    rev=max(rev,prior.get(lease,0))
                    if lease in prior and rev!=prior[lease]:add('change',end,7,site=site,worker=worker,event='remount',effective=end-30)
                    prior[lease]=rev
                    side=plane(site,seed,rev);client='c-'+identifier(site,lease,rev)
                    add('mounts',end,7,site=site,worker=worker,client_id=client,pool='fs-'+str(side),revision=rev+1)
                    if state=='serving':clients[j].append((client,host,side))
            for j in (0,1):
                participants=sorted(clients[j])
                if not participants:continue
                issued=sum(t['rows'][z]['traffic'][j]['spent'][k]for t in block for k in (0,4))
                share,extra=divmod(issued,len(participants))
                for rank,(client,host,side) in enumerate(participants):
                    vol=share+int(rank<extra)
                    actual=side
                    if spec.get('failover') and spec['failover'][0]<end<=spec['failover'][1] and site=='A':actual=1-side
                    gap=draw(seed,site,client+str(end),'missing')%10000<spec.get('missing_bp',0)
                    add('access_log',end,12,site=site,client_id=client,addr=None if gap else 'edge-'+identifier(region,site,actual),
                        bytes=None if gap else vol,quality='missing' if gap else 'ok')
                    cumulative[host,actual]+=vol
                assert sum(share+int(i<extra)for i in range(len(participants)))==issued
            for host in {h['host']:None for h in row['operations']['frame']}:
                for side in (0,1):
                    # Synthetic unlabelled host traffic. No claim about the physical performance of either plane.
                    cumulative[host,side]+=draw(seed,site,host+str(end),str(side))%10**7
                    add('nic_total',end,5,site=site,host=host,ifname='eth1' if side else 'eth0',counter_bytes=cumulative[host,side])
    return rows
