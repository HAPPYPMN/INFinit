"""Rebind a source-local arrival block to each physical site. Marks are sampled before routing."""
from aifactory_env.plant.config import draw
from store import load
from .common import digest

def transform(spec,horizon):
    if not 0<horizon<=600 or spec['scale_bp']<=0:
        raise ValueError('invalid replay parameters')
    block=load(spec['block'])
    prior=load('priors')
    tape=[]
    for bit,site in enumerate('AB'):
        key,events=block[site]
        groups,fallback=prior[key]
        shift=spec['shift_'+site]*1000
        for t,i,kind,x,blocks in events:
            if t>=horizon*1000:break
            ms=(t+shift)%(horizon*1000)
            choices=groups.get(str(x.bit_length()-1),fallback)
            y=choices[draw(spec['seed'],site,i,'stop')%len(choices)]
            peak=spec['begin']*1000<=ms<spec['end']*1000
            lot=(spec['peak'] if peak else spec['base']) if site=='A' else spec['code']
            count=max(1,(lot*spec['scale_bp']+5000)//10000)
            tape.append((ms,i*2+bit,kind,x,y,tuple((site,'v1',b) for b in blocks),site,count))
    tape=tuple(sorted(tape))
    assert len({r[1] for r in tape})==len(tape)
    return tape,dict(spec=spec,digest=digest(tape))

