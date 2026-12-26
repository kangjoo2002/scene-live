const $ = id => document.getElementById(id);
const venuesDemo = new URLSearchParams(location.search).get('demo') === 'venues';
const map = new maplibregl.Map({
  container: 'map', center: [126.92, 37.551], zoom: 15, maxZoom: 19,
  maxBounds: venuesDemo ? [[124,33],[132,39]] : [[126.7, 37.4], [127.3, 37.75]], dragRotate: false,
  attributionControl: false,
  style: {
    version: 8,
    sources: {osm: {type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
      tileSize: 256, maxzoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}},
    layers: [
      {id: 'ground', type: 'background', paint: {'background-color': '#ecf1ef'}},
      {id: 'streets', type: 'raster', source: 'osm',
        paint: {'raster-saturation': -0.78, 'raster-brightness-min': 0.19}}
    ]
  }
});
map.addControl(new maplibregl.NavigationControl({showCompass: false}));
map.addControl(new maplibregl.AttributionControl({compact: false}));
map.addControl(new maplibregl.ScaleControl({unit: 'metric'}));
map.on('error', () => $('offline').hidden = false);
map.on('sourcedata', e => {
  if (e.tile?.state === 'loaded') $('offline').hidden = true;
});

let guide, replay, markers = [], kind = 'ALL', selected, request;
const clock = new Intl.DateTimeFormat('ko-KR', {
  timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
});
const programText = p => (p.kind === 'LIVE' ? '공연' : '팝업') + '  ' +
  clock.format(new Date(p.start)) + ' – ' + clock.format(new Date(p.end));
const point = p => [p.lon, p.lat];

function element(tag, text, className) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  return el;
}

function link(text, url) {
  const a = element('a', text + ' ↗');
  a.href = url;
  a.target = '_blank';
  a.rel = 'noopener';
  return a;
}

function render(pins) {
  if (!pins.some(pin => pin.id === selected)) selected = null;
  markers.forEach(marker => marker.remove());
  markers = [];
  $('list').replaceChildren();
  $('count').textContent = (replay ? '화면 안 진행 장소 ' : '전체 공연장 ') + pins.length + '곳';
  if (!pins.length) {
    $('list').append(element('p', '이 영역과 시각에 진행 중인 일정이 없습니다.'));
    selected = null;
  }
  const groups = new Map();
  pins.forEach((pin, index) => {
    const row = element('article', '');
    const button = element('button', '', 'place');
    const info = element('span', '');
    info.append(element('b', pin.label), element('small', pin.address),
      element('small', pin.description || pin.programs.map(programText).join(' · ') || '세부 시간 미확인', 'status'));
    button.append(element('span', index + 1, 'number'), info);
    const details = element('div', '', 'details');
    if (pin.alias) details.append(element('span', '다른 표기 · ' + pin.alias));
    details.append(link('장소 원문', pin.source));
    row.append(button, details);
    $('list').append(row);

    // Keep separate place IDs, even when the venue records share one building point.
    const key = point(pin).join(',');
    if (!groups.has(key)) groups.set(key, {marker: element('button', '', 'pin'), items: []});
    const {marker, items} = groups.get(key);
    function select() {
      selected = pin.id;
      document.querySelectorAll('article.active, .pin.active').forEach(el => el.classList.remove('active'));
      row.classList.add('active');
      marker.classList.add('active');
      if (items.length > 1) marker.querySelector('b').textContent = pin.label;
    }
    items.push({pin, index, select, row});
    button.onclick = () => {
      select();
      map.easeTo({center: point(pin), zoom: Math.max(map.getZoom(), 16), duration: 350});
    };
  });
  for (const {marker, items} of groups.values()) {
    const {pin, index} = items[0];
    const many = items.length > 1;
    marker.setAttribute('aria-label', items.map(item => item.pin.label).join(', '));
    marker.append(element('span', many ? items.length + '곳' : index + 1),
      element('b', many ? '공연장 선택' : pin.label));
    markers.push(new maplibregl.Marker({element: marker, anchor: 'bottom'})
      .setLngLat(point(pin)).addTo(map));
    items.find(item => item.pin.id === selected)?.select();
    marker.onclick = () => {
      const current = items.findIndex(item => item.pin.id === selected);
      const next = items[(current + 1) % items.length];
      next.select();
      next.row.scrollIntoView({block: 'nearest'});
    };
  }
}

const mode = new URLSearchParams(location.search).get('mode');
let applied;

function invalidate() {
  request?.abort();
  request = null;
  $('publication').hidden = true;
  applied = null;
}

async function load(path, done, failed) {
  request?.abort();
  const current = request = new AbortController();
  try {
    const response = await fetch('/api/' + path, {signal: current.signal});
    if (!response.ok) throw Error();
    const body = await response.json();
    if (request === current) done(body);
  } catch (error) {
    if (request === current && error.name !== 'AbortError') {
      if (failed) return failed();
      applied = null;
      render([]);
      $('list').textContent = '조회에 실패했습니다. 다시 시도해 주세요.';
    }
  }
}

async function consistent(target) {
  request?.abort();
  const current = request = new AbortController();
  const latest = () => current === request;
  const q = {...target,mode,screen:crypto.randomUUID(),at:target.at || new Date().toISOString()};
  const status = $('publication');
  status.hidden = false;
  status.textContent = '화면 확인 중…';
  async function send(part,version) {
    const params = new URLSearchParams(q);
    if (version !== undefined) params.set('version',version);
    const path = part === 'g' ? '/api/v1/map' : '/api/v3/'+part;
    const response = await fetch(path+'?'+params, {
      signal: AbortSignal.any([current.signal,AbortSignal.timeout(3000)]),
      headers:{'X-Trace':q.screen+'-'+part}
    });
    if (!response.ok) throw Error();
    return response.json();
  }
  try {
    const result = await Screens.read(q,send,latest);
    if (!latest()) return;
    render(result.pins);
    applied = {...q,...result};
    const count = result.pins.reduce((sum,p)=>sum+p.programs.length,0);
    status.textContent = '실험 '+mode+' · 요청 '+q.screen.slice(0,8)+' · 버전 '+result.version+
      (result.recovered?' · 전체 복구':' · 일반 조회')+' · 프로그램 '+count+'개';
  } catch {
    if (latest()) {
      status.textContent = applied ? '갱신 실패 · 이전 화면 유지' : '조회 실패 · 다시 시도해 주세요.';
      if (!applied) {
        $('list').replaceChildren();
        $('count').textContent = '조회 실패';
      }
    }
  }
}

function viewport(target, retry = false) {
  if (['G','R','P'].includes(mode)) return consistent(target);
  const params = new URLSearchParams(target);
  if (mode !== 'delta') {
    const path = mode === 'tiles' ? 'v2/tiles?' : 'v1/map?';
    if (mode === 'tiles') return load(path + params, data => render(data.pins));
    const same = applied && applied.bbox === target.bbox && applied.at === target.at && applied.kind === target.kind;
    const notice = $('publication');
    if (!same) {
      applied = null;
      markers.forEach(marker => marker.remove());
      markers = [];
      $('list').replaceChildren();
      $('count').textContent = '조회 중…';
      notice.hidden = true;
    }
    return load(path + params, data => {
      render(data.pins);
      applied = target;
      notice.replaceChildren();
      notice.hidden = true;
    }, () => {
      if (!same) $('count').textContent = '조회 실패';
      notice.hidden = false;
      notice.textContent = same ? '갱신 실패 · 이전 결과를 표시하고 있습니다. ' : '현재 조건을 조회하지 못했습니다. ';
      const retry = element('button','다시 시도');
      retry.id = 'retry';
      retry.onclick = refresh;
      notice.append(retry);
    });
  }
  const base = retry ? null : applied;
  if (base) {
    params.set('previous', base.bbox);
    params.set('previousAt', base.at);
    params.set('previousKind', base.kind);
    params.set('version', base.version);
  }
  return load('v2/map?' + params, patch => {
    let pins = patch.view.pins;
    if (patch.base !== null) {
      if (!base || applied !== base || patch.version !== base.version ||
          patch.base !== [base.version, base.bbox, base.at, base.kind].join('|') ||
          target.at !== base.at || target.kind !== base.kind) {
        if (retry) throw Error();
        return viewport(target, true);
      }
      const [w,s,e,n] = target.bbox.split(',').map(Number);
      const kept = base.pins.filter(p => w <= p.lon && p.lon <= e && s <= p.lat && p.lat <= n);
      pins = kept.concat(pins).sort((a,b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
      if (new Set(pins.map(p => p.id)).size !== pins.length) return viewport(target, true);
    }
    render(pins);
    applied = {...target, version:patch.version, pins};
  });
}

function refresh() {
  if (!replay || !guide) return;
  const value = $('time').value;
  if (!value) {
    invalidate();
    render([]);
    $('list').textContent = '조회할 시간을 입력하세요.';
    return;
  }
  const at = (value.length === 16 ? value + ':00' : value) + '+09:00';
  document.querySelectorAll('[data-at]').forEach(b =>
    b.setAttribute('aria-pressed', at === '2026-12-' + b.dataset.at + '+09:00'));
  document.querySelectorAll('[data-kind]').forEach(b =>
    b.setAttribute('aria-pressed', b.dataset.kind === kind));
  const bbox = map.getBounds().toArray().flat().join(',');
  viewport({bbox, at, kind});
}

function reset() {
  if (!guide) return;
  const bounds = new maplibregl.LngLatBounds();
  guide.pins.forEach(p => bounds.extend(point(p)));
  map.fitBounds(bounds, {padding: {top: 80, bottom: 48, left: 62, right: 64},
    maxZoom: 16, duration: 0});
}

function openEvent(isReplay) {
  invalidate();
  replay = isReplay;
  guide = null;
  selected = null;
  kind = 'ALL';
  $('hongdae').setAttribute('aria-pressed', !replay);
  $('euljiro').setAttribute('aria-pressed', replay);
  $('player').hidden = !replay;
  $('schedule').replaceChildren();
  render([]);
  $('list').textContent = '불러오는 중…';
  load('v1/events/' + (replay ? 'soar' : 'lcd85') + '/guide', data => {
    guide = data;
    $('title').textContent = data.title;
    $('date').textContent = (replay ? '을지로' : '홍대') + '   /   ' + data.date.replaceAll('-', '. ') + '  (한국 시간)';
    $('source').href = data.source;
    if (replay) {
      const venue = data.pins[0];
      $('schedule').append(element('h2', venue.label + ' · 전체 일정'));
      venue.programs.forEach(p => $('schedule').append(link(programText(p), p.source)));
      $('schedule').append(element('small', '공연은 다음 날 02:00에 종료됩니다.'));
    } else {
      render(data.pins);
    }
    reset();
  });
}

$('hongdae').onclick = () => openEvent(false);
$('euljiro').onclick = () => openEvent(true);
$('reset').onclick = reset;
$('time').onchange = refresh;
document.querySelectorAll('[data-at]').forEach(b => b.onclick = () => {
  $('time').value = '2026-12-' + b.dataset.at;
  refresh();
});
document.querySelectorAll('[data-kind]').forEach(b => b.onclick = () => {
  kind = b.dataset.kind;
  refresh();
});
function transferDemo() {
  replay = true;
  guide = {pins:[{lon:126.91,lat:37.54},{lon:126.93,lat:37.56}]};
  $('player').hidden = false;
  $('time').value = '2031-01-01T12:00';
  $('times').hidden = true;
  $('source').hidden = true;
  $('date').textContent = '홍대  /  합성 공연 · 2031. 01. 01.';
  $('title').textContent = '공연장 이전 실험';
  document.querySelector('.archive').remove();
  document.querySelector('nav').replaceChildren(...['G','R','P'].map((key,i)=>{
    const b=element('button',['전체 조회','버전 검사','버전 고정'][i]);
    b.setAttribute('aria-pressed',mode===key);
    b.onclick=()=>location.search='mode='+key+'&demo=transfer';
    return b;
  }));
  for (const [name,lon,lat] of [['프리즘홀',126.9175924,37.5516443],['클럽 FF',126.922326,37.5502751]]) {
    const label=element('span',name,'landmark');
    new maplibregl.Marker({element:label,anchor:'top',offset:[0,10]}).setLngLat([lon,lat]).addTo(map);
  }
  $('reset').onclick=()=>map.fitBounds([[126.91,37.54],[126.93,37.56]],{duration:0});
  $('reset').click();
}

async function venueExamples() {
  document.title = 'SCENE LIVE · 같은 좌표의 공연장';
  document.querySelector('.archive').remove();
  const response = await fetch('/venues.json');
  if (!response.ok) throw Error();
  const cases = await response.json();
  const nav = document.querySelector('nav');
  nav.replaceChildren();
  function show(entry) {
    const shared = entry.decision === 'shared';
    selected = null;
    for (const button of nav.querySelectorAll('button'))
      button.setAttribute('aria-pressed', button.textContent === entry.city);
    $('title').textContent = entry.title;
    $('date').textContent = entry.city + (shared ? ' · 한 건물, 두 공연장' : ' · 위치 확인 필요');
    $('source').textContent = '확인 근거 ↗';
    $('source').href = entry.source;
    $('publication').hidden = false;
    $('publication').textContent = entry.reason;
    $('reset').hidden = !shared;
    $('schedule').replaceChildren();
    const [lon, lat] = entry.point;
    if (shared) {
      guide = {pins:entry.pins.map(pin => ({...pin, lon, lat, address:entry.address,
        source:entry.source, description:pin.day + ' · ' + pin.show}))};
      render(guide.pins);
      reset();
    } else {
      guide = null;
      render([]);
      $('count').textContent = '개최지 확인 · 현장 좌표 보류';
      $('list').replaceChildren(...entry.pins.map(pin => {
        const row = element('article', '', 'place');
        row.append(element('small', pin.day), element('b', pin.label));
        return row;
      }));
      map.jumpTo({center:entry.point, zoom:11});
      $('schedule').append(element('h2','원본에 공통으로 적힌 주소'),element('small',entry.address));
    }
  }
  for (const entry of cases) {
    const button = element('button',entry.city);
    button.onclick = () => show(entry);
    nav.append(button);
  }
  const home = element('button','서울 지도');
  home.onclick = () => location.href = '/';
  nav.append(home);
  show(cases[0]);
}

map.on('moveend', refresh);
if (['G','R','P'].includes(mode) && new URLSearchParams(location.search).get('demo')==='transfer') transferDemo();
else if (venuesDemo) venueExamples().catch(() => $('list').textContent = '검수 자료를 불러오지 못했습니다.');
else openEvent(false);
