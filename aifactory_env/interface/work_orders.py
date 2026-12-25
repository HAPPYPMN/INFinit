"""Public lifecycle of submitted batch orders. No access to unsubmitted demand."""
from .session import Session
from .projection import stable
from .health import missing

def timeline(history,lens):
    table=[]
    sitekey='site' if lens.schema=='A' else 'cluster'
    submitted={}
    span=lens.period
    for end in range(span,len(history)+1,span):
        for tick in history[end-span:end]:
            for row in tick['rows']:
                for phase,uid,attempt,data in row['batch']['events']:
                    if phase=='waiting' and not attempt:
                        submitted[row['site'],uid]=data
        for row in history[end-1]['rows']:
            k=row['site']
            meta={sitekey:k,'event_time':end,'observation_time':end+1,
                  'available_time':end+1+lens.lag,'window_s':span,
                  'valid_from':end-span,'valid_to':end,'revision':1,'source':'simulated','quality':'observed'}
            if int(stable([k,'orders',end])[:12],16)/16**12>=lens.reliability:
                # A single gap hides even the count of submitted requests.
                gap=dict(meta,job=None,tenant=None,requested_s=None,due_s=None,phase=None,attempt=None,
                         committed=None,finish_s=None,requested_halves=None)
                missing(gap)
                table.append(gap)
                continue
            for uid,state in row['batch']['states'].items():
                d=submitted[k,uid]
                table.append(dict(meta,job=uid,tenant=d['tenant'],requested_s=d['release'],due_s=d['due'],
                    requested_halves=d['ranks']*d['halves'],phase=state[0],attempt=state[1],
                    committed=state[3],finish_s=None if state[6]<0 else state[6]))
    return table

class WorkSession(Session):
    def refresh(self):
        super().refresh()
        if 'assignment' in self.catalog:
            self.catalog['work_orders']=(
                '已提交的有限作业，按站点、作业和窗末时刻每项一行。requested_halves 是整组申请的半卡数。'
                'finish_s 为最终保存完成时间，正常采集下空值表示尚未交付。phase 是租约阶段，晚于交付才可能释放。'
                '缺测时一个站点只有一条空记录，无法判断数量。')
            self.tables['work_orders']=timeline(self.history,self.lens)
