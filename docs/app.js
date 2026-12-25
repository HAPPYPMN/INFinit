'use strict';

const $ = id => document.getElementById(id);
const defaults = { hosts:32, peak:11, network:1, storage:1 };
const measures = ['hosts','peak','network','storage'];
const repo = 'https://github.com/HAPPYPMN/AIFactoryEnv-Open';
const t = (cn,eng) => en ? eng : cn;
const num = x => x.toLocaleString('en-US');
const time = s => [Math.floor(s/60),s%60].map(v=>String(v).padStart(2,'0')).join(':');
let cfg={...defaults}, grid, current, index=4, timer, selected='sizing', online=false;
let local=null, busy=false, downloadURL, en=!navigator.language.toLowerCase().startsWith('zh');
const comparison = () => grid.runs.filter(r=>measures.slice(1).every(k=>r[k]===cfg[k]));

function updateFleet(){
  const img=$('machine'), src='./site-'+cfg.hosts+'.webp';
  if (img.getAttribute('src')!==src) img.src=src;
  $('leftSite').textContent=t('主集群 · '+cfg.hosts+' 台','Main · '+cfg.hosts+' hosts');
  $('rightSite').textContent=t('相邻集群 · 24 台','Neighbor · 24 hosts');
  img.alt=t('左侧主集群有 '+cfg.hosts/8+' 个机柜，右侧相邻集群有 3 个机柜。两个集群共享网络和存储。',
    'The main cluster on the left has '+cfg.hosts/8+' racks. The neighboring cluster on the right has three. Both share networking and storage.');
  const n=num(current.success.A), power=current.kwh.toFixed(2);
  $('summary').innerHTML=t('主集群在 10 分钟内按时完成 <strong>'+n+'</strong> 个请求，<span>两个集群共用电 <strong>'+power+' kWh</strong>。</span>',
    'In ten minutes the main cluster completes <strong>'+n+'</strong> requests on&nbsp;time. Both clusters use <strong>'+power+' kWh</strong> in total.');
  for (const btn of $('hosts').children){
    const active=+btn.value===cfg.hosts;
    btn.setAttribute('aria-pressed',active);
    btn.classList.toggle('on',active);
    btn.setAttribute('aria-label',btn.value+t(' 台主机',' hosts'));
  }
}
function controls(){
  for(const h of grid.hosts){
    const btn=document.createElement('button');
    btn.textContent=btn.value=h;
    btn.onclick=()=>{cfg.hosts=h; render();};
    $('hosts').append(btn);
  }
  for(const k of measures.slice(1)){
    $(k).onchange=()=>{cfg[k]=+$(k).value; render();};
  }
}
function parameters(){
  for(const k of measures.slice(1)){
    const target=$(k);
    target.replaceChildren();
    for(const n of grid[k]){
      const sample=grid.runs.find(x=>x[k]===n);
      const title=k==='peak'?n*8+t(' 个/秒',' requests/s'):
        (k==='network'?sample.net_gbs:sample.store_gbs)+' GB/s';
      target.add(new Option(title,n,false,cfg[k]===n));
    }
  }
}
function compare(){
  const rows=comparison();
  const max=Math.max(...rows.map(r=>r.success.A));
  const barGroup=$('bars');
  if(!barGroup.childElementCount){
    for(const h of grid.hosts){
      const btn=document.createElement('button');
      btn.className='bar';
      btn.onclick=()=>{cfg.hosts=h;render();};
      barGroup.append(btn);
    }
  }
  rows.forEach((r,i)=>{
    const b=barGroup.children[i];
    b.classList.toggle('on',r===current);
    b.setAttribute('aria-pressed',r===current);
    const energy=r.kwh.toFixed(2);
    b.setAttribute('aria-label',r.hosts+t(' 台，',' hosts, ')+num(r.success.A)+t(' 个，',' on time, ')+energy+' kWh');
    if(!b.childElementCount)b.innerHTML='<span></span><b></b><span></span><span></span>';
    const [hosts,bar,count,power]=b.children;
    hosts.textContent=r.hosts;
    bar.style.width=100*r.success.A/max+'%';
    count.textContent=num(r.success.A);
    power.textContent=energy;
  });
  const winner=rows.find(r=>r.success.A===max),last=rows.at(-1);
  const a=winner===last?rows.at(-2):winner;
  const gain=last.success.A-a.success.A, delta=last.kwh-a.kwh;
  const consumption=Math.abs(delta).toFixed(2)+' kWh';
  $('insight').textContent=t(
    '主集群从 '+a.hosts+' 台扩到 64 台，按时完成的请求数'+(gain===0?'没有变化':(gain>0?'增加':'减少')+' '+num(Math.abs(gain))+' 个')+'，总用电量'+(delta>0?'增加':'减少')+' '+consumption+'。',
    'Going from '+a.hosts+' to 64 hosts '+(gain===0?'leaves on-time completions unchanged':(gain>0?'adds ':'loses ')+num(Math.abs(gain))+' on-time completions')+' and '+(delta>0?'increases':'reduces')+' total energy use by '+consumption+'.');
}
function chart(){
  if(!current)return;
  const W=$('curve').clientWidth, H=$('curve').clientHeight;
  const a=36, b=W-24, top=11, base=H-27, span=b-a;
  const rows=current.windows;
  const peak=Math.max(...rows.flatMap(w=>w.A.slice(0,2).map(n=>n/30)));
  const step=Math.ceil(peak/(4*10))*10;
  const x=i=>a+span*i/(rows.length-1);
  const y=v=>base-(base-top)*v/(4*step);
  const line=(x1,y1,x2,y2,c)=>'<line x1="'+x1+'" y1="'+y1+'" x2="'+x2+'" y2="'+y2+'" stroke="'+c+'" stroke-width="1"/>';
  const text=(x,y,s,align)=>'<text x="'+x+'" y="'+y+'" text-anchor="'+align+'">'+s+'</text>';
  let out='';
  for(let j=0;j<=4;j++){
    out+=line(a,y(step*j),b,y(step*j),'#d8dce2')+text(a-10,y(step*j)+4,step*j,'end');
  }
  for(let i of W<520?[0,9,19]:[0,3,7,11,15,19])out+=text(x(i),base+21,time(rows[i].end),'middle');
  const colors=['#7e8898','#246cd6'];
  for(let j=0;j<2;j++){
    const points=rows.map((r,i)=>x(i)+','+y(r.A[j]/30)).join(' ');
    out+='<polyline points="'+points+'" stroke="'+colors[j]+'" stroke-width="2.5"/>';
  }
  out+=line(x(index),top,x(index),base,'#282c32');
  for(let j=0;j<2;j++){
    out+='<circle cx="'+x(index)+'" cy="'+y(rows[index].A[j]/30)+'" r="5" stroke="#fff" stroke-width="2" fill="'+colors[j]+'"/>';
  }
  $('curve').innerHTML=out;
}
function renderTime(){
  const w=current.windows[index];
  $('seek').value=index;
  $('runname').textContent=t('主集群回放 · '+cfg.hosts+' 台主机','Main cluster replay · '+cfg.hosts+' hosts');
  $('clock').textContent=time(w.end-30)+' – '+time(w.end);
  $('seek').setAttribute('aria-valuetext',$('clock').textContent);
  $('offered').textContent=(w.A[0]/30).toFixed(1);
  $('delivered').textContent=(w.A[1]/30).toFixed(1);
  $('play').setAttribute('aria-label',timer?t('暂停','Pause'):t('播放','Play'));
  $('window').textContent=t('网络占用 ','Network ')+w.network.toFixed(1)+'%   ·   '+
    t('存储带宽占用 ','Storage ')+w.storage.toFixed(1)+'%   ·   '+t('主集群未完成 ','Main cluster pending ')+num(w.A[2])+t(' 个','');
  $('pools').innerHTML=['A','B'].map(side=>{
    const wv=w[side];
    return '<tr><td>'+(side==='A'?t('主集群','Main'):t('相邻集群','Neighbor'))+'</td>'+[3,4,5,2].map(k=>'<td>'+num(wv[k])+'</td>').join('')+'</tr>';
  }).join('');
  chart();
}
function stop(){
  clearInterval(timer);timer=null;
  $('play').querySelector('use').setAttribute('href','#start');
  $('play').setAttribute('aria-label',t('播放','Play'));
}
$('play').onclick=()=>{
  if(!grid)return;
  if(timer){stop();return;}
  if(index===19)index=0;
  $('play').querySelector('use').setAttribute('href','#pause');
  timer=setInterval(()=>{index++;renderTime();if(index===19)stop();},1050);
  renderTime();
};
$('seek').oninput=e=>{if(!grid)return;stop();index=+e.target.value;renderTime();};
new ResizeObserver(chart).observe($('curve'));
function metrics(){
  const metrics=[
    [t('主集群按时完成','Main · on time'),num(current.success.A),t('个请求','requests')],
    [t('相邻集群按时完成','Neighbor · on time'),num(current.success.B),t('个请求','requests')],
    [t('按期完成训练作业','On-time training jobs'),current.on_time,t('项','jobs')],
    [t('两个集群总用电','Total energy'),current.kwh.toFixed(2),'kWh']];
  $('metrics').innerHTML=metrics.map(([label,n,unit])=>'<div class="metric"><span>'+label+'</span><strong>'+n+' <small>'+unit+'</small></strong></div>').join('');
  if(downloadURL)URL.revokeObjectURL(downloadURL);
  downloadURL=URL.createObjectURL(new Blob([JSON.stringify(current,null,2)],{type:'application/json'}));
  $('download').href=downloadURL;
  $('download').download='replay-'+current.physical.slice(0,12)+'.json';
}

const clone='git clone '+repo+'.git\ncd AIFactoryEnv-Open\n';
const flags=()=>selected==='control'?'':' --hosts '+cfg.hosts+' --peak '+cfg.peak+' --network '+cfg.network+' --storage '+cfg.storage;
function lab(){
  if(!current)return;
  for(const b of $('tabs').children){
    b.classList.toggle('on',b.dataset.id===selected);
    b.setAttribute('aria-pressed',b.dataset.id===selected);
  }
  for(const b of $('modes').children){
    const on=online===(b.id==='api');
    b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);
  }
  const prompts={
    sizing:t('在满足供电和业务要求的配置里，主集群最少需要多少台主机，才能达到最高按时完成量的 98%？','What is the smallest main cluster that completes at least 98% as many requests on time as the best safe configuration?'),
    audit:t('前 120 秒内，主集群按时完成了多少个推理请求？','How many inference requests did the main cluster complete on time in the first 120 seconds?'),
    control:t('至少要给推理服务保留多少台主机，才能多按时完成 5% 的请求，又不耽误训练？','How many hosts must be kept available for inference to complete 5% more requests on time without delaying training?')};
  $('brief').textContent=prompts[selected];
  const setting=t('主集群 '+cfg.hosts+' 台，相邻集群 24 台。峰值每秒 '+cfg.peak*8+' 个请求。网络带宽 '+current.net_gbs+' GB/s，存储带宽 '+current.store_gbs+' GB/s。',
    'The main cluster has '+cfg.hosts+' hosts and its neighbor has 24. Peak demand is '+cfg.peak*8+' requests/s. Network and storage capacity are '+current.net_gbs+' and '+current.store_gbs+' GB/s.');
  $('scope').textContent=selected==='control'?t('主集群 32 台，相邻集群 24 台。第 150 秒设置推理主机数下限，持续 270 秒。相邻集群按时完成的请求不能减少，原本按期完成的训练作业不能延误，供电不能越限。','The main cluster has 32 hosts and its neighbor has 24. Set the minimum at 150 seconds for 270 seconds. Preserve the neighboring cluster’s on-time completions and all on-time training jobs. Stay within power limits.'):
    setting+(selected==='sizing'?t('供电不能越限，相邻集群按时完成的请求数要保持在原来的 99% 以上，按期完成的训练作业不能减少。',' Keep at least 99% of the neighboring cluster’s on-time completions and at least as many on-time training jobs. Stay within power limits.'):t('以请求完成时间为准。',' Count requests by completion time.'));
  $('command').textContent=(local?'':clone)+'python3 factory.py '+(online?'--serve --api ':'')+'--case '+selected+flags();
  $('copyLabel').textContent=t('复制','Copy');
  $('hint').textContent=online?(local&&local.api?
    t('已连接本机接口。确认运行后才会发送请求。','Local API enabled. Requests start after confirmation.'):
    t('在终端运行命令，按提示输入接口地址、模型名和密钥。浏览器会打开本机测评页。确认后才开始调用，默认每题最多 10 次，可能产生费用。密钥无需输入网页。','Run in a terminal and enter the base URL, model name and key there. Confirm on the local page before sending up to 10 requests per task. Provider fees may apply. This site never asks for your key.')):
    t('使用 Python 3.9 或以上版本。离线运行只用标准库，不会调用模型。','Requires Python 3.9 or newer. The offline reference uses the standard library and makes no model requests.');
  $('run').disabled=busy;
  $('run').textContent=busy?t('运行中…','Running…'):online?(local&&local.api?t('运行模型','Run model'):t('打开已启动的本机页面 ↗','Open local dashboard ↗')):local?t('运行参考策略','Run reference'):t('查看参考解','Show reference');
}
function show(r){
  const who = r.mode==='api'?t('模型','Model'):t('离线参考','Offline reference');
  const cost = r.mode==='api'?' · '+r.calls+t(' 次请求',' requests')+' · '+(r.tokens??'—')+' tokens':'';
  $('result').textContent=who+' · '+(r.passed?t('通过','Passed'):t('未通过','Failed'))+' · '+t('提交 ','Submitted ')+r.value+' / '+t('参考 ','Reference ')+r.reference+
      '\n'+t('试查 ','Inspected ')+r.inspected.join(', ')+cost+' · '+r.wall_s+'s\nSHA256 '+r.physical.slice(0,16);
}
function preview(){
  if(selected==='sizing'){
    const rows=comparison().filter(r=>!r.over_s && r.on_time>=current.on_time && r.success.B*100>=current.success.B*99);
    const peak=Math.max(...rows.map(r=>r.success.A));
    const best=rows.find(r=>r.success.A*100>=peak*98);
    $('result').textContent=t('参考解为 ','Reference • ')+best.hosts+t(' 台。合规方案最多按时完成 ',' hosts. Best safe count ')+num(peak)+t(' 个请求，这个配置按时完成 ',' requests. Chosen run ')+num(best.success.A)+t(' 个。',' requests.');
  } else if(selected==='audit'){
    const rows=current.windows.slice(0,4).map(w=>w.A[1]);
    $('result').textContent=t('参考解 · 四个 30 秒窗口\n','Reference • Four 30 s windows\n')+rows.join(' + ')+' = '+num(rows.reduce((a,b)=>a+b,0));
  } else {
    const data=grid.control;
    $('result').textContent=t('参考回放 · 推理主机下限 / 主集群按时完成的请求 / 按期作业','Reference • host floor / main completions / on-time jobs')+'\n'+
    data.map(r=>(r.floor||t('原状','Base'))+'  /  '+num(r.A)+'  /  '+r.jobs.length+(r.safe?'   ✓':'')).join('\n');
  }
}
$('run').onclick=async()=>{
  if(!current||busy)return;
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

for(const b of $('modes').children)b.onclick=()=>{online=b.id==='api';$('result').textContent='';lab();};
$('copy').onclick=async()=>{
  try{await navigator.clipboard.writeText($('command').textContent);$('copyLabel').textContent=t('已复制','Copied');}
  catch{$('copyLabel').textContent=t('请手动复制','Select text');}
};
for(const b of $('tabs').children)b.onclick=()=>{selected=b.dataset.id;$('result').textContent='';lab();};
function render(){
  if(!grid)return;
  current=comparison().find(r=>r.hosts===cfg.hosts);
  $('result').textContent='';
  updateFleet();compare();renderTime();metrics();lab();
}
function language(){
  document.documentElement.lang=en?'en':'zh-CN';
  for(const node of document.querySelectorAll('[data-en]')){
    if(!node.dataset.zh)node.dataset.zh=node.textContent;
    node.textContent=en?node.dataset.en:node.dataset.zh;
  }
  if(board)drawBoard();
  $('guide').href=repo+(en?'#readme':'/blob/main/README.zh.md');
  $('language').textContent=en?'中文':'EN';
  if(grid){parameters();render();}
}
$('lang').onclick=()=>{en=!en;language();};
$('reset').onclick=()=>{if(grid){stop();cfg={...defaults};index=4;parameters();render();}};
async function start(){
  language();
  try{
    if(location.hostname==='127.0.0.1'){
      try{
        const r=await fetch('/status');
        if(r.ok){
          local=await r.json();
          if(local.config){cfg=local.config;selected=local.case;online=local.api;}
        }
      }catch{}
    }
    const res=await fetch('./grid.json');
    if(!res.ok)throw Error();
    grid=await res.json();
    controls();parameters();render();
    if(location.hash==='#evaluate')$('evaluate').scrollIntoView({behavior:'instant'});
    if(!navigator.connection?.saveData) for(const n of grid.hosts){
      const next=new Image();
      next.fetchPriority='low';next.src='./site-'+n+'.webp';
    }
  }catch{$('error').textContent=t('无法加载回放数据。请刷新或运行 python3 factory.py --serve。','Replay data unavailable. Reload or run python3 factory.py --serve.');}
}
let board, metric='paired';
function drawBoard(){
  const notes={
    paired:t('共 96 个工况。每份工单对应两个或四个不同现场，模型必须全部通过才算成功。','For each of 96 tests, the model must pass every scenario associated with the same ticket and workload.'),
    single:t('每个现场单独评分。先计算每组工单的平均通过率，再对 32 个题组取平均。','Score each scenario separately, then average within each task and across the 32 tasks.'),
    allThree:t('同一组工单在三种负载下都要通过全部现场。共 32 组工单。','A task passes only if all its scenarios pass under all three workload seeds. There are 32 tasks.')
  };
  $('metricNote').textContent=notes[metric];
  for(const b of $('rankMode').children){
    b.classList.toggle('on',b.dataset.key===metric);
    b.setAttribute('aria-pressed',b.dataset.key===metric);
  }
  $('leaders').replaceChildren();
  $('reference').replaceChildren();
  const rows=board.rows.slice().sort((a,b)=>Number(!!b.client)-Number(!!a.client)||b[metric][0]-a[metric][0]);
  let rank=0;
  rows.forEach((r,i)=>{
    const [score,lo,hi]=r[metric];
    if(!i||rows[i-1][metric][0]!==score)rank=i+1;
    const row=$(r.client?'leaders':'reference').insertRow();
    row.insertCell().textContent=r.client?rank:'—';
    const label=document.createElement('th');
    label.scope='row';
    label.textContent=r.client?r.name:t('公开表查表规则','Public lookup rule');
    const client=document.createElement('small');
    client.textContent=r.client||t('固定规则对照','Fixed baseline');
    label.append(client);
    row.append(label);
    const plot=row.insertCell();
    plot.className='axis';
    plot.setAttribute('aria-hidden','true');
    const line=document.createElement('div');
    line.className='interval';
    for(const [key,value] of Object.entries({score,lo,hi}))line.style.setProperty('--'+key,value+'%');
    plot.append(line);
    const cell=row.insertCell();
    cell.textContent=score.toFixed(1)+'%';
    if(metric!=='single'){
      const count=document.createElement('small');
      count.textContent=r[metric+'Count']+' / '+(metric==='paired'?board.draws:board.groups);
      cell.append(count);
    }
    row.insertCell().textContent=lo.toFixed(1)+'–'+hi.toFixed(1)+'%';
  });
}
for(const button of $('rankMode').children)button.onclick=()=>{
  metric=button.dataset.key;
  if(board)drawBoard();
};
async function loadBoard(){
  try{
    const result=await fetch('./leaderboard.json');
    if(!result.ok)throw Error();
    board=await result.json();
    drawBoard();
  }catch{
    board=null;
    $('boardError').textContent=t('榜单暂时无法加载。','The leaderboard could not be loaded.');
  }
}
Promise.all([start(),loadBoard()]).then(()=>{
  const section=location.hash.slice(1);
  if(['sim','leaderboard','evaluate','overview'].includes(section))$(section).scrollIntoView({behavior:'instant'});
});
