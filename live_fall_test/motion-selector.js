// Candidate only: preserve both endpoints and cover all six interior time bands.
// In each band favor visible motion over its midpoint, keeping the same image budget.
(function(core){
  const original=core.temporalFrames;
  core.temporalFrames=items=>{
    const f=[...items].sort((a,b)=>a.timestamp-b.timestamp);
    if(f.length<=8||!f.some(x=>Number.isFinite(x.motion)&&x.motion>0))return original(items);
    const out=[f[0]], n=f.length-2;
    for(let i=0;i<6;i++){
      const lo=1+Math.floor(i*n/6), hi=1+Math.floor((i+1)*n/6);
      let best=f[Math.floor((lo+hi-1)/2)];
      for(const x of f.slice(lo,hi))if(Number.isFinite(x.motion)&&x.motion>(Number.isFinite(best.motion)?best.motion:0))best=x;
      out.push(best);
    }
    return [...out,f.at(-1)];
  };
})(globalThis.MonitorCore);
