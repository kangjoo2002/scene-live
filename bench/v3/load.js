import http from 'k6/http';
import exec from 'k6/execution';
import {Counter,Trend} from 'k6/metrics';
import {SharedArray} from 'k6/data';
import '../../src/main/resources/static/screens.js';

const routes=new SharedArray('views',()=>JSON.parse(open(__ENV.TRACE)));
const rate=+__ENV.RATE, seconds=+__ENV.DURATION;
const duration=new Trend('screen_ms',true);
const ok=new Counter('successful'), bad=new Counter('wrong'), starts=new Counter('started');
export const options={
  maxRedirects:0,summaryTrendStats:['avg','med','p(95)','p(99)','max'],
  scenarios:{map:{executor:'constant-arrival-rate',rate,timeUnit:'1s',duration:seconds+'s',
    preAllocatedVUs:8,maxVUs:20,gracefulStop:'5s'}},
  thresholds:{
    http_req_failed:[{threshold:'rate<0.01',abortOnFail:true}],
    http_req_duration:[{threshold:'p(95)<1000',abortOnFail:true}],
    screen_ms:[{threshold:'p(95)<1000',abortOnFail:true}],
    dropped_iterations:[{threshold:'count<'+Math.ceil(rate*seconds*.01),abortOnFail:true}]
  }
};

export default async function () {
  const i=exec.scenario.iterationInTest, screen=__ENV.RUN+'-'+i;
  const row=routes[i%routes.length], q={...row.query,screen,mode:__ENV.MODE};
  const start=Date.now();
  starts.add(1);
  function send(part,version) {
    const args=version===undefined?q:{...q,version};
    const path=(part==='g'?'v1/map':'v3/'+part)+'?'+Object.keys(args).map(k=>k+'='+encodeURIComponent(args[k])).join('&');
    const trace=screen+'-'+part;
    const r=http.get('http://127.0.0.1:28083/api/'+path,{
      timeout:'3s',headers:{'Accept-Encoding':'gzip','X-Trace':trace},tags:{trace}});
    if (r.status!==200 || r.headers['X-Scene']!=='scene-v3' || r.headers['Content-Encoding']!=='gzip')
      throw Error('bad response');
    return JSON.parse(r.body);
  }
  try {
    const result=await Screens.read(q,send,()=>true);
    const elapsed=Date.now()-start;
    const pins=JSON.stringify(result.pins);
    const state=pins===row.west?'west':pins===row.east?'east':'wrong';
    if(state==='wrong') throw Error('fields');
    duration.add(elapsed,{screen,state,version:String(result.version),start:String(start),retry:String(!!result.recovered)});
    ok.add(1);
  } catch(e) {
    bad.add(1);
    exec.test.abort('screen failure '+screen+' '+e.message);
  }
}
export function handleSummary(data) { return { [__ENV.RECORD]:JSON.stringify(data.metrics) }; }
