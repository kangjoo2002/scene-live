// Shared by the experimental map, Node regression tests and the load driver.
globalThis.Screens = (() => {
  function xyz(lon,lat) {
    const r=lat*Math.PI/180;
    return [Math.floor((lon+180)/360*65536), Math.floor((1-Math.log(Math.tan(r)+1/Math.cos(r))/Math.PI)*32768)];
  }
  function keys(bbox) {
    const [w,s,e,n]=bbox.split(',').map(Number);
    const [x,y]=xyz(w,n), [u,v]=xyz(e,s);
    if ((u-x+1)*(v-y+1)>100) throw Error('coverage');
    const ids=[];
    for(let i=x;i<=u;i++) for(let j=y;j<=v;j++) ids.push('16/'+i+'/'+j);
    return ids;
  }
  function assemble(q,parts,full=false) {
    const required=keys(q.bbox);
    const [w,s,e,n]=q.bbox.split(',').map(Number);
    const places=new Set(), slots=new Set(), pins=[];
    if (parts.length!==(full?1:2)) throw Error('incomplete');
    for (const [index,p] of parts.entries()) {
      const part=full?'full':['a','b'][index];
      if (!p || p.part!==part || !Number.isSafeInteger(p.version) || p.version!==parts[0].version ||
          ['screen','bbox','at','kind'].some(k=>q[k]!==p[k])) throw Error('context');
      const owned=required.filter(t=>full || Number(t.split('/')[1])%2===index);
      if (JSON.stringify(owned)!==JSON.stringify(p.tiles)) throw Error('coverage');
      for (const pin of p.pins) {
        if (places.has(pin.id) || !pin.programs.length ||
            !(w<=pin.lon && pin.lon<=e && s<=pin.lat && pin.lat<=n) ||
            !owned.includes('16/'+xyz(pin.lon,pin.lat).join('/'))) throw Error('place');
        places.add(pin.id);
        for (const t of pin.programs) {
          if (!t.id || !t.eventId || slots.has(t.id)) throw Error('program');
          slots.add(t.id);
        }
        pins.push(pin);
      }
    }
    pins.sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);
    return {pins,version:parts[0].version,recovered:full};
  }
  async function read(q,send,latest) {
    if (q.mode==='G') return {...await send('g'),version:'G',recovered:false};
    try {
      const reverse=q.first==='b';
      const first=await send(reverse?'b':'a');
      if (!latest()) return;
      const second=await send(reverse?'a':'b',q.mode==='P'?first.version:undefined);
      return assemble(q,reverse?[second,first]:[first,second]);
    } catch (e) {
      if (!latest()) return;
      return assemble(q,[await send('full')],true);
    }
  }
  return {keys,assemble,read};
})();
