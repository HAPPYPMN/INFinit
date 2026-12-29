'use strict';

const $ = id => document.getElementById(id);
const defaults = { hosts:32, peak:11, network:1, storage:1 };
const measures = ['hosts','peak','network','storage'];
const repo = 'https://github.com/HAPPYPMN/INFinit';
let locale=new URLSearchParams(location.search).get('lang');
if(!Object.hasOwn(MESSAGES,locale))locale='en';
const t=(key,...args)=>MESSAGES[locale][key].replace(/\{(\d+)\}/g,(_,i)=>args[i]);
const num=x=>x.toLocaleString(locale);
const time = s => [Math.floor(s/60),s%60].map(v=>String(v).padStart(2,'0')).join(':');
let cfg={...defaults}, grid, current, index=4, timer, selected='sizing', online=false;
let local=null, busy=false, downloadURL, lastResult;
const comparison = () => grid.runs.filter(r=>measures.slice(1).every(k=>r[k]===cfg[k]));

function updateFleet(){
  const img=$('machine'), src='./site-'+cfg.hosts+'.webp';
  if (img.getAttribute('src')!==src) img.src=src;
  $('leftSite').textContent=t('left',cfg.hosts);
  $('rightSite').textContent=t('right');
  img.alt=t('machine',cfg.hosts/8);
  const n=num(current.success.A), power=current.kwh.toFixed(2);
  $('summary').innerHTML=t('summary',n,power);
}
const signals=['compute','network','storage'];
const configKey=k=>k==='compute'?'hosts':k;
const activeHosts=w=>w.A[3]+w.A[4]+w.A[5];
const utilization=(w,k,run)=>k==='compute'?100*activeHosts(w)/run.hosts:w[k];
const dec=(n,d=1)=>n.toLocaleString(locale,{minimumFractionDigits:d,maximumFractionDigits:d});
let plot='traffic', pinned=null, speed=1;

function controls(){
  for (const channel of ['hosts',...signals]){
    const key=configKey(channel);
    for(const value of grid[key]){
      const btn=document.createElement('button');
      btn.value=value;
      btn.onclick=()=>{
        if(cfg[key]===value)return;
        cfg[key]=value;
        render();
      };
      $(channel).append(btn);
    }
  }
  $('peak').onchange=()=>{cfg.peak=+$('peak').value;render();};
  $('seek').max=grid.runs[0].windows.length-1;
}
function parameters(){
  $('peak').replaceChildren(...grid.peak.map(peak=>new Option(t('rate',peak*8),peak,false,cfg.peak===peak)));
  $('plotMode').setAttribute('aria-label',t('trends'));
  $('speed').setAttribute('aria-label',t('speed',speed));
  for (const channel of ['hosts',...signals]){
    const k=configKey(channel);
    for(const btn of $(channel).children){
      const v=+btn.value;
      if(k==='hosts'){
        btn.textContent=v;
        btn.setAttribute('aria-label',t('hostCount',v));
      }else{
        const run=grid.runs.find(row=>row[k]===v);
        const capacity=k==='network'?run.net_gbs:run.store_gbs;
        btn.textContent=dec(capacity);
        btn.setAttribute('aria-label',t(k)+' '+dec(capacity)+' GB/s');
      }
      btn.setAttribute('aria-pressed',cfg[k]===v);
      btn.classList.toggle('on',cfg[k]===v);
    }
  }
}
function pinDisplay(){
  $('pin').setAttribute('aria-pressed',!!pinned);
  $('pin').querySelector('span').textContent=t(pinned?'unpin':'pin');
  $('pinnedConfig').hidden=!pinned;
  $('pinnedConfig').textContent=pinned?t('pinned')+' · '+
    [t('hostCount',pinned.hosts),t('rate',pinned.peak*8),t('networkTitle')+' '+dec(pinned.net_gbs)+' GB/s',
     t('storageTitle')+' '+dec(pinned.store_gbs)+' GB/s'].join(' · '):'';
}
$('pin').onclick=()=>{
  if(!current)return;
  pinned=pinned?null:current;
  pinDisplay();metrics();renderTime();
};
for(const btn of document.querySelectorAll('#plotMode button, .inspect')){
  btn.onclick=()=>{
    if(!current)return;
    plot=btn.dataset.key||btn.dataset.plot;
    renderTime();
    if(btn.matches('.inspect')&&$('curve').getBoundingClientRect().bottom>innerHeight)
      document.querySelector('.monitor').scrollIntoView({block:'center'});
  };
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
    b.setAttribute('aria-label',t('bar',r.hosts,num(r.success.A),energy));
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
  $('insight').textContent=t(gain===0?'same':gain>0?'gain':'loss',a.hosts,num(Math.abs(gain)))+
    ' '+t(delta>0?'rise':'fall',consumption);
}
const palette={compute:'#1868d5',network:'#7856cc',storage:'#008571',neutral:'#818c9f',amber:'#be6515'};
function lines(){
  const series=(label,color,fn,format=num,overlay=false)=>({
    label:t(label),color,values:(overlay?pinned:current).windows.map(fn),format,overlay
  });
  const {compute,network,storage,neutral,amber}=palette;
  if(plot==='traffic')return [
    series('incoming',neutral,w=>w.A[0]/30,dec),
    series('timely',compute,w=>w.A[1]/30,dec),
    ...(pinned?[series('pinnedRate',amber,w=>w.A[1]/30,dec,true)]:[])
  ];
  if(plot==='allocation')return [series('prefill',compute,w=>w.A[3]),
    series('decode',network,w=>w.A[4]),series('training',storage,w=>w.A[5])];
  if(plot==='bandwidth')return ['network','storage'].map(k=>
    series(k+'Title',palette[k],w=>w[k],n=>dec(n)+'%'));
  return [series('main',compute,w=>w.A[2]),series('neighbor',storage,w=>w.B[2])];
}
function tracePath(values,x,y){
  return values.map((v,i)=>(i?'L':'M')+x(i).toFixed(2)+' '+y(v).toFixed(2)).join(' ');
}
function areaFill(name,color){
  return `<defs><linearGradient id="${name}" x1="0%" y1="0%" x2="0%" y2="100%">
    <stop offset="0%" stop-color="${color}" stop-opacity=".17"/>
    <stop offset="100%" stop-color="${color}" stop-opacity=".008"/>
    </linearGradient></defs>`;
}
function instruments(){
  const w=current.windows[index];
  for(const k of signals){
    const values=current.windows.map(v=>utilization(v,k,current));
    const v=values[index],color=palette[k];
    hardware.update(k,v,cfg.hosts);
    $(k+'Read').textContent=dec(v)+'%';
    $(k+'Unit').textContent=k==='compute'?t('active',activeHosts(w),current.hosts):t('used');
    const label=t(k+'Title')+' · '+$(k+'Unit').textContent+' · '+dec(v)+'%';
    const panel=$(k+'Device').parentElement;
    panel.setAttribute('aria-label',label);
    panel.title=label;
    const x=i=>4+152*i/(values.length-1),y=n=>48-42*n/100;
    const path=tracePath(values,x,y);
    $(k+'Spark').innerHTML=areaFill(k+'Wash',color)+
      `<path d="${path}L156 51 H4 Z" fill="url(#${k}Wash)" stroke="none"/>
      <path d="${path}" fill="none" stroke="${color}" stroke-width="1.8" vector-effect="non-scaling-stroke"/>
      <line x1="${x(index)}" x2="${x(index)}" y1="3" y2="51" stroke="${color}" opacity=".32" stroke-width="1"/>
      <circle cx="${x(index)}" cy="${y(v)}" r="3.4" stroke="white" stroke-width="1.4" fill="${color}"/>`;
  }
  const wire=document.querySelector('.fabric');
  wire.style.setProperty('--flow', (2.7-w.network*.019)+'s');
  wire.style.setProperty('--io', (3.5-w.storage*.024)+'s');
  wire.classList.toggle('idle',!w.storage);
}
function chart(){
  if(!current)return;
  const data=lines(), W=$('curve').clientWidth, H=$('curve').clientHeight;
  if(!W)return;
  const a=W<440?40:50, b=W-22, top=12, base=H-28;
  const windows=current.windows,last=windows.length-1;
  const maxValue=Math.max(...data.flatMap(s=>s.values));
  const quantum=plot==='traffic'?10:plot==='backlog'?100:1;
  const step=plot==='bandwidth'?25:Math.max(1,Math.ceil(maxValue/(4*quantum)))*quantum;
  const x=i=>a+(b-a)*i/last, y=v=>base-(base-top)*v/(4*step);
  const text=(x,y,s,align)=>`<text x="${x}" y="${y}" text-anchor="${align}">${s}</text>`;
  let out='';
  $('seek').style.left=a+'px';
  $('seek').style.width=(b-a)+'px';
  for(let j=0;j<=4;j++){
    const v=step*j;
    out+=`<path d="M${a} ${y(v)} H${b}" stroke="#e3e8ef" stroke-width="1"/>`+
      text(a-9,y(v)+4,num(v)+(plot==='bandwidth'?'%':''),'end');
  }
  for(const i of W<520?[0,9,19]:[0,3,7,11,15,19])out+=text(x(i),base+21,time(windows[i].end),'middle');
  for(const s of data){
    const path=tracePath(s.values,x,y);
    if(s.color===palette.compute||plot==='bandwidth'&&s.color===palette.network)
      out+=areaFill('plotWash',s.color)+`<path d="${path}L${b} ${base}H${a}Z" fill="url(#plotWash)" stroke="none"/>`;
    out+=`<path d="${path}" stroke="${s.color}" stroke-width="${s.overlay?2:2.4}" ${s.overlay?'stroke-dasharray="4 5"':''}/>`;
  }
  out+=`<path d="M${x(index)} ${top-5} V${base}" stroke="#465466" stroke-width="1"/>`;
  for(const s of data)out+=`<circle cx="${x(index)}" cy="${y(s.values[index])}" r="4.7" fill="${s.color}" stroke="#fff" stroke-width="2"/>`;
  $('curve').innerHTML=out;
}
function renderTime(){
  const w=current.windows[index];
  $('seek').value=index;
  $('clock').textContent=time(w.end-30)+' – '+time(w.end);
  $('seek').setAttribute('aria-valuetext',$('clock').textContent);
  $('play').setAttribute('aria-label',t(timer?'pause':'play'));
  for(const b of $('plotMode').children)b.setAttribute('aria-pressed',b.dataset.key===plot);
  $('legend').replaceChildren(...lines().map(s=>{
    const item=document.createElement('span');
    item.style.setProperty('--trace',s.color);
    item.classList.toggle('overlay',s.overlay);
    item.append(s.label);
    const value=document.createElement('strong');
    value.textContent=s.format(s.values[index]);
    item.append(value);
    return item;
  }));
  $('window').textContent=plot==='allocation'?t('hostRead',activeHosts(w),cfg.hosts):
    plot==='bandwidth'?t('capacityRead',dec(current.net_gbs),dec(current.store_gbs)):
    t('queueRead',num(w.A[2]),num(w.B[2]));
  $('pools').innerHTML=['A','B'].map(side=>{
    const wv=w[side];
    return '<tr><td>'+t(side==='A'?'main':'neighbor')+'</td>'+[3,4,5,2].map(k=>'<td>'+num(wv[k])+'</td>').join('')+'</tr>';
  }).join('');
  instruments();chart();
}
function stop(){
  clearInterval(timer);timer=null;
  $('sim').classList.remove('playing');
  $('play').querySelector('use').setAttribute('href','#start');
  $('play').setAttribute('aria-label',t('play'));
}
function play(){
  if(index===current.windows.length-1)index=0;
  $('sim').classList.add('playing');
  $('play').querySelector('use').setAttribute('href','#pause');
  timer=setInterval(()=>{
    index++;
    if(index===current.windows.length-1)stop();
    renderTime();
  },1150/speed);
  renderTime();
}
$('play').onclick=()=>{if(current)timer?stop():play();};
$('speed').onclick=()=>{
  speed=speed===4?1:speed*2;
  $('speed').textContent=speed+'×';
  $('speed').setAttribute('aria-label',t('speed',speed));
  if(timer){stop();play();}
};
$('seek').oninput=e=>{if(!grid)return;stop();index=+e.target.value;renderTime();};
$('seek').onpointermove=e=>{
  if(!grid||timer||e.pointerType!=='mouse'||e.buttons)return;
  const box=e.target.getBoundingClientRect();
  const value=Math.round((e.clientX-box.left)/box.width*(current.windows.length-1));
  if(value!==index && value>=0 && value<current.windows.length){index=value;renderTime();}
};
new ResizeObserver(chart).observe($('curve'));
function metrics(){
  const rows=[
    ['mainTotal',r=>r.success.A,t('requests')],
    ['peerTotal',r=>r.success.B,t('requests')],
    ['jobsTotal',r=>r.on_time,t('jobs')],
    ['both',r=>r.kwh,'kWh']];
  $('metrics').innerHTML=rows.map(([key,get,unit])=>{
    const value=get(current),fmt=key==='both'?n=>dec(n,2):num;
    const delta=pinned?Number((value-get(pinned)).toFixed(2)):0;
    const change=pinned?'<small class="delta">'+(delta>0?'+':'')+fmt(delta)+' '+unit+'</small>':'';
    return '<div class="metric"><span>'+t(key)+'</span><strong>'+fmt(value)+' <small>'+unit+'</small></strong>'+change+'</div>';
  }).join('');
  if(downloadURL)URL.revokeObjectURL(downloadURL);
  downloadURL=URL.createObjectURL(new Blob([JSON.stringify(current,null,2)],{type:'application/json'}));
  $('download').href=downloadURL;
  $('download').download='replay-'+current.physical.slice(0,12)+'.json';
}
const clone='git clone '+repo+'.git\ncd INFinit\n';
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
  $('brief').textContent=t(selected);
  const setting=t('settings',cfg.hosts,cfg.peak*8,current.net_gbs,current.store_gbs);
  $('scope').textContent=selected==='control'?t('controlScope'):
    setting+' '+t(selected==='sizing'?'guard':'auditScope');
  $('command').textContent=(local?'':clone)+'python3 factory.py '+(online?'--serve --api ':'')+'--case '+selected+flags();
  $('copyLabel').textContent=t('copy');
  const connected=local&&local.api;
  $('hint').textContent=t(online?(connected?'enabled':'apiHint'):'offlineHint');
  $('run').disabled=busy;
  $('run').textContent=t(busy?'running':online?(connected?'runModel':'dashboard'):local?'runRef':'showRef');
}
function show(r){
  lastResult=r;
  const who=t(r.mode==='api'?'agent':'baseline');
  const cost=r.mode==='api'?' · '+t('calls',r.calls)+' · '+(r.tokens??'—')+' tokens':'';
  $('result').textContent=who+' · '+t(r.passed?'passed':'failed')+' · '+t('submitted')+' '+r.value+' / '+t('reference')+' '+r.reference+
    '\n'+t('inspected')+' '+r.inspected.join(', ')+cost+' · '+r.wall_s+'s\nSHA256 '+r.physical.slice(0,16);
}
function preview(){
  lastResult='preview';
  if(selected==='sizing'){
    const rows=comparison().filter(r=>!r.over_s && r.on_time>=current.on_time && r.success.B*100>=current.success.B*99);
    const peak=Math.max(...rows.map(r=>r.success.A));
    const best=rows.find(r=>r.success.A*100>=peak*98);
    $('result').textContent=t('sizeAnswer',best.hosts,num(peak),num(best.success.A));
  } else if(selected==='audit'){
    const rows=current.windows.slice(0,4).map(w=>w.A[1]);
    $('result').textContent=t('auditAnswer')+'\n'+rows.join(' + ')+' = '+num(rows.reduce((a,b)=>a+b,0));
  } else {
    const data=grid.control;
    $('result').textContent=t('controlAnswer')+'\n'+
    data.map(r=>(r.floor||t('base'))+'  /  '+num(r.A)+'  /  '+r.jobs.length+(r.safe?'   ✓':'')).join('\n');
  }
}
$('run').onclick=async()=>{
  if(!current||busy)return;
  if(online&&!(local&&local.api)){
    lastResult=null;
    $('result').textContent=t('startLocal');
    window.open('http://127.0.0.1:8765/?lang='+locale+'#evaluate','_blank','noopener,noreferrer');return;
  }
  if(!local){preview();return;}
  if(online&&!confirm(t('confirm',local.turns))) return;
  busy=true; $('run').disabled=true; lastResult=null;$('result').textContent='';lab();
  const before=JSON.stringify([cfg,selected,online]);
  try{
    const response=await fetch('/evaluate',{method:'POST',headers:{'Content-Type':'application/json','X-Factory':'sample'},
      body:JSON.stringify({case:selected,config:cfg,mode:online?'api':'reference'})});
    const obj=await response.json();
    if(before!==JSON.stringify([cfg,selected,online])) $('result').textContent=t('changed');
    else if(response.ok)show(obj);
    else $('result').textContent=obj.error||t('error');
  } catch { $('result').textContent=t('disconnect'); }
  finally {busy=false; $('run').disabled=false;lab();}
};

for(const b of $('modes').children)b.onclick=()=>{online=b.id==='api';lastResult=null;$('result').textContent='';lab();};
$('copy').onclick=async()=>{
  try{await navigator.clipboard.writeText($('command').textContent);$('copyLabel').textContent=t('copied');}
  catch{$('copyLabel').textContent=t('manual');}
};
for(const b of $('tabs').children)b.onclick=()=>{selected=b.dataset.id;lastResult=null;$('result').textContent='';lab();};
function render(){
  if(!grid)return;
  current=comparison().find(r=>r.hosts===cfg.hosts);
  lastResult=null;$('result').textContent='';
  parameters();pinDisplay();updateFleet();compare();renderTime();metrics();lab();
}
function language(){
  document.documentElement.lang=locale==='zh'?'zh-CN':locale;
  document.title=t('pageTitle');
  for(const node of document.querySelectorAll('[data-i18n]'))node.textContent=t(node.dataset.i18n);
  for(const button of $('languages').children){
    const active=button.dataset.locale===locale;
    button.setAttribute('aria-pressed',active);
    if(active)$('language').textContent=button.textContent;
  }
  for(const [id,key] of Object.entries({lang:'language',languages:'language',rankMode:'metric',bars:'compare',
    hosts:'size',tabs:'samples',modes:'mode',seek:'seek'}))$(id).setAttribute('aria-label',t(key));
  $('guide').href=repo+(locale==='zh'?'/blob/main/README.zh.md':'#readme');
  if(board)drawBoard();
  if(grid){
    parameters();pinDisplay();updateFleet();compare();renderTime();metrics();lab();
    if(lastResult==='preview')preview();
    else if(lastResult)show(lastResult);
  }
}
function menu(open){
  $('languages').hidden=!open;
  $('lang').setAttribute('aria-expanded',open);
  if(open)$('languages').querySelector('[aria-pressed=true]').focus();
}
$('lang').onclick=()=>menu($('languages').hidden);
for(const button of $('languages').children)button.onclick=()=>{
  locale=button.dataset.locale;
  const url=new URL(location.href);
  if(locale==='en')url.searchParams.delete('lang');
  else url.searchParams.set('lang',locale);
  history.replaceState(null,'',url);
  menu(false);language();$('lang').focus({preventScroll:true});
};
document.addEventListener('click',e=>{if(!e.target.closest('.locale'))menu(false);});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('languages').hidden){menu(false);$('lang').focus();}
});
document.querySelector('.locale').addEventListener('focusout',e=>{
  if(e.relatedTarget&&!e.currentTarget.contains(e.relatedTarget))menu(false);
});
$('reset').onclick=()=>{if(grid){stop();cfg={...defaults};index=4;speed=1;$('speed').textContent='1×';pinned=null;plot='traffic';render();}};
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
    controls();render();
    if(location.hash==='#evaluate')$('evaluate').scrollIntoView({behavior:'instant'});
    if(!navigator.connection?.saveData) for(const n of grid.hosts){
      const next=new Image();
      next.fetchPriority='low';next.src='./site-'+n+'.webp';
    }
  }catch{$('error').textContent=t('gridError');}
}
let board, metric='paired';
function drawBreakdown(){
  const body=$('detailRows');
  body.replaceChildren();
  for(const r of board.rows.filter(entry=>entry.client)){
    const row=body.insertRow();
    const name=document.createElement('th');
    name.scope='row';
    name.textContent=r.name;
    const client=document.createElement('small');
    client.textContent=r.client;
    name.append(client);
    row.append(name);
    function value(label,text){
      const cell=row.insertCell();
      cell.dataset.label=t(label);
      cell.textContent=text;
    }
    for(const key of ['evidence','citation','rootCause','scenarioDiagnosis','safeService']){
      value(key==='citation'?'citationRate':key,r[key].toFixed(1)+'%');
    }
    const total=r.tokens>=1e6?(r.tokens/1e6).toFixed(2)+'M':(r.tokens/1e3).toFixed(1)+'k';
    value('tokensLabel',total+' ('+r.outputTokensK.toFixed(1)+'k)');
    value('duration',num(r.wallSeconds)+' s');
  }
}
function drawBoard(){
  $('metricNote').textContent=t(metric+'Note');
  drawBreakdown();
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
    label.textContent=r.client?r.name:t('lookup');
    const client=document.createElement('small');
    client.textContent=r.client||t('fixed');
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
    row.insertCell().textContent=lo==null||hi==null?'—':lo.toFixed(1)+'–'+hi.toFixed(1)+'%';
  });
}
for(const button of $('rankMode').children)button.onclick=()=>{
  metric=button.dataset.key;
  if(board)drawBoard();
};
async function loadBoard(){
  try{
    const result=await fetch('./leaderboard.json?v=1.5.0');
    if(!result.ok)throw Error();
    board=await result.json();
    drawBoard();
  }catch{
    board=null;
    $('boardError').textContent=t('boardError');
  }
}
Promise.all([start(),loadBoard()]).then(()=>{
  const section=location.hash.slice(1);
  if(['sim','leaderboard','evaluate','overview'].includes(section))$(section).scrollIntoView({behavior:'instant'});
});
