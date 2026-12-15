const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const WD = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
const nf = new Intl.NumberFormat("en-US");
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const dname = g => NAMES[g] || g;
const icon = g => ICONS[g] || ICONS.Beer;
const pd = s => { const [y,m,d] = s.slice(0,10).split("-").map(Number); return new Date(Date.UTC(y, m-1, d)); };
const fmtDate = (s, opt) => pd(s).toLocaleDateString("en-GB", Object.assign({timeZone:"UTC", day:"numeric", month:"short"}, opt||{}));
const fmtDay = s => fmtDate(s, {weekday:"short"});
const range = (a, b) => a === b ? fmtDate(a) : `${fmtDate(a)} – ${fmtDate(b)}`;
const plural = (n, w) => `${nf.format(n)} ${w}${n === 1 ? "" : "s"}`;

/* ── tooltip ─────────────────────────────────────────────── */
const tip = $("tip");
function showTip(e, html) {
  tip.innerHTML = html; tip.style.display = "block";
  const r = tip.getBoundingClientRect();
  let x = e.clientX + 14, y = e.clientY - r.height - 10;
  if (x + r.width > innerWidth - 8) x = e.clientX - r.width - 14;
  if (y < 8) y = e.clientY + 16;
  tip.style.left = x + "px"; tip.style.top = y + "px";
}
const hideTip = () => tip.style.display = "none";
function bindTip(el, html) {
  el.addEventListener("mousemove", e => showTip(e, html));
  el.addEventListener("mouseleave", hideTip);
}

function hbars(el, rows) {   // rows: [label, value, iconHtml?]
  const max = Math.max(...rows.map(r => r[1]));
  el.innerHTML = rows.map(r => `<div class="mix-row">${r[2] || "<span></span>"}<span>${esc(r[0])}</span>
     <div><div class="bar" style="width:${(100 * r[1] / max).toFixed(1)}%"></div></div>
     <span class="num">${nf.format(r[1])}${r[3] ? ` · ${r[3]}` : ""}</span></div>`).join("");
}

/* ── charts ──────────────────────────────────────────────── */
const NS = "http://www.w3.org/2000/svg";
const svgEl = (tag, attrs, parent) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); parent && parent.appendChild(e); return e; };
function niceMax(v) { if (v <= 5) return 5; const p = Math.pow(10, Math.floor(Math.log10(v))); for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p; }

function barChart(el, labels, values, tipFn, opts = {}) {
  const W = el.clientWidth || 500, H = opts.h || 200, L0 = 34, B = 22, T = 8;
  const svg = svgEl("svg", { width: "100%", height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.label || "" });
  const max = niceMax(Math.max(...values, 1));
  const ih = H - B - T, iw = W - L0 - 4;
  for (let i = 0; i <= 4; i++) {
    const y = T + ih - ih * i / 4;
    svgEl("line", { x1: L0, x2: W - 4, y1: y, y2: y, stroke: "var(--grid)", "stroke-width": 1 }, svg);
    const t = svgEl("text", { x: L0 - 6, y: y + 4, "text-anchor": "end" }, svg); t.textContent = nf.format(Math.round(max * i / 4));
  }
  const slot = iw / values.length, bw = Math.max(2, slot - 2);
  values.forEach((v, i) => {
    const x = L0 + i * slot + 1, h = ih * v / max, y = T + ih - h;
    if (v > 0) {
      const r = Math.min(4, bw / 2, h);
      svgEl("path", { d: `M${x},${T+ih} V${y+r} Q${x},${y} ${x+r},${y} H${x+bw-r} Q${x+bw},${y} ${x+bw},${y+r} V${T+ih} Z`,
                      fill: opts.colorFn ? opts.colorFn(i) : "var(--accent)" }, svg);
    }
    if (!opts.every || i % opts.every === 0) {
      const t = svgEl("text", { x: x + bw / 2, y: H - 6, "text-anchor": "middle" }, svg); t.textContent = labels[i];
    }
    const hit = svgEl("rect", { class: "hit", x: L0 + i * slot, y: T, width: slot, height: ih }, svg);
    bindTip(hit, tipFn(i, v));
  });
  el.innerHTML = ""; el.appendChild(svg);
}

/* ── map with chronological replay ───────────────────────── */
function setupMap(points, opts = {}) {
  const label = opts.label || "▶ Replay";
  if (!window.L) {
    $("map").innerHTML = '<p class="muted" style="padding:20px">The map needs an internet connection (Leaflet and map tiles).</p>';
    document.querySelector(".map-ctrl").style.display = "none";
    return null;
  }
  const map = L.map("map", { worldCopyJump: !DATA.basemap, zoomSnap: 0.25 });
  if (DATA.basemap) {
    vectorBasemap(map, DATA.basemap);
  } else {
    const dark = L.layerGroup([
      L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
        attribution: "Esri, HERE, Garmin, &copy; OpenStreetMap contributors", maxZoom: 16 }),
      L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", { maxZoom: 16 })]);
    const sat = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Esri World Imagery", maxZoom: 19 });
    (opts.satellite ? sat : dark).addTo(map);
    L.control.layers({ "Dark": dark, "Satellite": sat }, null, { position: "topright" }).addTo(map);
  }
  L.control.scale({ imperial: false, position: "topleft" }).addTo(map);

  const iconCache = {};
  const size = opts.iconSize || 11;
  const leafIcon = g => iconCache[g] ||= L.icon({ iconUrl: icon(g), iconSize: [size, size * 2], iconAnchor: [size / 2, size * 2], popupAnchor: [0, -size * 1.8] });
  const markers = points.map(p => p && L.marker([p.la, p.lo], { icon: leafIcon(p.g), keyboard: false })
    .bindPopup(`<b>${esc(dname(p.g))}</b><br>${esc(p.t)}<br><span class="muted">${esc(p.a || p.c || "")}</span>`));
  const layer = L.layerGroup().addTo(map);
  const valid = points.map((p, i) => p ? i : -1).filter(i => i >= 0);
  const boundsOf = idx => L.latLngBounds(idx.map(i => [points[i].la, points[i].lo]));
  const bounds = boundsOf(valid);
  const maxZoom = opts.maxZoom || 16;
  let timer = null;

  function stop() {
    if (timer) clearInterval(timer); timer = null;
    $("replay").textContent = label;
  }
  function showAll() {
    stop(); $("replay-date").style.display = "none";
    layer.clearLayers(); valid.forEach(i => layer.addLayer(markers[i]));
    if (bounds.isValid()) map.fitBounds(bounds.pad(0.08), { maxZoom });
    document.querySelectorAll(".trip.active").forEach(t => t.classList.remove("active"));
  }
  function replay(indices) {
    indices = indices.filter(i => points[i]);
    stop(); layer.clearLayers();
    const fit = boundsOf(indices);
    if (fit.isValid()) map.fitBounds(fit.pad(0.1), { maxZoom });
    const step = Math.max(15, Math.min(120, (opts.duration || 15000) / indices.length));
    let k = 0;
    $("replay").textContent = "■ Stop";
    $("replay-date").style.display = "inline-block";
    timer = setInterval(() => {
      if (k >= indices.length) return stop();   // keep the last date visible
      const i = indices[k++];
      layer.addLayer(markers[i]);
      $("replay-date").textContent = `${fmtDate(points[i].t, {year:"numeric"})} · ${k} / ${indices.length}`;
    }, step);
  }
  $("replay").textContent = label;
  $("replay").onclick = () => timer ? stop() : replay(valid);
  $("showall").onclick = showAll;
  showAll();
  return { map, replay, showAll, valid };
}

/* embedded Natural Earth basemap for pages that must work offline */
function vectorBasemap(map, B) {
  map.getContainer().classList.add("offline-map");
  map.setMaxZoom(18);
  map.attributionControl.addAttribution(B.attribution);
  const r = L.canvas({ padding: 0.5 });
  const add = (gj, style) => gj && gj.length && L.geoJSON(gj, { renderer: r, style, interactive: false }).addTo(map);
  add(B.land,   { color: "#4a4a55", weight: 0.8, fillColor: "#26262c", fillOpacity: 1 });
  add(B.urban,  { stroke: false, fillColor: "#33333b", fillOpacity: 1 });
  add(B.lakes,  { color: "#22364a", weight: 0.6, fillColor: "#152230", fillOpacity: 1 });
  add(B.rivers, { color: "#22364a", weight: 1.2 });
  add(B.roads,  { color: "#55555f", weight: 1 });

  // place names appear as you zoom in; small places only close up
  const minZoom = rank => rank <= 1 ? 3 : rank <= 3 ? 5 : rank <= 5 ? 7 : rank <= 7 ? 9 : rank <= 9 ? 11 : 15;
  map.createPane("labels").style.zIndex = 450;
  map.getPane("labels").style.pointerEvents = "none";
  const labels = B.places.map(([name, lat, lon, rank]) => ({
    z: minZoom(rank),
    m: L.marker([lat, lon], { pane: "labels", interactive: false, keyboard: false,
      icon: L.divIcon({ className: "place-label" + (rank <= 3 ? " major" : rank >= 10 ? " spot" : ""), html: `<span>${esc(name)}</span>`, iconSize: [0, 0] }) }),
  }));
  const group = L.layerGroup().addTo(map);
  // labels come sorted by importance; skip any that would overlap one already shown
  const update = () => {
    const z = map.getZoom(), size = map.getSize(), placed = [];
    group.clearLayers();
    labels.forEach((l, i) => {
      if (l.z > z) return;
      const p = map.latLngToContainerPoint(l.m.getLatLng());
      if (p.x < -100 || p.y < -20 || p.x > size.x + 100 || p.y > size.y + 20) return;
      const w = B.places[i][0].length * 6.4 + 8, h = 16;
      const y = B.places[i][3] >= 10 ? p.y + 6 + h / 2 : p.y;   // spot labels sit below the point
      const box = [p.x - w / 2, y - h / 2, p.x + w / 2, y + h / 2];
      if (placed.some(o => box[0] < o[2] && box[2] > o[0] && box[1] < o[3] && box[3] > o[1])) return;
      placed.push(box); group.addLayer(l.m);
    });
  };
  map.on("moveend", update);
  map.whenReady(update);
}

/* a clickable list (trips, visits) that replays its entries on the map */
function bindReplayList(M, items) {
  document.querySelectorAll(".trip[data-n]").forEach(el => el.onclick = () => {
    if (!M) return;
    document.querySelectorAll(".trip.active").forEach(t => t.classList.remove("active"));
    el.classList.add("active");
    M.replay(items[+el.dataset.n].idx);
    $("map").scrollIntoView({ behavior: "smooth", block: "center" });
  });
}

const rangeY = (a, b) => a === b ? fmtDate(a, {year:"numeric"})
  : a.slice(0, 4) === b.slice(0, 4) ? `${fmtDate(a)} – ${fmtDate(b, {year:"numeric"})}`
  : `${fmtDate(a, {year:"numeric"})} – ${fmtDate(b, {year:"numeric"})}`;
