from collections import Counter,defaultdict
from math import isclose
from aifactory_env.interface.gateway import journal

def check(doc):
    if not __debug__:raise RuntimeError('assertions required')
    h=doc['history']
    all_events=defaultdict(list)
    for site,events in doc['events'].items():
        for at,lease,i,role,phase,epoch in events:
            all_events[max(at,0),site].append((at,lease,i,role,phase))
    whole={}
    groups={}
    batches={}
    states={}
    boot=defaultdict(lambda:[0,0])
    terminal=Counter()
    active=Counter()
    staged=Counter()
    receivers=Counter()
    binding={}
    trials=defaultdict(Counter)
    routed={}
    pending=Counter()
    orders={}
    work=Counter()
    samples=Counter()
    images=Counter()
    checks=Counter()
    boards=Counter()
    last_signals=defaultdict(list)
    on_time=[]
    energy=0
    over=0
    for t,tick in enumerate(h):
        assert tick['end']==t+1
        rows=tick['rows']
        for key,budget in [('grant','network_budget'),('flush','backend_budget')]:
            assert sum(sum(r[key]) for r in rows)<=tick[budget]
        hot=False
        for uid,home,site,version,trial,n in tick['business']['bindings']:
            assert uid not in binding
            binding[uid]=(home,site,version,trial,n)
            if trial:
                assert home==site and version>0
                trials[home,version]['routed']+=n
        for op,uid,k,n,*data in tick['business']['orders']:
            if op=='route':
                assert binding[uid][0]==k and binding[uid][1]==data[0] and binding[uid][-1]==n
                active[k]+=n
                routed[uid]=n
            if op in ('success','rejected','timeout') and uid in binding and binding[uid][3]:
                trials[k,binding[uid][2]][op]+=n
            if (op in ('success','rejected','late','late_refusal','terminated') and uid in binding):
                routed[uid]-=n
                assert routed[uid]>=0
                active[k]-=n
            if op=='order':
                assert uid not in orders and n>0
                orders[uid]=[k,n,data[1]]
                pending[k]+=n
            if op in ('success','timeout','rejected'):
                assert orders[uid][0]==k and 0<n<=orders[uid][1]
                if op=='success':assert 1000*(t+1)<=orders[uid][2]
                if op=='timeout':assert orders[uid][2]<=1000*(t+1)
                orders[uid][1]-=n
                pending[k]-=n
                terminal[k,op]+=n
        for k,c in tick['business']['reported'].items():
            assert c['pending']==pending[k] and c['inflight']==active[k]
        for r in rows:
            k=r['site']
            plant=doc['infrastructure'][k]
            b=r['batch']
            ops=r['operations']
            policy=doc['policies'][k]
            for at,u,i,role,phase in all_events[t,k]:
                if phase=='allocated':
                    assert (k,i) not in whole
                    states[u]=(role,at)
                else:
                    assert whole[k,i][:2]==(u,role)
                    prev=whole[k,i][2]
                    assert phase in {'allocated':['draining','loading'],'loading':['ready','draining'],
                        'ready':['serving','draining'],'serving':['draining'],'draining':['released']}[prev]
                    if phase=='ready' and role!='train' and states[u][1]>=0:
                        assert boot[u]==[policy['image_mib']<<20]*2 and at>=states[u][1]+(doc['ready'][k] if policy['startup']=='configured' else 60)
                        checks['cold_ready']+=1
                    if phase=='serving':assert at-whole[k,i][3]==doc['config']['route_delay']
                    if phase=='released':assert at-whole[k,i][3]>=30
                if phase=='released':del whole[k,i]
                else:whole[k,i]=(u,role,phase,at)
            for phase,u,attempt,data in b['events']:
                if phase=='waiting' and not attempt:batches[u]=data
                if phase=='allocated':
                    assert u not in groups
                    req=batches[u]
                    assert len({i for i,_ in data})==len(data)==req['ranks']
                    if req['local']:assert len({plant[i]['port'] for i,_ in data})==1
                    groups[u]=data
                if phase in ('complete','waiting') and attempt:del groups[u]
            mask=Counter()
            cores=Counter()
            usage=Counter()
            for u,dev in groups.items():
                j=batches[u]
                if j['site']!=k:continue
                usage[j['tenant']]+=j['halves']*j['ranks']
                for i,slots in dev:
                    assert (k,i) not in whole and len(slots)==len(set(slots))
                    assert max(slots)<16 and min(slots)>=0
                    assert j['sku'] in ('any',plant[i]['sku'])
                    m=sum(1<<slot for slot in slots)
                    assert not mask[i]&m
                    mask[i]|=m
                    cores[i]+=j['cores']
                    assert cores[i]+plant[i]['other_cores']<=plant[i]['cores']
            assert usage==Counter(b['usage']) and sum(bin(m).count('1') for m in mask.values())==b['occupied']
            assert sum(usage.values())<=sum(b['grants'].values())
            for u,state in b['states'].items():
                j=batches[u]
                assert 0<=state[3]<=state[2]<=j['target']
                if state[6]>=0:
                    assert state[3]==j['target'] and state[6]<=t+1
                    if t+1==state[6] and state[6]<=j['due']:on_time.append(k+'/'+u)
            counts=Counter(v[1] for (site,i),v in whole.items() if site==k and v[2]=='serving')
            assert [counts[z] for z in ('p0','d0','p1','d1','train')]==r['live']
            assert not set(i for (s,i),v in whole.items() if k==s and v[2]=='serving')&set(r['condition']['nodes']['fenced'])
            for key,offer in [('grant','net'),('flush','io')]:
                assert len(r[key])==len(r[offer]) and all(0<=v<=o for v,o in zip(r[key],r[offer]))
            assert sum(r['grant'])<=r['local']
            z=r['condition']
            assert z['used_primary']<=z['primary'] and z['used_spare']<=z['spare']
            assert sum(x for _,x,y in ops['transfers'])==r['flush'][-2]
            assert sum(y for _,x,y in ops['transfers'])==r['grant'][-2]
            for u,x,y in ops['transfers']:
                assert boot[u][1]+y<=boot[u][0]
                boot[u][0]+=x
                boot[u][1]+=y
                assert boot[u][0]<=policy['image_mib']<<20
            j=r['job']
            work[k]+=j['progress']-j['lost']
            samples[k]+=j['generated']-j['discard']-j['consumed']
            images[k]+=j['write']-j['cancel']-j['flush']
            assert 0<=j['checkpoint']<=work[k]==j['work'] and j['pending']==images[k]>=0
            assert samples[k]==j['waiting']>=0
            assert j['consumed']==sum(n for v,n in j['reward']['accepted'])
            for evt in r['publication']['events']:
                if evt[1]=='decision' and evt[3] in ('promote','rollback','insufficient_traffic'):
                    tally=trials[k,evt[2]]
                    assert tally==Counter(evt[4])
                    n=tally['routed']
                    assert n==sum(tally[v] for v in ('success','rejected','timeout'))
                    pr=doc.get('release_policy',{})
                    expected='insufficient_traffic' if n<pr.get('evidence',100) else ('rollback' if
                        (n-tally['success'])*10000>n*pr.get('failure_bp',1500) else 'promote')
                    assert expected==evt[3]
                    checks['trial_decisions']+=1
            for number,stream in enumerate(r['traffic']):
                st=stream['staging']
                freed=r['withdrawal']['flows'][number] if 'withdrawal'in r else {}
                staged[k,number]+=sum(n*(x*131072+write) for u,n,x,hit,write in st['admissions'])
                staged[k,number]-=st['release_write']+st['release_context']+freed.get('source_freed',0)
                assert st['used']==staged[k,number]>=0 and (st['capacity'] is None or st['used']<=st['capacity'])
                if 'handoff' in st:
                    hv=st['handoff']
                    receivers[k,number]+=sum(charge for _,n,charge in hv['issued'])-hv['released']-freed.get('destination_freed',0)
                    assert receivers[k,number]==hv['used']>=hv['receiving']>=hv['left_payload']>=0
                    if number==1:assert receivers[k,0]+receivers[k,1]<=sum(s['staging']['handoff']['capacity'] for s in r['traffic'])
                    checks['receiver_seconds']+=1
                for pre,cap,spent,add,after in zip(*(stream[q] for q in ('before','cap','spent','added','after'))):
                    assert 0<=spent<=min(pre,cap) and pre-spent+add==after>=0
                admissions=stream['staging']['admissions']
                assert stream['saved']==sum(n*hit for _,n,x,hit,_ in admissions)
                assert all(0<=hit<x for _,n,x,hit,_ in admissions)
            for d in ops['decisions']:
                legit=[m for m in last_signals[k] if policy['signal_lag']<=t-m['at']<=policy['signal_ttl']]
                assert d['signal']==(legit[-1] if legit else None)
                assert all(change[1]==d['signal']['at'] for change in d['changes'] if change[0] in ('training','serve'))
            if ops['received']:last_signals[k].append(r['signal'])
            for i,f,ac,dc,aux,rack,limit,bg in r['meters']:
                assert isclose((dc+aux)/doc['config']['efficiency']+bg,ac)
                energy+=ac
                boards[k,i,f]+=dc
                hot|=ac>limit or rack>49000
            if (t+1)%30==0:
                by=Counter()
                for i,node in enumerate(ops['frame']):
                    assert all(-1e-8<=v<=1+1e-8 for v in node['cards'])
                    by[i//8,i%2]+=30*(440+605*sum(node['cards']))
                    assert sum(z[3] for z in node['reservations'])==(65535 if (k,i) in whole else mask[i])
                    if node['pool']=='standby':assert not node['reservations']
                    if sum(node['cards'])/8<.2<=max(node['cards']):checks['cold_mean_hot_card']+=1
                for (i,f),value in by.items():
                    assert isclose(value,boards[k,i,f],abs_tol=1e-5),(t,k,i,f,value,boards[k,i,f])
                    boards[k,i,f]=0
                checks['host_windows']+=len(plant)
            checks['site_seconds']+=1
        over+=int(hot)
    assert not any(at>=len(h) for at,k in all_events)
    return dict(checks=dict(checks),success=sum(n for (k,op),n in terminal.items() if op=='success'),
        timeout=sum(n for (k,op),n in terminal.items() if op=='timeout'),
        over_s=over,on_time=sorted(on_time),energy_kwh=energy/3600000)

def doc(e):
 s=e._session
 return dict(journal(s.world,s.history),policies=e.provenance['operations'],release_policy=vars(s.world.process),ready={k:p.ledger.ready_s for k,p in s.world.pools.items()})

def totals(h):
    def success(k):return sum(t['business']['reported'][k].get('success',0)for t in h[:540])
    batches=h[539]['rows'][0]['batch']['states']
    return dict(delivery=[success(site)for site in 'AB'],
        durable=[r['job']['checkpoint'] for r in h[539]['rows']],
        completed=[sum(t['rows'][0]['traffic'][j]['completed']for t in h[180:540])for j in range(2)],
        routed=sum(n for t in h[330:450]for _,_,dst,v,_,n in t['business']['bindings']if v==3 and dst=='B'),
        a2=batches.get('a2',[0]*7)[6],a3=batches.get('a3',[0]*7)[2],
        sync=sum(t%h[t]['rows'][1]['operations']['sync_s']==0 for t in range(180,540)))

def counts(h):
    s=totals(h)
    s['peak']=sum(t['business']['reported']['A'].get('success',0)for t in h[150:480])
    s['paid_host_s']=sum(sum(t['rows'][0]['held'][:4]) for t in h[150:540])
    s['after']=sum(sum(t['rows'][0]['held'][:4]) for t in h[360:540])
    s['aux']=sum(max(0,m[7]-h[179]['rows'][0]['meters'][j][7]) for t in h[180:270] for j,m in enumerate(t['rows'][0]['meters']))
    return s

