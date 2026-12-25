

"""Isolated ephemeral SQLite on authorized rows; the kernel database never enters SQL."""
import sqlite3,json,math,re,time
from .desk import pack
from aifactory_env.interface.projection import visible
from .knowledge import ASSETS,ACCESS

STATIC={'pods':'site worker host role state svc','gpu_alias':'site host slot gpu rack',
        'luma_routes':'origin destination version bound'}
def ident(key):
    return '"'+key.replace('"','""')+'"'
def scalar(v):
    if v is None or type(v) in (int,str,float):return v
    return int(v) if type(v)==bool else pack(v)
def table(s,area,name,at):
    c=s.get_cell(area)
    x=c.e._session
    if name in ASSETS:
        if ASSETS[name][2] not in ACCESS[s.right(area)]:raise PermissionError
        if name not in STATIC:raise ValueError('该源使用 '+ASSETS[name][1])
        yield from s.material(area,at).get(name,[])
    elif name in x.tables:
        for row in visible(x.tables[name],min(c.watermark,at),name):yield dict(row,region=area)
    elif name in x.warehouse.allowed:raise ValueError('异步分区先 query 再 fetch，可在 Python 关联')
    else:raise ValueError('unknown view')

def authorize(action,k,v,db,source):
    if action in (sqlite3.SQLITE_READ,sqlite3.SQLITE_SELECT,sqlite3.SQLITE_RECURSIVE):return sqlite3.SQLITE_OK
    if action==sqlite3.SQLITE_FUNCTION and v.lower() in {
       'sum','count','min','max','round','avg','coalesce','ifnull','lower','upper','length','abs','substr',
       'like','glob','nullif','trim','json_extract','json_array_length','rank','row_number','dense_rank','lag',
       'lead','group_concat','total','replace','instr','typeof','first_value','last_value','floor','ceil','sqrt'}:return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY

def sql(s,q,areas,at):
    names=q['views'];stmt=q['statement']
    if type(names)!=list or not names or any(type(n)!=str or not re.fullmatch('[a-z][a-z0-9_]*',n)for n in names):raise ValueError('views 为非空表名数组')
    if type(stmt)!=str or not re.match(r'(?is)^\s*(select|with)\b',stmt):raise ValueError('single SELECT required')
    limit=q.get('limit',100);off=q.get('offset',0)
    if type(off)!=int or type(limit)!=int or off<0 or not 1<=limit<=500:raise ValueError('page')
    db=sqlite3.connect(':memory:')
    try:
        db.execute('pragma temp_store=MEMORY')
        db.execute('pragma trusted_schema=OFF')
        scanned={}
        for name in dict.fromkeys(names):
            rows=[r for area in areas for r in table(s,area,name,at)]
            cols=sorted({k for row in rows for k in row})
            if not cols and name in STATIC:cols=['region','end','published',*STATIC[name].split()]
            if not cols:return dict(status='unpublished',view=name,rows=[],next=None)
            scanned[name]=len(rows)
            db.execute('create table '+ident(name)+'('+','.join(map(ident,cols))+')')
            db.executemany('insert into '+ident(name)+' values('+','.join('?'for _ in cols)+')',
                (tuple(scalar(r.get(c))for c in cols)for r in rows))
        db.execute('pragma query_only=on')
        db.set_authorizer(authorize)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,1048576)
        db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH,120)
        start=time.monotonic();db.set_progress_handler(lambda:int(time.monotonic()-start>5),5000)
        cursor=db.execute(stmt);cols=[v[0]for v in cursor.description]
        if len(cols)!=len(set(cols)):raise ValueError('重复列请给不同 AS 名称')
        result=[];size=0
        for index,values in enumerate(cursor):
            if index<off:continue
            if any(type(x)==bytes or (type(x)==float and not math.isfinite(x))for x in values):
                raise ValueError('请转换为有限数值或文字')
            row=dict(zip(cols,values));size+=len(pack(row).encode())
            if len(result)>=limit or (size>2**20 and result):break
            result.append(row)
        else:index=-1
        return dict(rows=result,next=off+len(result) if index!=-1 else None,scanned=scanned,asof=at,
                    status='ok' if result else 'empty')
    finally:db.close()
