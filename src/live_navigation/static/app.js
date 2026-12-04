'use strict';
const el = id => document.getElementById(id);
const map = L.map('map', {rotate: true, dragRotate: false, preventPageGestures: false}).setView([12.971, 77.602], 16);
map.attributionControl.setPrefix('Leaflet');
const routeLayer = L.layerGroup().addTo(map);
const stopLayer = L.layerGroup().addTo(map);
let activeRoute = null, marker = null, line = null, currentPosition = null;
let stops = [], following = false, headingUp = false, replayToken = 0, playing = false, pollBusy = false;
const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
});
const metres = value => value == null ? '—' : value >= 1000 ? `${(value / 1000).toFixed(2)} km` : `${Math.round(value)} m`;
function notice(message) { el('notice').textContent = message; }
async function api(path, data) {
  const response = await fetch(path, data === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || 'Request failed.');
  return value;
}
function resetStops() {
  stops = []; stopLayer.clearLayers(); el('stops').textContent = '0 stops selected';
}
function stopReplay() {
  replayToken++; playing = false;
  el('replay').textContent = 'Play replay';
}
function drawRoute(route) {
  routeLayer.clearLayers(); line = null; activeRoute = route;
  el('replay').disabled = !route || route.source !== 'Synthetic demo';
  el('source').textContent = route ? route.source : 'Local session';
  if (!route) return;
  line = L.polyline(route.geometry.map(p => [p[1], p[0]]), {color: '#196453', weight: 5}).addTo(routeLayer);
  for (const maneuver of route.maneuvers) {
    const label = document.createElement('span');
    label.textContent = `${maneuver.type} ${maneuver.modifier} · ${maneuver.name}`;
    L.circleMarker([maneuver.location[1], maneuver.location[0]], {
      radius: 5, color: '#fff', weight: 2, fillColor: '#196453', fillOpacity: 1
    }).bindTooltip(label).addTo(routeLayer);
  }
  map.fitBounds(line.getBounds(), {padding: [45, 45]});
}
function render(snapshot) {
  const route = snapshot.route;
  if ((route && route.route_id) !== (activeRoute && activeRoute.route_id)) {
    stopReplay(); drawRoute(route);
  }
  const pos = snapshot.position, nav = snapshot.navigation;
  currentPosition = pos;
  map.setBearing(headingUp && pos ? -pos.yaw : 0);
  el('compass-needle').style.transform = `rotate(${map.getBearing()}deg)`;
  if (pos) {
    const screenHeading = (pos.yaw + map.getBearing()) % 360;
    const icon = L.divIcon({className: '', html: `<span class="position-arrow" style="transform:rotate(${screenHeading}deg)">▲</span>`, iconSize: [24, 24], iconAnchor: [12, 12]});
    if (!marker) marker = L.marker([pos.lat, pos.lon], {icon, zIndexOffset: 1000}).addTo(map);
    else marker.setLatLng([pos.lat, pos.lon]).setIcon(icon);
    if (following) map.panTo([pos.lat, pos.lon], {animate: false});
    el('position').textContent = `${pos.lat.toFixed(5)}, ${pos.lon.toFixed(5)}`;
    el('heading').textContent = `${pos.yaw.toFixed(0)}°`;
  }
  el('status').textContent = ({idle: 'Idle', waiting: 'Waiting for position', success: 'On route', off_route: 'Off route', arrived: 'Arrived'})[nav.status] || nav.status;
  el('turn').textContent = nav.status === 'arrived' ? 'Destination reached' : nav.turn_type ? `${nav.turn_type} · ${metres(nav.turn_m)}` : '—';
  el('remaining').textContent = metres(nav.destination_m);
}
async function refresh() {
  if (pollBusy) return;
  pollBusy = true;
  try { render(await api('/state')); }
  catch (error) { notice(`Connection issue: ${error.message}`); }
  finally { pollBusy = false; }
}
function action(id, callback) {
  el(id).addEventListener('click', async () => {
    el(id).disabled = true;
    try { await callback(); }
    catch (error) { notice(error.message); }
    finally { el(id).disabled = id === 'replay' && (!activeRoute || activeRoute.source !== 'Synthetic demo'); }
  });
}
map.on('click', event => {
  const {lat, lng} = event.latlng;
  stops.push([lng, lat]);
  L.circleMarker([lat, lng], {radius: 6, color: '#b46c29'}).addTo(stopLayer).bindTooltip(`Stop ${stops.length}`);
  el('stops').textContent = `${stops.length} stops selected`;
});
action('demo', async () => {
  stopReplay(); await api('/demo', {}); resetStops(); await refresh();
  notice('Demo loaded. Play replay to follow the synthetic route.');
});
action('replay', async () => {
  if (playing) { stopReplay(); notice('Replay paused.'); return; }
  const route = activeRoute, token = ++replayToken;
  playing = true; el('replay').textContent = 'Pause replay';
  // Release the button while this loop is running so it can pause playback.
  el('replay').disabled = false;
  notice('Replaying synthetic positions…');
  try {
    for (let i = 0; i < route.geometry.length; i++) {
      if (token !== replayToken) return;
      const [lon, lat] = route.geometry[i];
      await api('/position', {route_id: route.route_id, position: [lon, lat]});
      await refresh();
      await new Promise(resolve => setTimeout(resolve, 180));
    }
    if (token === replayToken) { stopReplay(); notice('Replay complete. Destination reached.'); }
  } finally { if (token === replayToken) stopReplay(); }
});
action('plan', async () => {
  const waypoints = currentPosition ? [[currentPosition.lon, currentPosition.lat], ...stops] : [...stops];
  if (waypoints.length < 2) throw new Error('Select a destination with a position available, or select at least two stops.');
  stopReplay(); notice('Requesting route…');
  await api('/route', {waypoints}); resetStops(); await refresh(); notice('Route ready. Send GNSS updates to track progress.');
});
action('reset-stops', async () => { resetStops(); notice('Selected stops cleared.'); });
action('clear', async () => { stopReplay(); await api('/clear_route', {}); resetStops(); await refresh(); notice('Route cleared.'); });
action('fit', async () => { if (line) map.fitBounds(line.getBounds(), {padding: [45, 45]}); });
action('follow', async () => {
  following = !following; el('follow').textContent = `Follow: ${following ? 'ON' : 'OFF'}`;
  el('follow').setAttribute('aria-pressed', String(following)); await refresh();
});
action('heading-up', async () => {
  headingUp = !headingUp;
  el('heading-up').setAttribute('aria-pressed', String(headingUp));
  await refresh();
});
el('tiles').addEventListener('change', event => {
  if (event.target.checked) tiles.addTo(map); else map.removeLayer(tiles);
  el('map-mode').textContent = event.target.checked ? 'OpenStreetMap tiles' : 'Offline canvas · no street tiles';
});
tiles.on('tileerror', () => notice('Some map tiles could not load. Offline route display is still available.'));
refresh(); setInterval(refresh, 500);
