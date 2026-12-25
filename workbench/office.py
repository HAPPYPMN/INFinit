import json,sqlite3
from collections import defaultdict
from .cell import Cell
from .common import pack,wire,digest
from .knowledge import ASSETS,ACCESS,docs,project
from .query import sql

FIELDS={k:'region end published '+v for k,v in dict(names='site business qid svc cluster service',
   pods='site worker host role state svc',mounts='site worker client_id pool revision',
   defaults='site cluster revision effective pool',endpoint='site pool addr ifname link_type',
   access_log='site client_id addr bytes quality',nic_total='site host ifname counter_bytes',
   change='site worker event effective',gpu_alias='site host slot gpu rack',luma_routes='origin destination version bound').items()}

FIRST=dict(names=0,pods=36,mounts=37,defaults=2,endpoint=0,access_log=42,nic_total=35,change=37,gpu_alias=0,luma_routes=38)

class Office(Cell):
    def __init__(self,c,mode='open',eager=False):
        self.fed=c['federation'];self.home=self.fed['home'];self.eager=eager
        self._views={}
        primary=self.fed['cells'][self.home]['case']
        super().__init__(primary)
        self.case=dict(c,load=primary['load'])
        self.display=mode
        self.members={self.home:self}
        if eager:
            for k in self.fed['cells']:self.get_cell(k)
        if mode=='packet':
            for req in c['attachment_requests']:self.ask(req)
            assert [s['ref']for s in self.steps]==[r[0]for r in c['attachment_index']]
    def right(self,area):return self.fed['cells'][area]['role']
    def get_cell(self,area):
        if area not in self.fed['cells']:raise ValueError('unknown region')
        if area not in self.members:self.members[area]=Cell(self.fed['cells'][area]['case'])
        c=self.members[area]
        if c.t<self.t:c.e.advance(self.t);c.publish()
        assert c.t==self.t
        return c
    def material(self,area,at):
        c=self.get_cell(area)
        if area not in self._views or self._views[area][0]!=at:
            self._views[area]=(at,project(c,area,self.fed['cells'][area]['config'],at))
        return self._views[area][1]
    def local(self,q,a):
        self.use.update(credits=1,rows=len(a.get('rows',[])))
        return super().local(q,a)
    def ask(self,q):
        if type(q)!=dict or type(q.get('op'))!=str:return super().ask(q)
        op=q['op'];area=q.get('region',self.home)
        if type(area)!=str or area not in self.fed['cells']:return self.local(q,dict(error='unknown region'))
        if op in ('assets','kb','api','metric','sql','regions','index'):
            try:a=self.external(q,area)
            except PermissionError:a=dict(error='forbidden',role=self.right(area))
            except sqlite3.Error as e:a=dict(error='SQL '+str(e)[:250])
            except (KeyError,IndexError,TypeError,ValueError,OverflowError) as e:a=dict(error='invalid request '+str(e)[:140])
            return self.local(q,a)
        req={k:v for k,v in q.items() if k!='region'}
        if area!=self.home:
            if op not in ('probe','lookup','read','schema','search','fetch','collect','catalog','describe','query'):
                return self.local(q,dict(error='outside posting'))
            remote=self.get_cell(area)
            before=remote.use.copy()
            ref,a=remote.ask(req)
            self.use.update(remote.use-before)
            return super().local(q,dict(a,region=area))
        ref,a=super().ask(req)
        self.steps[-1]['request']=q
        if op=='wait' and 'error' not in a and self.eager:
            for area in list(self.members):self.get_cell(area)
        return ref,a
    def external(self,q,area):
        op=q['op'];at=q.get('asof',self.t)
        if type(at)!=int or not 0<=at<=self.t:raise ValueError('asof')
        valid={'op','region','offset','limit','asof'} | dict(api={'asset','where'},metric={'asset','where','from_s','to_s'},
              sql={'views','statement','regions'},regions=set(),assets={'term'},index={'term'},kb={'term'})[op]
        if set(q)-valid:raise ValueError('unsupported fields '+str(sorted(set(q)-valid)))
        if op=='sql':
            areas=q.get('regions',[area])
            if areas=='*':areas=list(self.fed['cells'])
            if not isinstance(areas,list) or not areas or len(set(areas))!=len(areas):raise ValueError('regions')
            return sql(self,q,areas,at)
        if op=='regions':
            rows=[dict(region=k,clusters=[k+'-A',k+'-B'],rights=self.right(k),shared_scope=k,posting=k==self.home)for k in self.fed['cells']]
        elif op in ('assets','index','kb'):
            cat=[dict(asset=k,team=team,interface=method,scope=area,permission=role,allowed=role in ACCESS[self.right(area)],cadence=tick,description=desc,
                    fields=FIELDS[k])for k,(team,method,role,tick,desc)in ASSETS.items()]
            if op=='kb':rows=list(docs(at))
            if op=='assets':rows=cat
            if op=='index':
                if self.display!='index':raise PermissionError
                rows=cat+[dict(team=d['team'],title=d['title'],published=d['published'],terms=d['body'])for d in docs(at)]
                rows.extend(dict(asset=k,description=v)for k,v in self.get_cell(area).e._session.catalog.items() if k in self.get_cell(area).e._session.tables)
            term=q.get('term','').lower();rows=[r for r in rows if term in pack(r).lower()]
        else:
            name=q['asset']
            if name not in ASSETS:raise ValueError('unknown asset')
            if ASSETS[name][2] not in ACCESS[self.right(area)]:raise PermissionError
            if ASSETS[name][1]!=op:raise ValueError('use '+ASSETS[name][1])
            data=self.material(area,at).get(name,[])
            lo,hi=q.get('from_s',0),q.get('to_s',at)
            if not 0<=lo<=hi<=at:raise ValueError('time')
            where=q.get('where',{})
            if not isinstance(where,dict) or set(where)-set(FIELDS[name].split()):raise ValueError('where')
            rows=[r for r in data if lo<=r['end']<=hi and all(r[k]==v for k,v in where.items())]
            if not rows and at<FIRST[name] or op=='metric' and not rows and hi>=30 and ((lo+29)//30*30 or 30)+FIRST[name]-30>at:
                return dict(rows=[],status='unpublished',next=None,asof=at)
        off,lim=q.get('offset',0),q.get('limit',100)
        if type(off)!=int or type(lim)!=int or off<0 or not 1<=lim<=500:raise ValueError('page')
        return dict(rows=rows[off:off+lim],next=off+lim if len(rows)>off+lim else None,
                    asof=at,count=len(rows),status='empty' if not rows else 'ok')
    def close_all(self):
        for area in self.fed['cells']:
            c=self.get_cell(area)
            if c is not self:c.e.advance(c.case['stop']);c.publish()
        return {k:s.e.audit()for k,s in self.members.items()}

