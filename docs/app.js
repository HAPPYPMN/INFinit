'use strict';
const $ = id => document.getElementById(id);
const defaults = {hosts:32, peak:11, network:1, storage:1};
let cfg = {...defaults}, grid, current, index = 4, timer, selected = 'sizing', online = false;
let local = null, busy = false, downloadURL;
let en = !navigator.language.toLowerCase().startsWith('zh');
const t = (zh,eng) => en ? eng : zh;
const number = x => x.toLocaleString('en-US');
const matches = (r, settings) => Object.keys(settings).every(k => r[k] === settings[k]);
const configRows = () => grid.runs.filter(r => matches(r,{peak:cfg.peak, network:cfg.network, storage:cfg.storage}));
const txt = (x,y,label,size=14,sub=false) => '<text x="'+x+'" y="'+y+'" font-size="'+size+'" text-anchor="middle" class="'+(sub?'sub':'')+'">'+label+'</text>';
const poly = (pts,fill,stroke='none') => '<polygon points="'+pts+'" fill="'+fill+'" stroke="'+stroke+'"/>';
const rect = (x,y,w,h,color,r=0) => '<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="'+r+'" fill="'+color+'"/>';
const path = (d,stroke,width=1,cls='') => '<path d="'+d+'" fill="none" stroke="'+stroke+'" stroke-width="'+width+'" stroke-linecap="round" class="'+cls+'"/>';
const group = (x,y,html) => '<g transform="translate('+x+' '+y+')">'+html+'</g>';
const blue = '#78a4ff', mint = '#51e5c4';
function rack(x,y,color,util){
  let s = poly('-19,-64 3,-56 3,3 -19,-5','#14284a',color) +
          poly('3,-56 19,-64 19,-5 3,3','#09182e',color) +
          poly('-19,-64 -3,-72 19,-64 3,-56',color,'#d6eeff');
  for(let j=0;j<8;j++){
    const a = -58+7*j;
    s += path('M-16 '+a+'l15 5.4', j<util?color:'#334b70',3.4);
    s += path('M7 '+(a+4)+'l8 -4', j<util?'#466788':'#263855',2);
  }
  return group(x,y,s);
}
function site(id,x,hosts,w,color){
  const count=hosts/8, active=w[3]+w[4]+w[5];
  const plane = poly('-125,0 0,-56 125,0 0,56','#102746',color) +
                poly('-125,0 0,56 125,0 125,7 0,63 -125,7','#0a1a32','#466180');
  let r=txt(0,22,(id==='A'?t('主站 A','SITE A'):t('对站 B','SITE B'))+'  /  '+hosts+t(' 台',' hosts'),17);
  r+=group(0,165,plane);
  let coords=[];
  for(let i=0; i<count; i++) {
    const row = count>4 ? Math.floor(i/4) : 0;
    const col = (i%4)-(Math.min(4,count)-1)/2;
    const offset = count>4 ? (row-.5) : 0;
    coords.push([col*47-offset*38,165+col*17+offset*28]);
  }
  coords.sort((a,b)=>a[1]-b[1]).forEach((p,j)=>{r+=rack(...p,color,Math.min(8,Math.max(0,active-8*j)));});
  r+=txt(0,254,'P '+w[3]+'   /   D '+w[4]+'   /   '+t('训练 ','Train ')+w[5],16);
  r+=txt(0,279,t('待结算 ','Pending ')+number(w[2]),14,true);
  return group(x,0,r);
}
function shared(y,label,rate,storage){
  let s=rect(-81,-36,162,71,'#152d4c',10);
  s+=rect(-69,22,138,4,'#2d4562',2)+rect(-69,22,1.38*rate,4,storage?mint:blue,2);
  s+=txt(0,-11,label,14,true)+txt(0,12,rate.toFixed(1)+'%',19);
  return group(390,y,s);
}
function renderMap(w){
  let s='';
  for(let i=0;i<2;i++){
    const d=i?'M504 165H487L455 102H422M487 165L455 211H422':'M276 165H293L325 102H358M293 165L325 211H358';
    s+=path(d,'#2b4e79',6)+path(d,i?mint:blue,2,'stream');
  }
  s+=shared(92,t('共享网络','NETWORK'),w.network,false)+shared(216,t('存储后端','STORAGE'),w.storage,true);
  s+=site('A',152,cfg.hosts,w.A,blue)+site('B',628,24,w.B,mint);
  $('map').innerHTML=s;
  $('map').setAttribute('aria-label', t('主站与对站在服主机、共享资源占用','Live hosts and shared utilization')+' · '+$('map').textContent);
}
function clock(s){return [Math.floor(s/60),s%60].map(n=>String(n).padStart(2,'0')).join(':');}
function renderTime(){
  const windows=current.windows, w=windows[index];
  $('seek').value=index;
  $('clock').textContent=clock(w.end-30)+' – '+clock(w.end)+' / 10:00';
  $('rates').textContent=(w.A[0]/30).toFixed(1)+' / '+(w.A[1]/30).toFixed(1);
  const yMax = Math.max(...windows.flatMap(row=>row.A.slice(0,2)));
  const pos = (i,j) => [i*594/19+3,44-40*windows[i].A[j]/yMax];
  let s=path('M0 45H600 M0 24H600','#213753');
  for(let j=0;j<2;j++){
    const points=windows.map((_,i)=>pos(i,j).join(',')).join(' L');
    s+=path('M'+points,j?mint:blue,2);
  }
  const [x,y]=pos(index,1);
  $('curve').innerHTML=s+path('M'+x+' 1V47','#fff')+'<circle cx="'+x+'" cy="'+y+'" r="3" fill="white"/>';
  renderMap(w);
}
function stop(){
  clearInterval(timer); timer=undefined;
  $('play').textContent='▶';
}
$('play').onclick=()=>{
  if(timer){stop();return;}
  if(index===19) index=0;
  $('play').textContent='Ⅱ';
  renderTime();
  timer=setInterval(()=>{index++; renderTime(); if(index===19)stop();},850);
};
$('seek').oninput=e=>{stop();index=+e.target.value;renderTime();};
function change(key,value){
  cfg[key]=value; render();
}
function choices(){
  const names={hosts:t('A 站主机','Site A hosts'),peak:t('A 站峰值负载','Peak A arrivals'),
    network:t('共享网络','Shared network'),storage:t('存储后端','Storage backend')};
  const val={hosts:cfg.hosts/8+t(' 柜',' racks'),peak:cfg.peak*8+t(' 份/秒',' units/s'),
    network:current.net_gbs+' GB/s',storage:current.store_gbs+' GB/s'};
  $('sliders').replaceChildren();
  for(const k of Object.keys(cfg)){
    const wrap=document.createElement('div'); wrap.className='control';
    wrap.innerHTML='<div class="choice"><span>'+names[k]+'</span><output>'+val[k]+'</output></div>';
    const options=document.createElement('div');options.className='options';
    for(const v of grid[k]){
      const b=document.createElement('button');b.type='button';
      b.textContent=k==='hosts'?v:k==='peak'?v*8:v+'×';
      b.setAttribute('aria-label', names[k]+' '+b.textContent);
      b.setAttribute('aria-pressed',v===cfg[k]); if(v===cfg[k]) b.className='on';
      b.onclick=()=>{const i=grid[k].indexOf(v);change(k,v);
        $('sliders').children[Object.keys(cfg).indexOf(k)].lastChild.children[i].focus({preventScroll:true});};
      options.append(b);
    }
    wrap.append(options);$('sliders').append(wrap);
  }
}
function renderMetrics(){
  const metrics=[[t('A 站按期交付','A · on time'),number(current.success.A),t('份','units')],
                 [t('B 站按期交付','B · on time'),number(current.success.B),t('份','units')],
                 [t('按期完成的训练作业','On-time training jobs'),current.on_time,t('项','jobs')],
                 [t('两站累计耗电','Total site energy'),current.kwh.toFixed(2),'kWh']];
  $('metrics').innerHTML=metrics.map(([label,n,unit])=>'<div class="metric"><span>'+label+'</span><strong>'+n+'</strong><small>'+unit+'</small></div>').join('');
  $('detail').textContent=t('全程累计 · 每段 600 秒 · 180 组合成回放','Full 600 s totals · 180 synthetic replays')+'  ·  SHA256 '+current.physical.slice(0,10);
  if(downloadURL)URL.revokeObjectURL(downloadURL);
  downloadURL=URL.createObjectURL(new Blob([JSON.stringify(current,null,2)],{type:'application/json'}));
  $('download').href=downloadURL;
}
function compare(){
  const rows=configRows();
  const max=Math.max(...rows.map(r=>r.success.A));
  $('bars').replaceChildren();
  rows.forEach(r=>{
    const b=document.createElement('button');b.className='bar'+(r===current?' on':'');
    b.innerHTML='<span>'+r.hosts+'</span><b style="width:'+100*r.success.A/max+'%"></b><span>'+number(r.success.A)+'</span><span>'+r.kwh.toFixed(2)+'</span>';
    b.setAttribute('aria-pressed',r===current);
    b.onclick=()=>change('hosts',r.hosts);
    $('bars').append(b);
  });
  const winner=rows.find(r=>r.success.A===max), last=rows[rows.length-1];
  const a=winner===last?rows[rows.length-2]:winner;
  const delta=last.success.A-a.success.A, diff=(last.kwh-a.kwh).toFixed(2);
  $('insight').textContent=t(
    '在当前负载下，A 站配 '+winner.hosts+' 台时首次达到最高交付量 '+number(max)+' 份。从 '+a.hosts+' 台加到 64 台，交付'+(delta===0?'没有增加':(delta>0?'增加 ':'减少 ')+number(Math.abs(delta))+' 份')+'，两站总耗电'+(diff>=0?'增加 ':'减少 ')+Math.abs(diff).toFixed(2)+' kWh。',
    'Site A first reaches its peak of '+number(max)+' on-time units at '+winner.hosts+' hosts. Moving from '+a.hosts+' to 64 changes deliveries by '+number(delta)+' units and energy by '+(diff>0?'+':'')+diff+' kWh.');
}

const clone = 'git clone https://github.com/HAPPYPMN/AIFactoryEnv-Open.git\ncd AIFactoryEnv-Open\n';
const flags = () => selected==='control'?'':' --hosts '+cfg.hosts+' --peak '+cfg.peak+' --network '+cfg.network+' --storage '+cfg.storage;
function lab(){
  for(const b of $('tabs').children){
    b.classList.toggle('on',b.dataset.id===selected);
    b.setAttribute('aria-pressed',b.dataset.id===selected);
  }
  const prompts={
    sizing:t('找出满足业务保护条件，并达到安全方案最高交付量 98% 的最小主机数。','Find the smallest fleet reaching 98% of the best safe delivery count.'),
    audit:t('核对前 120 秒内，A 站一共按期交付了多少份请求。','Reconcile site A’s on-time deliveries in the first 120 seconds.'),
    control:t('调整推理主机保底，让 A 站交付提高 5%，同时保住 B 站交付与原本按期完成的训练作业。','Set an inference host floor to raise delivery by 5% without sacrificing peer delivery or any on-time job.')};
  $('brief').textContent=prompts[selected];
  $('scope').textContent=selected==='control'?t('固定 A32 / B24，150 秒时变更，持续 270 秒。','Fixed A32 / B24. Apply at 150 s for 270 s.'):
    'A'+cfg.hosts+' / B24 · '+cfg.peak*8+'/s · '+current.net_gbs+' + '+current.store_gbs+' GB/s. '+
    (selected==='sizing'?t('功率不越线，B 站至少保留 99% 交付，按期训练作业数不下降。','No power violations. Retain 99% of B deliveries and the baseline on-time job count.'):t('按结算事件计。','Use settlement time.'));
  $('command').textContent=(local?'':clone)+'python3 factory.py '+(online?'--serve --api ':'')+'--case '+selected+flags();
  $('term-title').textContent=online?'API · Chat Completions':'Python 3.9+ · Offline';
  $('copy').textContent=t('复制','Copy');
  $('hint').textContent=online?(local&&local.api?
    t('API 已就绪。点击运行模型并确认后才会向本机配置的服务发送请求。','API ready. Requests start only after you confirm Run model.'):
    t('在终端运行命令，按提示输入接口地址、模型和密钥。本机页面会保留所选配置。确认测评后才会请求模型，默认每题最多 10 次，可能产生费用。','Run in a terminal. Enter the API base, model and key when prompted. The local page opens with your selection. Confirm before sending up to 10 requests per task. Fees may apply.')):
    t('离线命令只运行合成样题与参考策略。可用 --case all 运行三项。','Offline reference only. Use --case all for all three.');
  $('run').textContent=busy?t('运行中…','Running…'):local&&online&&local.api?t('运行模型','Run model'):local?t('运行参考策略','Run reference'):t('查看样题回放','View sample run');
  $('api').textContent=online?t('离线命令','Offline CLI'):local&&local.api?t('选择 API 测评','Select API'):t('API 接入','API setup');
  if(online&&!(local&&local.api))$('run').textContent=t('已启动？打开本机页面 ↗','Open local dashboard ↗');
}
function show(r){
  const who = r.mode==='api'?t('模型','Model'):t('离线参考','Offline reference');
  const cost = r.mode==='api'?' · '+r.calls+t(' 次请求',' requests')+' · '+(r.tokens??'—')+' tokens':'';
  $('result').textContent=who+' · '+(r.passed?t('通过','Passed'):t('未通过','Failed'))+' · '+t('提交 ','Submitted ')+r.value+' / '+t('参考 ','Reference ')+r.reference+
      '\n'+t('试查 ','Inspected ')+r.inspected.join(', ')+cost+' · '+r.wall_s+'s\nSHA256 '+r.physical.slice(0,16);
}
function preview(){
  if(selected==='sizing'){
    const rows=configRows().filter(r=>!r.over_s && r.on_time>=current.on_time && r.success.B*100>=current.success.B*99);
    const peak=Math.max(...rows.map(r=>r.success.A));
    const best=rows.find(r=>r.success.A*100>=peak*98);
    $('result').textContent=t('参考解为 ','Reference • ')+best.hosts+t(' 台。安全方案中最高交付 ',' hosts. Best safe A count ')+number(peak)+t(' 份，所选配置交付 ',' units. Chosen run ')+number(best.success.A)+t(' 份。',' units.');
  } else if(selected==='audit'){
    const rows=current.windows.slice(0,4).map(w=>w.A[1]);
    $('result').textContent=t('参考解 · 四个 30 秒窗口\n','Reference • Four 30 s windows\n')+rows.join(' + ')+' = '+number(rows.reduce((a,b)=>a+b,0));
  } else {
    const data=grid.control;
    $('result').textContent=t('参考回放 · 保底 / A 站交付 / 按期作业','Reference • floor / A deliveries / on-time jobs')+'\n'+
    data.map(r=>(r.floor||t('原状','Base'))+'  /  '+number(r.A)+'  /  '+r.jobs.length+(r.safe?'   ✓':'')).join('\n');
  }
}
$('run').onclick=async()=>{
  if(online&&!(local&&local.api)){
    $('result').textContent=t('请先运行本机服务命令，再打开本机页面。','Run the server command before opening the local page.');
    window.open('http://127.0.0.1:8765/#evaluate','_blank','noopener,noreferrer');return;
  }
  if(!local){preview();return;}
  if(online&&!confirm(t('使用本机配置的 API 运行本题？最多请求 ','Use the configured provider? Maximum requests ')+local.turns+t(' 次，可能产生费用。','. Charges may apply.'))) return;
  busy=true; $('run').disabled=true; $('result').textContent='';lab();
  const before=JSON.stringify([cfg,selected,online]);
  try{
    const response=await fetch('/evaluate',{method:'POST',headers:{'Content-Type':'application/json','X-Factory':'sample'},
      body:JSON.stringify({case:selected,config:cfg,mode:online?'api':'reference'})});
    const obj=await response.json();
    if(before!==JSON.stringify([cfg,selected,online])) $('result').textContent=t('设置已改变。上次运行结果未混入本配置。','Settings changed. The previous result belongs to another configuration.');
    else if(response.ok) show(obj);
    else $('result').textContent=obj.error||'Request failed';
  } catch { $('result').textContent=t('本机服务已断开。','Local service disconnected.'); }
  finally {busy=false; $('run').disabled=false;lab();}
};
$('api').onclick=()=>{online=!online;$('result').textContent='';lab();};
$('copy').onclick=async()=>{
  try{await navigator.clipboard.writeText($('command').textContent);$('copy').textContent=t('已复制','Copied');}
  catch{$('copy').textContent=t('请手动复制','Select text');}
};
for(const b of $('tabs').children)b.onclick=()=>{selected=b.dataset.id;$('result').textContent='';lab();};
function render(){
  if(!grid)return;
  current=grid.runs.find(r=>matches(r,cfg));
  $('result').textContent='';
  choices(); renderTime(); renderMetrics(); compare(); lab();
}
function language(){
  document.documentElement.lang=en?'en':'zh-CN';
  for(const node of document.querySelectorAll('[data-en]')){
    if(!node.dataset.zh)node.dataset.zh=node.textContent;
    node.textContent=en?node.dataset.en:node.dataset.zh;
  }
  $('lang').textContent=en?'中文':'EN';
  render();
}
$('lang').onclick=()=>{en=!en;language();};
$('reset').onclick=()=>{stop();cfg={...defaults};index=4;render();};
async function start(){
  language();
  try{
    if(location.hostname==='127.0.0.1'){
      try{const r=await fetch('/status');if(r.ok){local=await r.json();if(local.config){cfg=local.config;selected=local.case;online=local.api;}}}catch{}
    }
    const res=await fetch('./grid.json');
    if(!res.ok)throw Error();
    grid=await res.json();render();
  }catch{$('error').textContent=t('无法加载回放数据。请刷新或运行 python3 factory.py --serve。','Replay data unavailable. Reload or run python3 factory.py --serve.');}
}
start();

