"""Observable aggregates and lease end stocks. Never receives a future job plan."""
CATALOG={
    'production':'有限作业的窗末状态。交付以最终写完为准。迟交与未决分开，未决含已到期仍未交付。read_bytes 为恢复读取。',
    'rights':'租户名义份额、占用和新借用上限。均以半卡计。排空期间仍占用。租约不因额度调整自动失效。',
    'assignment':'窗末有限作业租约成员。slot_ids 是该主机上的半卡序号，整卡由同序号整除 2 的两份组成。'
}
def catalog(lens):
    return {k:v for k,v in CATALOG.items()if k=='production' or lens.access!='reader' and lens.spatial=='service'}

def publish(put,lens,site,end,rows,hosts,requests,leases):
    for row in rows:
        for phase,uid,attempt,value in row['batch']['events']:
            if phase=='waiting' and not attempt:requests[uid]=value
            if phase=='allocated':leases[uid]=value
            elif phase in ('waiting','complete') and attempt:del leases[uid]
    b=rows[-1]['batch']
    states=b['states']
    put('production',site,end,submitted=len(states),waiting=sum(v[0]=='waiting' for v in states.values()),
        on_time=sum(0<=v[6]<=requests[u]['due']for u,v in states.items()),
        late=sum(v[6]>requests[u]['due']for u,v in states.items()),
        overdue=sum(v[6]<0 and end>=requests[u]['due']for u,v in states.items()),
        pending=sum(v[6]<0 for v in states.values()),hosts=b['hosts'],reserved_halves=b['occupied'],
        read_bytes=sum(r['batch']['read']for r in rows),write_bytes=sum(r['batch']['written']for r in rows),
        transfer_bytes=sum(sum(r['grant'][4:])for r in rows))
    if lens.access=='reader' or lens.spatial=='site':return
    for tenant,quota in b['grants'].items():
        used=b['usage'].get(tenant,0)
        put('rights',site,end,tenant=tenant,nominal=quota,limit=b['lend'],held=used,borrowed=max(used-quota,0),
            queued=sum(v[0]=='waiting' and requests[u]['tenant']==tenant for u,v in states.items()))
    for uid,devices in leases.items():
        job=requests[uid]
        state=states[uid]
        for i,(h,slots) in enumerate(devices):
            put('assignment',site,end,tenant=job['tenant'],job=uid,rank=i,attempt=state[1],phase=state[0],
                host=hosts[h]['host'],slot_ids=list(slots),cpu_cores=job['cores'],requested_halves=job['halves'],
                due_s=job['due'],committed=state[3])
