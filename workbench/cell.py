from .desk import Desk
from .common import digest
from .demand import transform

class Cell(Desk):
    """A physical pair with a common upstream link and store, independent of other pairs."""
    def __init__(self,c):
        if 'load' not in c:
            super().__init__(c)
            return
        super().__init__(dict(c,start=0))
        self.case=c
        x=self.e._session
        assert x.world.t==0 and not x.history and x.world.cursor==0
        tape,meta=transform(c['load'],c['stop'])
        assert not {r[1]for r in tape}.intersection(r[1]for r in getattr(x.world,'optional',()))
        x.world.arrivals=tape
        self.e.provenance={'operations':self.e.provenance['operations'],'trace':meta,'config':digest(c['world']),'topology':self.e.provenance['topology']}
        self.e.advance(c['start'])
        self.publish()

