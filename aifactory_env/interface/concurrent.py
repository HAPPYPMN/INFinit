"""One controlled branch with concurrent synthetic traffic. No future arrivals or private capacity readout."""
from .gateway import require,Refused

def concurrent_sample(world,q):
    # Require one positive workload per active pool. No uncontrolled field is forwarded.
    loads=q.get('loads')
    require(type(loads)is dict and set(loads)==set(world.pools)and len(loads)>=2 and
        all(type(n)is int and 1<=n<=200_000_000_000 for n in loads.values()),'loads')
    twin=world.probe_snapshot()
    twin.arrivals=twin.arrivals[:twin.cursor]
    try:
        bookings=[twin.schedule(k,'profile',duration=q['window'],bytes_s=loads[k])for k in sorted(loads)]
    except ValueError as e:raise Refused('rejected: '+str(e))
    start=bookings[0]['effective'];stop=bookings[0]['expires']
    ticks=[x for x in twin.run(stop)if x['end']>start]
    assert len(ticks)==q['window']and all((b['effective'],b['expires'])==(start,stop)for b in bookings)
    rows=[r for t in ticks for r in t['rows']]
    return dict(mode='active_branch',window=[start,stop],assumption='no new arrivals',
        tests={k:dict(offered_bytes=loads[k]*len(ticks),served_bytes=sum(r['grant'][3]for r in rows if r['site']==k))
           for k in sorted(loads)},all_charged_bytes=sum(sum(r['grant'])for r in rows),
        uncertainty='Includes other traffic on the same branch. Observed total is a lower bound on capacity, not a service guarantee.')
