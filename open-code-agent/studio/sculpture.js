// Shaded tubular trefoil, projected from a local triangle mesh.
window.sculpture = function(canvas) {
  const ctx=canvas.getContext('2d'), reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const path=t=>[Math.sin(t)+2*Math.sin(2*t),Math.cos(t)-2*Math.cos(2*t),-Math.sin(3*t)];
  const norm=a=>{let l=Math.hypot(...a);return a.map(v=>v/l)};
  const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const mesh=[],N=116,M=14;for(let i=0;i<N;i++){let t=i/N*Math.PI*2,p=path(t),q=path(t+.001),v=norm(q.map((n,k)=>n-p[k])),a=norm(cross(v,[0,0,1])),b=cross(v,a);mesh[i]=[];
  for(let j=0;j<M;j++){let u=j/M*Math.PI*2;mesh[i].push(p.map((n,k)=>n+.38*(a[k]*Math.cos(u)+b[k]*Math.sin(u))))}}
  let last=0,hover=0;canvas.onpointermove=e=>{hover=(e.offsetX/canvas.clientWidth-.5)*.4};
  function draw(now){if(!canvas.isConnected)return;if(!reduced)requestAnimationFrame(draw);if(now-last<48&&last)return;last=now;
    let w=canvas.clientWidth,h=canvas.clientHeight,d=Math.min(2,devicePixelRatio);if(!w||!h)return;if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){canvas.width=Math.round(w*d);canvas.height=Math.round(h*d)}
    ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h);let s=Math.min(w/7.7,h/6.5),rot=.47+(reduced?0:Math.sin(now/4100)*.14)+hover;
    function proj(p){let [x,y,z]=p;let X=x*Math.cos(rot)+z*Math.sin(rot),Z=z*Math.cos(rot)-x*Math.sin(rot);let Y=y*.85-Z*.527;return [X*.94-Y*.34,X*.34+Y*.94,Z*.85+y*.527]}
    let pts=mesh.map(r=>r.map(proj)),faces=[];for(let i=0;i<N;i++)for(let j=0;j<M;j++){let a=pts[i][j],b=pts[(i+1)%N][j],c=pts[(i+1)%N][(j+1)%M],e=pts[i][(j+1)%M];faces.push([a,b,c,e,(a[2]+c[2])/2,i,j])}
    let shadow=ctx.createRadialGradient(w*.52,h*.84,1,w*.52,h*.84,s*2);shadow.addColorStop(0,'#92754c30');shadow.addColorStop(1,'#92754c00');ctx.save();ctx.translate(0,h*.84);ctx.scale(1,.13);ctx.translate(0,-h*.84);ctx.fillStyle=shadow;ctx.fillRect(0,0,w,h*2);ctx.restore();
    faces.sort((a,b)=>a[4]-b[4]);for(let [a,b,c,e,z,i,j] of faces){let n=norm(cross(b.map((v,k)=>v-a[k]),e.map((v,k)=>v-a[k])));let light=Math.max(0,n[0]*.35-n[1]*.58+n[2]*.7);let lum=29+light*42+(i%4===0?5:0);ctx.fillStyle='hsl('+(16+light*9)+' 72% '+lum+'%)';ctx.strokeStyle='rgba(104,54,30,.24)';ctx.lineWidth=.45;ctx.beginPath();[a,b,c,e].forEach((p,k)=>ctx[k?'lineTo':'moveTo'](w*.52+p[0]*s,h*.48+p[1]*s));ctx.closePath();ctx.fill();ctx.stroke()}
  }draw(100);
};
