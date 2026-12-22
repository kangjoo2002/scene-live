import http from 'k6/http';
import exec from 'k6/execution';
import { Counter } from 'k6/metrics';

const paths = JSON.parse(open(__ENV.TRACE || '../results/raw/routes.json'))[__ENV.CASE === 'S' ? 'B' : __ENV.CASE];
const rate = Number(__ENV.RATE);
const ok = new Counter('successful');
const timeouts = new Counter('timeouts');
export const options = {
  discardResponseBodies: true, maxRedirects: 0,
  summaryTrendStats: ['avg','med','p(95)','p(99)','max'],
  scenarios: { viewport: {
    executor: 'constant-arrival-rate', rate, timeUnit: '1s',
    duration: __ENV.SECONDS_K6+'s', gracefulStop:'4s',
    preAllocatedVUs: Number(__ENV.PRE) || Math.max(12,Math.ceil(rate*0.15)),
    maxVUs: Number(__ENV.MAXVU) || Math.max(50, Math.ceil(rate*0.4))
  }},
  thresholds: {
    http_req_failed: [{threshold:'rate<0.01',abortOnFail:true}],
    http_req_duration: [{threshold:'p(95)<1000',abortOnFail:true}],
    dropped_iterations: [{threshold:'count<'+Math.ceil(rate*Number(__ENV.SECONDS_K6)*0.01),abortOnFail:true}]
  }
};
export default function () {
  const path = paths[exec.scenario.iterationInTest % paths.length];
  if (!/^(map\?|events\/lcd85\/guide$)/.test(path)) exec.test.abort('Invalid route');
  const port = __ENV.OCI_RUN ? 28081 : 18081;
  const route = __ENV.OCI_RUN && __ENV.CASE === 'S' ? '/__payload' : '/api/v1/'+path;
  const response = http.get('http://127.0.0.1:'+port+route,
    {timeout:'3s',headers:{'Accept-Encoding':'identity','X-Run':__ENV.OCI_RUN || 'local'}});
  if (__ENV.OCI_RUN && response.status === 200 && response.headers['X-Scene'] !== 'scene-v1b')
    exec.test.abort('Unexpected target');
  ok.add(response.status===200 ? 1 : 0);
  timeouts.add(response.error_code===1050 ? 1 : 0);
}
export function handleSummary(data) {
  return { [__ENV.RECORD]: JSON.stringify(data.metrics) };
}
