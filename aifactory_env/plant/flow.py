"""Ordered cohorts with integer conservation. A completion cannot reuse a stage grant at this boundary."""
from collections import deque, OrderedDict
KV=131072  # synthetic 32 layers, 8 KV heads, width 128, fp16
P_RATE,D_RATE=169048,2440  # retained synthetic performance envelope per wide host

class Queue:
    def __init__(self):
        self.q=deque()
        self.work=self.count=0
    def add(self,r,amount):
        assert amount>0
        self.q.append([r,amount])
        self.work+=amount
        self.count+=r[0]
    def grant(self,amount):
        spent=min(amount,self.work)
        self.work-=spent
        out=[]
        while amount and self.q:
            r,left=self.q[0]
            if amount<left:
                self.q[0][1]-=amount
                break
            amount-=left
            self.count-=r[0]
            self.q.popleft()
            out.append(r)
        return spent,out

class Stream:
    block_tokens=512
    def __init__(self,cache_size,capacity,write_policy):
        self.q=[Queue() for _ in range(5)] # read, prefill, transfer, decode, write
        self.cache=OrderedDict()
        self.limit=cache_size
        self.capacity=capacity if write_policy!='unbounded' else None
        self.bypass=write_policy=='bypass'
        self.used=self.pending_count=self.pending_tokens=self.refused=0
        self.wait=deque()
        self.arrived=self.finished=self.cancelled=0

    def admit(self,rows):
        stats=[0,0,0,0,0]
        self.admissions=[]
        self.rejections=[]
        self.skipped=0
        for r,n in rows:
            if not n:continue
            self.wait.append((r,n))
            self.pending_count+=n
            self.pending_tokens+=r[3]*n
            stats[0]+=n
            stats[1]+=r[3]*n
        self.arrived+=stats[0]
        while self.wait:
            (at,idx,kind,x,y,blocks),n=self.wait[0]
            matched=[]
            for key in blocks:
                if key not in self.cache:break
                matched.append(key)
            hit=min(self.block_tokens*len(matched),x-1)
            # Reserve using only known context, never the eventual number of generated tokens.
            read=x*KV
            write=(x-hit)*KV if self.limit and blocks else 0
            space=self.capacity-self.used if self.capacity is not None else n*(read+write)
            if self.bypass and write and space<n*(read+write):
                write=0
            max_lanes=self.receiver.lanes(x) if hasattr(self,'receiver') else n
            if not max_lanes or (self.capacity is not None and read+write>self.capacity):
                self.rejections.append((idx,n,x))
                self.refused+=n
                self.pending_count-=n
                self.pending_tokens-=n*x
                self.wait.popleft()
                continue
            # Split replicated lanes only if an entire cohort could never fit.
            chunk=n if self.capacity is None else min(n,self.capacity//(read+write))
            chunk=min(chunk,max_lanes)
            if chunk*(read+write)>space:break
            if chunk==n:self.wait.popleft()
            else:self.wait[0]=(self.wait[0][0],n-chunk)
            for key in matched:self.cache.move_to_end(key)
            if not write and self.limit and blocks:self.skipped+=chunk*(x-hit)*KV
            self.pending_count-=chunk
            self.pending_tokens-=chunk*x
            self.used+=chunk*(read+write)
            self.admissions.append((idx,chunk,x,hit,write))
            r=(chunk,at,idx,x,y,blocks,hit,write)
            amount=(hit*KV if hit else x)*chunk
            self.q[0 if hit else 1].add(r,amount)
            stats[2]+=hit*chunk
            stats[3 if hit else 4]+=amount
        return stats

    def advance(self,end,capacity,stats):
        before=[q.work for q in self.q]
        spent,out=zip(*(q.grant(c) for q,c in zip(self.q,capacity)))
        eligible_debt=[q.work for q in self.q[:4]]
        blocked_decode=self.q[3].count
        evict=0
        for r in out[4]:
            for key in r[5]:
                self.cache[key]=True
                self.cache.move_to_end(key)
                if len(self.cache)>self.limit:
                    self.cache.popitem(last=False)
                    evict+=1
        for r in out[0]:self.q[1].add(r,(r[3]-r[6])*r[0])
        done=list(out[3])
        for r in out[1]:
            n,at,idx,x,y,blocks,hit,write=r
            if write:self.q[4].add(r,write*n)
            if y>1:self.q[2].add(r,x*KV*n)
            else:done.append(r)
        retired=[]
        for r in out[2]:
            if r[2] in getattr(self,'fencing',()):
                self.fencing.remove(r[2])
                retired.append(r)
                self.cancelled+=r[0]
            else:self.q[3].add(r,(r[4]-1)*r[0]*getattr(self,'decode_cost',{}).get(r[2],1))
        self.finished+=sum(r[0]for r in done)
        assert self.arrived-self.finished-self.refused-self.cancelled==self.pending_count+sum(q.count for q in self.q[:4])
        released_context=sum(r[0]*r[3]*KV for r in done+retired)
        released_write=sum(r[0]*r[7]for r in out[4])
        self.used-=released_context+released_write
        assert self.used>=0 and (self.capacity is None or self.used<=self.capacity)
        staging=dict(capacity=self.capacity,used=self.used,waiting=self.pending_count,waiting_inputs=self.pending_tokens,
                     admissions=self.admissions,rejected=self.rejections,skipped_bytes=self.skipped,
                     flushed=[(r[2],r[0],r[7])for r in out[4]],
                     release_context=released_context,release_write=released_write)
        if hasattr(self,'receiver'):
            staging['handoff']=self.receiver.close(spent[2],out[2],out[3]+retired)
        if hasattr(self,'fencing'):staging['retired_transfer']=[[r[2],r[0]]for r in retired]
        after=[q.work for q in self.q]
        return dict(staging=staging,arrivals=stats[0],inputs=stats[1],saved=stats[2],injected=stats[3:],before=before,
                    cap=capacity,spent=spent,blocked_decode=blocked_decode,eligible_debt=eligible_debt,after=after,cache=len(self.cache),
                    queued=[q.count for q in self.q[:4]],evictions=evict,completed=sum(r[0]for r in done),
                    finishes=[(r[2],r[1],r[0],r[4])for r in done],
                    added=[x-y+z for x,y,z in zip(after,before,spent)])

class Trainer:
    """Elastic gang. Preserve snapshot version and separate monotone publication id from restorable state."""
    def __init__(self):
        self.work=self.committed=self.version=self.saved_version=self.issued=0
        self.pending=self.size=self.behaviour=self.remainder=0
        self.saving=None
        self.samples=deque()
        self.compute_credit=self.published_at=0
    def resize(self,n):
        loss=cancel=discard=0
        if n<self.size:
            loss=self.work-self.committed
            self.work,self.version=self.committed,self.saved_version
            cancel,self.pending=self.pending,0
            self.saving=None
            discard=sum(k for _,k in self.samples)
            self.samples.clear()
            self.remainder=self.compute_credit=0
            self.published_at=self.work
            self.behaviour=self.version
        self.size=n
        return loss,cancel,discard
    def run(self,t,o,speed,tx,offer,flushed,loss):
        self.pending-=flushed
        if self.saving is not None and self.pending==0:
            self.committed,self.saved_version=self.saving
            self.saving=None
        if t%o.sync==0:self.behaviour=self.version
        # Rollout and learning share a gang. Nominal combined service envelope, not a physical GPU partition.
        # No advance without samples. Only complete 100-unit samples enter the learner.
        self.remainder+=int(speed*o.dt*8)
        produced,self.remainder=divmod(self.remainder,800)
        if produced:self.samples.append([self.behaviour,produced])
        self.compute_credit+=int(speed*o.dt*10000)*tx//offer if offer else 0
        limit,self.compute_credit=divmod(self.compute_credit,1000000)
        used=stale=0
        while self.samples and used<limit:
            v,count=self.samples[0]
            k=min(count,limit-used)
            used+=k
            if v!=self.version:stale+=k
            if k==count:self.samples.popleft()
            else:self.samples[0][1]-=k
        self.work+=100*used
        if (t+o.dt)%30==0 and self.size and self.work>getattr(self,'published_at',0):
            self.issued+=1
            self.version=self.issued
            self.published_at=self.work
        added=0
        if self.size and (t+o.dt)%o.checkpoint==0 and self.saving is None:
            self.pending=added=self.size*24*(1<<30)
            self.saving=(self.work,self.version)
        return dict(work=self.work,progress=used*100,checkpoint=self.committed,version=self.version,
            durable_version=self.saved_version,behaviour=self.behaviour,generated=produced,consumed=used,
            stale=stale,waiting=sum(k for _,k in self.samples),lost=loss[0],cancel=loss[1],discard=loss[2],
            pending=self.pending,flush=flushed,write=added,attempted=offer,tx=tx,hosts=self.size)
