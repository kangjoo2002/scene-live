import http from 'k6/http';
import exec from 'k6/execution';
import {SharedArray} from 'k6/data';
import {Counter,Trend} from 'k6/metrics';
const rate=+__ENV.RATE,seconds=+__ENV.SEC,vu=+__ENV.VU;
const kind=__ENV.CASE;
const data=new SharedArray('oracle',()=>JSON.parse(open(__ENV.INPUT))[kind==='F'?'B':kind]);
const starts=new Counter('started'),ok=new Counter('successful'),bad=new Counter('wrong'),screen=new Trend('screen',true);
export const options={maxRedirects:0,summaryTrendStats:['avg','med','p(95)','p(99)','max'],
 scenarios:{map:{executor:'constant-arrival-rate',rate,timeUnit:'1s',duration:seconds+'s',preAllocatedVUs:vu,maxVUs:vu,gracefulStop:'4s'}},
 thresholds:{http_req_failed:[{threshold:'rate<0.01',abortOnFail:true}],http_req_duration:[{threshold:'p(95)<1000',abortOnFail:true}],
 screen:[{threshold:'p(95)<1000',abortOnFail:true}],dropped_iterations:[{threshold:'count<'+Math.ceil(rate*seconds*.01),abortOnFail:true}]}};
export default function(){
 const i=exec.scenario.iterationInTest, item=data[i%data.length], enc='FS'.includes(kind)?'identity':'gzip';
 starts.add(1);
 const t=Date.now();
 const r=http.get('http://127.0.0.1:'+__ENV.PORT+item.path,{timeout:'3s',headers:{'Accept-Encoding':enc,'X-Trace':__ENV.RUN+'-'+i}});
 if(r.status!==200)return;
 const matches=r.headers['X-Scene']==='scene-v4'&&(r.headers['Content-Encoding']||'identity')===enc&&r.body===item.body;
 if(!matches){bad.add(1);exec.test.abort('incorrect body');}
 if(kind!=='S')JSON.parse(r.body);
 screen.add(Date.now()-t);ok.add(1);
}
export function handleSummary(d){return {[__ENV.OUT]:JSON.stringify(d.metrics)};}
