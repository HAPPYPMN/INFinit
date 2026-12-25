"""A customer's delivery history grouped by origin, separate from the physical destination."""
from .projection import stable
EVENTS=('offered','attempts','routed','deferred','diverted','retries','success','timeout','late','rejected','protected','unavailable','physical_done','physical_refusal','late_refusal')
STOCK=('pending','inflight','in_backoff')
def project(history,lens):
    table=[]
    width=lens.period
    for end in range(width,len(history)+1,width):
        group=[t['business']for t in history[end-width:end]]
        for k,c in group[-1]['contracts'].items():
            observed=end+1
            row=dict(event_time=end,observation_time=observed,available_time=observed+lens.lag,
                valid_from=end-width,valid_to=end,window_s=width,revision=1,source='simulated',quality='observed')
            row['site' if lens.schema=='A'else 'cluster']=k
            if lens.spatial=='service':row['account']=c['client']
            row['deadline_s']=c['deadline_s']
            if lens.access!='reader':row['retry_s']=c['retry_s']
            counts=[t['reported'][k]for t in group]
            missing=int(stable([k,'delivery',end])[:12],16)/16**12>=lens.reliability
            if missing:row['quality']='missing'
            extra=()
            if 'withdrawals'in group[-1]:
                extra=('terminated',) if lens.access=='reader' else ('requested_stop','notified','obsolete','terminated')
            for name in EVENTS+extra:row[name]=None if missing else sum(x.get(name,0)for x in counts)
            for name in STOCK:row[name]=None if missing else counts[-1].get(name,0)
            table.append(row)
    return table
