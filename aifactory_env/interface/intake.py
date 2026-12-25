"""Additional public business account. Uses only the past journal and the observation profile."""
from .work_orders import WorkSession
from .projection import stable
from .health import missing


def project(history,lens):
    width=lens.period
    rows=[]
    for end in range(width,len(history)+1,width):
        group=[t['business']['intake'] for t in history[end-width:end]]
        for k,last in group[-1].items():
            row=dict(event_time=end,observation_time=end+1,available_time=end+1+lens.lag,
                     valid_from=end-width,valid_to=end,window_s=width,source='simulated',
                     quality='observed',revision=1,pending=last['pending'],last_rate=last['rate'])
            row['site' if lens.schema=='A'else 'cluster']=k
            for name in ('inquiries','signed','declined','success','timeout','rejected','late','late_refusal'):
                row[name]=sum(item[k].get(name,0) for item in group)
            if int(stable([k,'intake',end])[:12],16)/16**12>=lens.reliability:
                missing(row)
            rows.append(row)
    return rows


class IntakeSession(WorkSession):
    def refresh(self):
        super().refresh()
        if self.lens.access!='reader' and 'intake' in self.extra_actions:
            self.catalog['intake']=(
                '只含可选增量，按原属站点汇总。inquiries 询单，signed 新签，declined 未接，均按份。'
                '只有已签份数会进入 delivery.offered。success、timeout、rejected、late、late_refusal 按事件窗口结算，'
                '可来自早先签单。pending 是窗末未结算份数，last_rate 是最后一秒的新增签入上限（份/秒）。')
            self.tables['intake']=project(self.history,self.lens)
