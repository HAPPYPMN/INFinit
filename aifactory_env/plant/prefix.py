"""Trace shaped demand. Only the historic window supplies stop lengths."""
from dataclasses import dataclass
from collections import defaultdict
from decimal import Decimal
import json, math
from .config import FleetConfig,FeedbackConfig,draw

@dataclass(frozen=True)
class PrefixConfig(FleetConfig):
    block_tokens:int=512
    def __post_init__(self):
        super().__post_init__()
        if type(self.block_tokens)is not int or self.block_tokens<=0 or self.block_tokens%16:
            raise ValueError('positive multiple of 16 required')
        if type(self.cache_size)is not int:raise ValueError('integer slot count required')


@dataclass(frozen=True)
class FeedbackPrefixConfig(PrefixConfig,FeedbackConfig):
    """Combine trace-shaped prefixes with independent feedback scopes."""


def blocks(hashes,inputs,width,nodes):
    """An exact trie over complete raw blocks. The edge's parent is part of its identity."""
    stride=width//16
    parent=0
    keys=[]
    if len(hashes)<inputs//16:raise ValueError('missing complete blocks')
    for i in range(0,inputs//width*stride,stride):
        edge=hashes[i] if stride==1 else tuple(hashes[i:i+stride])
        parent=nodes.setdefault((parent,edge),len(nodes)+1)
        keys.append(parent)
    return tuple(keys)


def rows(path):
    with open(path)as f:
        for line in f:yield json.loads(line,parse_float=Decimal)


def replay(stream,*,start,span,width,seed,calibration=1200):
    if not(0<calibration<=start and span>0 and type(width)is int and width>0 and not width%16):
        raise ValueError('source clock or prefix resolution')
    past=defaultdict(list)
    support=[]
    nodes={}
    result=[]
    last=-1
    for idx,r in enumerate(stream):
        t=r['timestamp']
        if t<last:raise ValueError('out-of-order arrival')
        last=t
        if t>=start+span:break
        x=r['input_length']
        if type(x)is not int or x<=0:raise ValueError('invalid prompt')
        bucket=x.bit_length()-1
        if t<calibration:
            y=r['output_length']
            if type(y)is not int or y<0:raise ValueError('invalid historical response')
            past[bucket].append(max(1,y))
            support.append(max(1,y))
        if t<start:continue
        if not support:raise ValueError('empty support')
        group=past[bucket] if len(past[bucket])>=32 else support
        y=group[draw(seed,'A',idx,'bailian-stop')%len(group)]
        keys=blocks(r['hash_ids'],x,width,nodes)
        result.append((math.ceil((t-start)*1000),idx*2,int(x>=8192),x,y,keys,'A',1))
    if last<start+span or not result:raise ValueError('insufficient source coverage')
    return tuple(result)
