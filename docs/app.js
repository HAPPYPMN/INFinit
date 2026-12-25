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
  for (const btn of $('hosts').children){
    const active=+btn.value===cfg.hosts;
    btn.setAttribute('aria-pressed',active);
    btn.classList.toggle('on',active);
    btn.setAttribute('aria-label',t('hostCount',btn.value));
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
      const title=k==='peak'?t('rate',n*8):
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
  $('runname').textContent=t('replay',cfg.hosts);
  $('clock').textContent=time(w.end-30)+' – '+time(w.end);
  $('seek').setAttribute('aria-valuetext',$('clock').textContent);
  $('offered').textContent=(w.A[0]/30).toFixed(1);
  $('delivered').textContent=(w.A[1]/30).toFixed(1);
  $('play').setAttribute('aria-label',t(timer?'pause':'play'));
  $('window').textContent=t('usage',w.network.toFixed(1),w.storage.toFixed(1),num(w.A[2]));
  $('pools').innerHTML=['A','B'].map(side=>{
    const wv=w[side];
    return '<tr><td>'+t(side==='A'?'main':'neighbor')+'</td>'+[3,4,5,2].map(k=>'<td>'+num(wv[k])+'</td>').join('')+'</tr>';
  }).join('');
  chart();
}
function stop(){
  clearInterval(timer);timer=null;
  $('play').querySelector('use').setAttribute('href','#start');
  $('play').setAttribute('aria-label',t('play'));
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
    [t('mainTotal'),num(current.success.A),t('requests')],
    [t('peerTotal'),num(current.success.B),t('requests')],
    [t('jobsTotal'),current.on_time,t('jobs')],
    [t('both'),current.kwh.toFixed(2),'kWh']];
  $('metrics').innerHTML=metrics.map(([label,n,unit])=>'<div class="metric"><span>'+label+'</span><strong>'+n+' <small>'+unit+'</small></strong></div>').join('');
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
  updateFleet();compare();renderTime();metrics();lab();
}
function language(){
  document.documentElement.lang=locale==='zh'?'zh-CN':locale;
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
    parameters();updateFleet();compare();renderTime();metrics();lab();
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
  }catch{$('error').textContent=t('gridError');}
}
let board, metric='paired';
function drawBoard(){
  $('metricNote').textContent=t(metric+'Note');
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
    $('boardError').textContent=t('boardError');
  }
}
Promise.all([start(),loadBoard()]).then(()=>{
  const section=location.hash.slice(1);
  if(['sim','leaderboard','evaluate','overview'].includes(section))$(section).scrollIntoView({behavior:'instant'});
});
