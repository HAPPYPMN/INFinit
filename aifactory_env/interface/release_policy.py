"""Optional published service governance. No access to workload, version instances or future state."""
from .knowledge import DOCS

def with_policy(process,docs=DOCS,*,published=0):
    if type(published)is not int or published<0:raise ValueError('publication time')
    if not process.enable:return list(docs)
    facts=[
        f'发布规程。候选在检查和加载阶段可被暂缓。试用比例在分流开始时确定，按请求组抽样，持续 {process.trial_s} 秒，不保证实际份额。试用结束后先由稳定版接单，待试用请求全部结算再做决定。',
        f'发布规程。试用不足 {process.evidence} 份会保留原稳定版。样本足够且拒绝与超时份数之和占比不超过 {process.failure_bp} 个基点则晋升，超过则回退。回退不追溯既往请求。检查点发布按最新可用版本，不要求版本号连续。',
        '发布规程。隔离阻止被指定版本接收新单。稳定版被隔离时，未分给候选的流量改由本地基线版 0 处理。隔离到期后按当时的发布状态分流。已有请求保留原权重绑定。各版共享同一服务组的处理能力。',
        '发布规程。解码测试比较同一批固定长度样本在基准版与所选版本上的结果。两个计数都可能达到样本上限，不能据此断定速度相同。试验不占现场队列，不保证客户交付。']
    return list(docs)+[dict(key='release-rule-'+str(i),domain='operations',view='control',text=v,
        revision=1,valid_from=0,available_time=published)for i,v in enumerate(facts)]
