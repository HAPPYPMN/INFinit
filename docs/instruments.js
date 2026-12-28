'use strict';

// The perspective faces are drawn in their own local coordinates. One cabinet holds eight hosts.
const hardware = (() => {
  const repeat = (n, fn) => Array.from({length:n}, (_,i) => fn(i)).join('');
  const rect = (x,y,w,h,fill,rx=0) =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${rx}" fill="${fill}"/>`;

  function draw(kind, units) {
    const id = kind + 'Art';
    const metal = (name, colors, vertical=false) =>
      `<linearGradient id="${id+name}" x2="${vertical?0:1}" y2="${vertical?1:0}">${colors.map((c,i) =>
        `<stop offset="${i/(colors.length-1)}" stop-color="${c}"/>`).join('')}</linearGradient>`;
    const ink = name => 'url(#'+id+name+')';
    const defs = metal('case',['#f6f9fc','#bdc6d3','#ecf0f4','#a3aebb'],true)
      + metal('side',['#98a5b4','#c4cfdb','#adb7c6'])
      + metal('lid',['#e1e7ee','#fff','#e4eaf0'])
      + metal('door',['#495566','#202b3b','#394656','#131c27'],true)
      + metal('disc',['#536579','#303e50','#495c70'])
      + `<filter id="${id}shadow" x="-50%" y="-100%" width="200%" height="300%"><feGaussianBlur stdDeviation="4.3"/></filter>`;
    function box(x,y,w,h,d,face) {
      const front = rect(0,0,w,h,ink('case'),1.3)+rect(1,1,w-2,1,'#fff',.5)+face;
      const side = rect(0,0,d,h,ink('side'),1.3);
      const lid = rect(0,0,w,d,ink('lid'),1);
      return `<g transform="translate(${x} ${y})">
        <g transform="matrix(.66 -.32 0 1 ${w} ${w*.16})">${side}</g>
        <g transform="matrix(1 .16 .66 -.32 0 0)">${lid}</g>
        <g transform="matrix(1 .16 0 1 0 0)">${front}</g></g>`;
    }
    let drawing = '';
    if(kind==='compute') {
      const width = Math.min(39,192/units);
      const left = (260 - units*width - 32)/2;
      drawing = repeat(units,i=>{
        const face=rect(2,10,width-5,84,'#172330',1)+rect(4,5,width*.4,2,'#758596',.5)
          + repeat(8,j=>{
            const y = 11.5 + j*10.2;
            return rect(3,y,width-7,9,ink('door'),.6)
              +rect(5,y+2,width-16,2,'#566878',.7)
              +`<rect class="diode" x="${width-8}" y="${y+2}" width="2.5" height="2.4" rx=".6"/>`;
          });
        return box(left+i*width,22+(i-(units-1)/2)*width*.16,width-1,98,48,face);
      });
    } else if(kind==='network') {
      drawing = repeat(3,j=>{
        const ports = repeat(2,row=>repeat(12,k=>{
          const x=9+k*11, y=4+row*7.6;
          return rect(x,y,9.5,6.5,'#111b28',.6)+rect(x+1,y+1,7.5,3.7,'#536479',.4)
            +`<rect class="diode" x="${x+1}" y="${y+1.2}" width="7.3" height="2.5" rx=".6"/>`;
        }));
        return box(34,86-26*j,146,22,78,rect(4,2,138,17.6,ink('door'),1)+ports);
      });
    } else {
      drawing=repeat(2,j=>{
        const slots=repeat(12,k=>{
          const x=9+k*10.5;
          return rect(x,4.5,9.3,31,ink('disc'),1)
            +rect(x+1.2,6.4,6.8,20,'#182737',.7)
            +rect(x+2.8,9,3.6,13,'#37495b',1)
            +rect(x+1.6,28,6,3,'#92a0ac',.8)
            +`<rect class="diode" x="${x+1.9}" y="32" width="5.5" height="1.5" rx=".4"/>`;
        });
        return box(39,73-j*43,142,40,64,rect(3,2.5,136,35,'#1d2c39',1)+slots);
      });
    }
    return `<svg viewBox="0 0 260 150" aria-hidden="true" focusable="false"><defs>${defs}</defs>
      <ellipse cx="130" cy="119" rx="${kind==='compute'?Math.min(101,units*22+17):92}" ry="12"
        fill="#142744" opacity=".22" filter="${ink('shadow')}"/>${drawing}</svg>`;
  }

  function update(kind, load, hosts) {
    const device=document.getElementById(kind+'Device');
    const units=kind==='compute'?hosts/8:1;
    if(device.dataset.units!==String(units)){
      device.innerHTML=draw(kind,units);
      device.dataset.units=units;
    }
    const leds=device.querySelectorAll('.diode');
    const active=Math.round(load*leds.length/100);
    leds.forEach((led,i)=>led.classList.toggle('lit',(i*13)%leds.length<active));
  }
  return {update};
})();
