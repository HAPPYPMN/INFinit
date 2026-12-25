"""Host-only reconstruction of outcomes. No client invokes this through ask()."""
import json,hashlib
from .interface.gateway import journal

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def audit(session):
    h=session.history; w=session.world
    if not h:raise ValueError('no completed tick')
    by_site={k:sum(n for t in h for op,uid,site,n,*_ in t['business']['orders']if site==k and op=='success')for k in w.pools}
    deadlines={(r['site'],u):d['due']for t in h for r in t['rows']for op,u,attempt,d in r['batch']['events'] if op=='waiting' and not attempt}
    finished={r['site']+'/'+u:v[6] for r in h[-1]['rows'] for u,v in r['batch']['states'].items() if v[6]>=0}
    on_time=sorted(k+'/'+u for (k,u),due in deadlines.items() if 0<=finished.get(k+'/'+u,-1)<=due)
    margins=[min(min(m[6]-m[2],49000-m[5]) for r in t['rows'] for m in r['meters'])for t in h]
    for t in h:
        if sum(sum(r['grant'])for r in t['rows'])>t['network_budget'] or sum(sum(r['flush'])for r in t['rows'])>t['backend_budget']:
            raise ArithmeticError('shared budget')
    optional={field:sum(r.get(field,0)for t in h for r in t['business'].get('intake',{}).values())for field in ['signed','success','timeout','declined']}
    return dict(through=w.t,by_site=by_site,settled=sum(by_site.values()),optional=optional,on_time=on_time,finished=finished,
        energy_kwh=sum(m[2]for t in h for r in t['rows']for m in r['meters'])/3600000,
        durable={r['site']:r['job']['checkpoint']for r in h[-1]['rows']},
        pending=sum(r['inflight'] for r in h[-1]['business']['reported'].values()),margin_w=min(margins),
        over_s=sum(v<0 for v in margins),physical=digest(journal(w,h)),topology=digest(w.topology),
        cooling={k:digest(p.ledger.zone.history)for k,p in w.pools.items()if p.ledger.zone})


def balances(session):
    """Distinguish outstanding obligations from physical residue and new capacity."""
    result={}
    for i,(k,pool) in enumerate(session.world.pools.items()):
        b=[t['business']['reported'][k] for t in session.history]
        rows=[t['rows'][i] for t in session.history]
        work={u:dict(due=x.request.due,phase=x.phase,attempts=x.attempt,finish=x.finish if x.finish>=0 else None,
                unsaved=x.done-x.durable,committed=x.durable,
                status=('on_time' if x.finish<=x.request.due else 'late') if x.finish>=0 else
                       ('overdue' if session.world.t>=x.request.due else 'open'))
                for u,x in pool.jobs.items()}
        delivery={field:sum(x.get(field,0)for x in b) for field in
                  ('offered','success','timeout','rejected','late','terminated')}
        delivery.update(unsettled=b[-1]['pending'],inflight=b[-1]['inflight'],backoff=b[-1]['in_backoff'])
        if delivery['offered']!=sum(delivery[n]for n in ('success','timeout','rejected','unsettled')):
            raise ArithmeticError('business balance')
        result[k]=dict(delivery=delivery,work=work,held_role_host_s=sum(sum(r['held'])for r in rows),
                       batch_host_s=sum(r['batch']['hosts']for r in rows),
                       boot_read_bytes=sum(r['flush'][-2] for r in rows),
                       boot_sent_bytes=sum(r['grant'][-2] for r in rows),
                       service_hosts=sum(rows[-1]['live'][:4]),standby=pool.ledger.reserved,
                       transferred=pool.commissioned,stable_version=pool.release.stable,
                       discarded_samples=sum(r['job']['discard'] for r in rows),
                       lost_work=sum(r['job']['lost'] for r in rows),
                       denied_placements=sum(r['denied'] for r in rows if r['start']%30==0))
    return result
