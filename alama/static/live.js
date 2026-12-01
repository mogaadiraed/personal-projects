// Browser side of the Live drive page (core/ui.py live_link()): 1. GPS speed to Python about once a second,
// 2. the full-screen button on the video. Browsers give the GPS only on HTTPS or on this computer (localhost).
const S = window.__alamaLive || (window.__alamaLive = {watch: null});
const GPS_WHY = {1: 'location was blocked: allow it in the browser (lock icon next to the address)', 2: 'no signal', 3: 'no fix yet'};

export default function (component) {
  S.state = component.setStateValue; S.wantGps = !!component.data.gps;
  fullscreenButton();
  S.wantGps ? startGps() : stopGps();
  return () => { S.wantGps = false; stopGps(); };                 // leaving the Live page
}

// ---------------------------------------------------------------- 1. GPS speed
function startGps() {
  if (S.watch !== null || Date.now() < (S.gpsPause || 0)) return;
  if (!window.isSecureContext || !navigator.geolocation) { tell('gps', {error: 'works only on HTTPS or on this computer'}); return; }
  S.prev = null; S.fix = null;
  S.watch = navigator.geolocation.watchPosition(onFix, gpsError, {enableHighAccuracy: true, maximumAge: 0, timeout: 15000});
  S.beat = setInterval(() => {                                    // same speed: report again every 2 s
    if (S.fix && Date.now() - S.fix.at < 5000 && Date.now() - S.gpsSent > 2000) report();
  }, 1000);
}

function gpsError(e) {                                            // say why, retry in 3 s (e.g. after a tunnel)
  tell('gps', {error: GPS_WHY[e.code] || e.message});
  stopGps();
  S.gpsPause = Date.now() + 3000;
  setTimeout(() => { if (S.wantGps) startGps(); }, 3100);
}

function onFix(p) {
  const c = p.coords, t = p.timestamp;
  let kmh = (c.speed === null || isNaN(c.speed)) ? null : c.speed * 3.6;
  if (kmh === null && S.prev && t - S.prev.t >= 900) kmh = metres(S.prev, c) / ((t - S.prev.t) / 1000) * 3.6;
  if (!S.prev || t - S.prev.t >= 900) S.prev = {lat: c.latitude, lon: c.longitude, t: t};
  if (kmh === null && S.fix) kmh = S.fix.kmh;                     // between two measurements: keep the last speed
  S.fix = {kmh: kmh === null ? null : Math.round(kmh), acc: Math.round(c.accuracy), at: Date.now()};
  if (!S.gpsSent || Date.now() - S.gpsSent >= 1000) report();
}

function report() {
  S.gpsSent = Date.now();
  tell('gps', {kmh: S.fix.kmh, acc: S.fix.acc, t: S.gpsSent});
}

function tell(name, value) {                                      // only changes (each one reruns the view)
  const text = JSON.stringify(value);
  if (S['told_' + name] === text) return;
  S['told_' + name] = text;
  S.state(name, value);
}

function metres(a, c) {                                           // distance between two positions
  const r = Math.PI / 180, dLat = (c.latitude - a.lat) * r, dLon = (c.longitude - a.lon) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(c.latitude * r) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.sqrt(h));
}

function stopGps() {
  if (S.watch !== null) navigator.geolocation.clearWatch(S.watch);
  clearInterval(S.beat);
  S.watch = null;
}

// ---------------------------------------------------------------- 2. full screen
function fullscreenButton() {
  if (S.fsReady) return;
  S.fsReady = true;
  document.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-alama-fs]');
    const box = b && b.closest('.st-key-stagebox');
    if (!box) return;
    const on = document.fullscreenElement || document.webkitFullscreenElement;
    if (on || box.classList.contains('alama-full')) {             // leave full screen
      box.classList.remove('alama-full');
      if (on) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
      return;
    }
    const ask = box.requestFullscreen || box.webkitRequestFullscreen;
    const cover = () => box.classList.add('alama-full');           // no full-screen support: cover the page
    if (!ask) return cover();
    Promise.resolve(ask.call(box, {navigationUI: 'hide'}))
      .then(() => screen.orientation && screen.orientation.lock && screen.orientation.lock('landscape').catch(() => {}))
      .catch(cover);
  });
}
