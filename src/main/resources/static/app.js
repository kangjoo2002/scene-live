const $ = id => document.getElementById(id);
const map = new maplibregl.Map({
  container: 'map', center: [126.92, 37.551], zoom: 15, maxZoom: 19,
  maxBounds: [[126.7, 37.4], [127.3, 37.75]], dragRotate: false,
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
  pins.forEach((pin, index) => {
    const row = element('article', '');
    const button = element('button', '', 'place');
    const info = element('span', '');
    info.append(element('b', pin.label), element('small', pin.address),
      element('small', pin.programs.map(programText).join(' · ') || '세부 시간 미확인', 'status'));
    button.append(element('span', index + 1, 'number'), info);
    const details = element('div', '', 'details');
    if (pin.alias) details.append(element('span', '다른 표기 · ' + pin.alias));
    details.append(link('장소 원문', pin.source));
    row.append(button, details);
    $('list').append(row);

    const marker = element('button', '', 'pin');
    marker.setAttribute('aria-label', pin.label);
    marker.append(element('span', index + 1), element('b', pin.label));
    markers.push(new maplibregl.Marker({element: marker, anchor: 'bottom'})
      .setLngLat(point(pin)).addTo(map));
    function select() {
      selected = pin.id;
      document.querySelectorAll('article.active, .pin.active').forEach(el => el.classList.remove('active'));
      row.classList.add('active');
      marker.classList.add('active');
    }
    if (selected === pin.id) select();
    marker.onclick = () => {
      select();
      row.scrollIntoView({block: 'nearest'});
    };
    button.onclick = () => {
      select();
      map.easeTo({center: point(pin), zoom: Math.max(map.getZoom(), 16), duration: 350});
    };
  });
}

const mode = new URLSearchParams(location.search).get('mode');
let applied;

function invalidate() {
  request?.abort();
  request = null;
  applied = null;
}

async function load(path, done) {
  request?.abort();
  const current = request = new AbortController();
  try {
    const response = await fetch('/api/' + path, {signal: current.signal});
    if (!response.ok) throw Error();
    const body = await response.json();
    if (request === current) done(body);
  } catch (error) {
    if (request === current && error.name !== 'AbortError') {
      applied = null;
      render([]);
      $('list').textContent = '조회에 실패했습니다. 다시 시도해 주세요.';
    }
  }
}

function viewport(target, retry = false) {
  const params = new URLSearchParams(target);
  if (mode !== 'delta') {
    const path = mode === 'tiles' ? 'v2/tiles?' : 'v1/map?';
    return load(path + params, data => render(data.pins));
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
map.on('moveend', refresh);
openEvent(false);
