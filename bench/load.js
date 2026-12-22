import http from 'k6/http';
import exec from 'k6/execution';
import { Counter } from 'k6/metrics';

const paths = JSON.parse(open('../results/raw/routes.json'))[__ENV.CASE];
const rate = Number(__ENV.RATE);
const ok = new Counter('successful');
const timeouts = new Counter('timeouts');
export const options = {
  discardResponseBodies: true, maxRedirects: 0,
  summaryTrendStats: ['avg','med','p(95)','p(99)','max'],
  scenarios: { viewport: {
    executor: 'constant-arrival-rate', rate, timeUnit: '1s',
    duration: __ENV.SECONDS_K6+'s', gracefulStop:'4s',
    preAllocatedVUs: Math.max(12,Math.ceil(rate*0.15)),
    maxVUs: Math.max(50, Math.ceil(rate*0.4))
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
  const response = http.get('http://127.0.0.1:18081/api/v1/'+path,
    {timeout:'3s',headers:{'Accept-Encoding':'identity'}});
  ok.add(response.status===200 ? 1 : 0);
  timeouts.add(response.error_code===1050 ? 1 : 0);
}
export function handleSummary(data) {
  return { [__ENV.RECORD]: JSON.stringify(data.metrics) };
}
