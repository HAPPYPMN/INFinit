"""A bounded simulation clock for an interactive client. No task or answer dependency."""
from .gateway import Gateway,require

class Session(Gateway):
    def __init__(self,*args,until,**kwargs):
        super().__init__(*args,**kwargs)
        if type(until)is not int or until<self.world.t or self.world.config.dt!=1:
            raise ValueError('interactive clock requires a bounded one-second world')
        self.until=until

    def dispatch(self,q):
        if q['op']!='wait':
            reply=super().dispatch(q)
            if q['op']=='catalog':
                reply['operations'].append('wait')
                reply['wait']=dict(until=self.until,unit='s',cost=self.lens.price,
                    effect='Advance this simulation by seconds (positive integer), including pending actions and controllers. No observation returned. Probe analysis budget is separate.')
            return reply
        require(set(q)=={'op','seconds'} and type(q['seconds'])is int and q['seconds']>0,'wait_interval')
        start=self.world.t
        stop=start+q['seconds']
        require(stop<=self.until,'beyond_horizon')
        require(self.credits>=self.lens.price,'budget')
        self.credits-=self.lens.price
        self.advance(stop)
        return dict(start=start,end=stop)
