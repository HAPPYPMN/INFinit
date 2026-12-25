"""AIFactoryEnv research distribution. Only exchange JSON requests/replies with a client."""
import copy
from .sources import presets
from .world import create
from .access import Session
from .interface.projection import Lens,PRESETS
from .audit import digest,audit

class Environment:
    def __init__(self,config,observation='standard',until=1200,budget=None):
        self.config=copy.deepcopy(presets()[config] if isinstance(config,str) else config)
        w,self.provenance=create(self.config)
        self.provenance.update(config=digest(self.config),topology=digest(w.topology))
        self.observation=copy.deepcopy(observation)
        observation=copy.deepcopy(observation)
        publication=observation.pop('publication',{}) if isinstance(observation,dict) else {}
        lens=PRESETS[observation] if isinstance(observation,str) else Lens(**observation)
        self._session=Session(w,[],lens,publication=publication,until=until,**(budget or {}))
    def ask(self,request):
        return self._session.ask(request)
    def advance(self,until):
        if type(until)!=int or until>self._session.until or until<self._session.world.t:raise ValueError('horizon')
        self._session.advance(until)
    def fork(self):
        return copy.deepcopy(self)
    def audit(self):
        return audit(self._session)
    def report(self):
        result=dict(input=self.provenance,outcomes=self.audit(),observations=digest(self._session.log))
        if self._session.world.industry:
            from .audit import balances
            result.update(observation_config=self.observation,balances=balances(self._session))
        return result

