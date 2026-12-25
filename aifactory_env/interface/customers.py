"""Optional external client instrumentation. No latent parent map or unissued future traffic."""
from .intake import IntakeSession
from .projection import stable
from .health import missing

def project(history,lens):
    width=lens.period
    queued=0
    for end in range(width,len(history)+1,width):
        entries=[t['business']['continuation']for t in history[end-width:end]]
        events=[item for e in entries for item in e['events']]
        last=entries[-1]['waiting']
        released=[at-ms for u,p,ms,at in events if at is not None]
        row=dict(event_time=end,valid_from=end-width,valid_to=end,window_s=width,observation_time=end+1,
                 available_time=end+1+lens.lag,revision=1,source='simulated',quality='observed',
                 intents=last-queued+len(events),pending=last,peak=max(e['waiting']for e in entries),
                 submitted=len(released),lost=len(events)-len(released),delayed=sum(x>0 for x in released),
                 wait_s=sum(released)/1000)
        queued=last
        if int(stable(['followups',end])[:12],16)/16**12>=lens.reliability:missing(row)
        yield row

class CustomerSession(IntakeSession):
    def __init__(self,*args,customer_stream=False,**kwargs):
        if type(customer_stream)is not bool:raise ValueError('collector flag')
        self.customer_stream=customer_stream
        super().__init__(*args,**kwargs)
    def refresh(self):
        super().refresh()
        if self.customer_stream and self.lens.access!='reader' and hasattr(self.world,'continuation'):
            self.catalog['followups']=('全厂客户侧采集，仅跟踪需要等上一轮的后续意向。intents 新出现，submitted 实际进入服务，'
                'lost 客户放弃未下单，pending 窗末仍等待，peak 各秒末等待峰值。delayed 是推迟进入的份数，'
                'wait_s 是本窗进入服务的各后续意向累计等待秒数。服务合同从实际进入开始计时。')
            self.tables['followups']=list(project(self.history,self.lens))
