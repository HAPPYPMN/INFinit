"""Opt-in submitted order specifications and binned transmission queue telemetry. No engine imports."""
from dataclasses import dataclass
from .projection import stable

@dataclass(frozen=True)
class Reporting:
    specifications:bool=False
    bin_bytes:int=0
    def __post_init__(self):
        if type(self.specifications)is not bool or type(self.bin_bytes)is not int or self.bin_bytes<0:
            raise ValueError('invalid report configuration')

def project(history,lens,work_orders,config):
    catalog={};tables={}
    if lens.access!='facilities'or lens.spatial!='service':return catalog,tables
    key='site'if lens.schema=='A'else 'cluster'
    if config.specifications:
        catalog['order_specs']='已提交的作业申请。每个工单窗末一行，目标为逻辑计算单位，ranks 为整组成员数，interruptible 表示允许因借用回收而中断。缺测不展开工单。'
        specs={};out=tables['order_specs']=[]
        for t in history:
            for r in t['rows']:
                for stage,u,i,x in r['batch']['events']:
                    if stage=='waiting'and not i:specs[r['site'],u]=(t['end'],x)
        for r in work_orders:
            item={k:r[k]for k in (key,'event_time','observation_time','available_time','window_s','valid_from','valid_to','revision','source','quality','job')}
            if r['quality']=='observed':
                end,x=specs[r[key],r['job']]
                assert end<=r['event_time']
                item.update(target_units=x['target'],ranks=x['ranks'],interruptible=x['interruptible'])
            else:item.update(target_units=None,ranks=None,interruptible=None)
            out.append(item)
    unit=config.bin_bytes
    if unit:
        catalog['link_queue']='按站点、服务、窗末报告。最后一步开始时已进入传输队列且这一步未传完的净字节，未含同一步新加入。lower_bytes 按 bin_bytes 字节向下取整，真实值小于下界加一档。'
        out=tables['link_queue']=[]
        for end in range(lens.period,len(history)+1,lens.period):
            for r in history[end-1]['rows']:
                ok=int(stable([r['site'],'link_queue',end])[:12],16)/16**12<lens.reliability
                for j,stream in enumerate(r['traffic']):
                    debt=stream['eligible_debt'][2]
                    assert debt>=0
                    out.append(dict(**{key:r['site']},event_time=end,observation_time=end+1,
                        available_time=end+1+lens.lag,valid_from=end-lens.period,valid_to=end,window_s=lens.period,
                        revision=1,source='simulated',quality='observed'if ok else'missing',service=j,
                        bin_bytes=unit,lower_bytes=unit*(debt//unit)if ok else None))
    return catalog,tables

class PlanningReports:
    """Mixin on a WorkSession. Ordinary schema/read/page/budget behavior comes from its gateway."""
    def __init__(self,*args,reporting=Reporting(),**kwargs):
        self.reporting=reporting
        super().__init__(*args,**kwargs)
    def refresh(self):
        super().refresh()
        if 'work_orders'not in self.catalog:return
        catalog,tables=project(self.history,self.lens,self.tables['work_orders'],self.reporting)
        assert not self.catalog.keys()&catalog.keys()and not self.tables.keys()&tables.keys()
        self.tables.update(tables);self.catalog.update(catalog)
