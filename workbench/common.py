import json,hashlib

def pack(z):return json.dumps(z,ensure_ascii=False,allow_nan=False,separators=(',',':'))

def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()).hexdigest()

BUDGET=dict(credits=220,calls=108,rows=30000,deadline=240)

def wire(x):return json.loads(pack(x))

LIMITS={"requests":108}  # Per-RPC scratch only. The desk resets these every call.
