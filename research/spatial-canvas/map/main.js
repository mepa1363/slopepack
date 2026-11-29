import * as ml from 'maplibre-gl';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { Geoman } from '@geoman-io/maplibre-geoman-free';
import { GeoEditor } from 'maplibre-gl-geo-editor';
import 'maplibre-gl/dist/maplibre-gl.css';
import '@geoman-io/maplibre-geoman-free/dist/maplibre-geoman.css';
import 'maplibre-gl-geo-editor/style.css';
import { base, History, makeObject, house, validateObject } from '../editor/engine.js';
import { origin, toWorld, toGeo, polygon, proposal, provider } from './frame.js';
import { spatialScene, customLayer, splitRenderer } from './scene.js';

const $ = (id) => document.getElementById(id);
const announce = (message) => {
  $('status').textContent = message;
};
const embedded = window.parent !== window;
const post = (msg) => parent.postMessage(msg, location.origin);
const key = 'spatial-map-v2-local-history';
let site = base(),
  history = new History(site),
  stored = embedded ? null : localStorage.getItem(key);
if (stored)
  try {
    history = History.load(site, JSON.parse(stored));
  } catch {
    announce('Saved fixture is stale.');
  }
let objects = history.state.objects,
  selectedId = null,
  geoman,
  editor,
  draft = null,
  points = [],
  split = false,
  ready = false,
  requestId = null;
let parentRevision = null,
  draftRevision = null,
  draftCamera = null,
  sightLines = null,
  surfaceChoice = null;
const params = new URLSearchParams(location.search);
ml.setWorkerUrl(workerUrl);
let pointerSamples = [],
  inputToFrame = [],
  lastPointer = null,
  snapEvents = [],
  snapCount = 0;
const feature = (geometry, properties = {}) => ({ type: 'Feature', properties, geometry });
const collection = (features) => ({ type: 'FeatureCollection', features });
const footprint = feature(
  polygon([
    [-12, -10],
    [12, -10],
    [12, 10],
    [-12, 10],
  ]),
);
const styleGateway = new URL(import.meta.env.BASE_URL, location.origin).href;
const siteOnly = {
  version: 8,
  sources: {},
  layers: [{ id: 'paper', type: 'background', paint: { 'background-color': '#eef1ea' } }],
};
let style = siteOnly,
  contextAvailable = false,
  districtLabels = [];
if (!params.has('offline')) {
  try {
    const response = await fetch(provider.style(styleGateway));
    if (!response.ok) throw Error('Context unavailable');
    const candidate = await response.json();
    const districts = await fetch(new URL('districts.geojson', styleGateway));
    if (!districts.ok) throw Error('Districts unavailable');
    candidate.sources.districts.data = await districts.json();
    districtLabels = candidate.sources.districts.data.features
      .filter((f) =>
        [
          'SUNNYSIDE',
          'EAU CLAIRE',
          'DOWNTOWN COMMERCIAL CORE',
          'BELTLINE',
          'DOWNTOWN EAST VILLAGE',
          'CRESCENT HEIGHTS',
        ].includes(f.properties.name),
      )
      .map((f) => {
        const points = f.geometry.coordinates[0][0];
        const box = points.reduce(
          ([w, s, e, n], [x, y]) => [Math.min(w, x), Math.min(s, y), Math.max(e, x), Math.max(n, y)],
          [180, 90, -180, -90],
        );
        const element = document.createElement('span');
        element.className = 'context-card';
        element.textContent = f.properties.name.toLowerCase();
        return new ml.Marker({ element }).setLngLat([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]);
      });
    style = candidate;
    contextAvailable = true;
  } catch {
    announce('Context unavailable. Using the local site.');
  }
}
const map = new ml.Map({
  container: 'map',
  center: origin,
  zoom: 20.1,
  style,
  attributionControl: { compact: false },
  canvasContextAttributes: { antialias: true },
  pitch: 0,
  maxPitch: 65,
});
const spatial = spatialScene(),
  layer = customLayer(spatial.scene),
  preview = splitRenderer(spatial.scene, $('preview'));
const marker = new ml.Marker({ color: '#365c4f' }).setLngLat(origin);
function stateText() {
  return `${contextAvailable ? 'Offline Calgary districts' : 'Site only · context unavailable'} · ${site.site} fixture · ${objects.length} proposed · synthetic vertical datum`;
}
function updateViews() {
  spatial.update(site, objects, selectedId);
  const features = objects.map((o) => {
    if (o.kind === 'path')
      return feature(
        { type: 'LineString', coordinates: o.points.map(toGeo) },
        { id: o.id, kind: o.kind },
      );
    if (['deck', 'area'].includes(o.kind)) return feature(polygon(o.points), { id: o.id, kind: o.kind });
    return feature({ type: 'Point', coordinates: toGeo(o.points[0]) }, { id: o.id, kind: o.kind });
  });
  map.getSource('accepted')?.setData(collection(features));
  layer.active = !split;
  // A plan footprint at map zero is meaningful only in the plan comparison.
  for (const id of ['parcel-fill', 'parcel-edge', 'accepted-fill', 'accepted-line'])
    if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', split ? 'visible' : 'none');
  map.triggerRepaint();
  preview.render();
  $('undo').disabled = embedded || !history.cursor;
  $('redo').disabled = embedded || history.cursor === history.log.length;
}
function cameraKey() {
  return JSON.stringify([
    map.getCenter().toArray(),
    map.getZoom(),
    map.getPitch(),
    map.getBearing(),
    split,
  ]);
}
function polygonEdgeLengths(p) {
  return p.map((a, i) => {
    const b = p[(i + 1) % p.length];
    return Math.hypot(b[0] - a[0], b[1] - a[1]);
  });
}
function selectDraft(f, options = {}) {
  if (['MultiPolygon', 'MultiLineString'].includes(f?.geometry?.type)) {
    if (f.geometry.coordinates.length !== 1) {
      void discard().then(() => announce('One connected footprint is required.'));
      return;
    }
    f = { ...f, geometry: { type: f.geometry.type.slice(5), coordinates: f.geometry.coordinates[0] } };
  }
  if (!['LineString', 'Polygon'].includes(f?.geometry?.type)) return;
  if (!draft) draftRevision = parentRevision;
  draft = f;
  draftCamera = cameraKey();
  surfaceChoice = options.surfaceChoice ?? null;
  requestId = crypto.randomUUID();
  spatial.preview([], null, site.slope);
  $('refine').hidden = $('surfaceResolution').hidden = true;
  map.setLayoutProperty('draft-edge', 'visibility', 'visible');
  map.getSource('draft')?.setData(collection([f]));
  try {
    points = proposal(f.geometry, $('kind').value);
    // Geoman can only snap to features in its own editable store. Canonical
    // boundaries and accepted objects stay read-only and supply explicit targets.
    snapCount = 0;
    if ($('snap').checked && !options.precise) {
      const targets = [
        ...house,
        [-12, -10],
        [12, -10],
        [12, 10],
        [-12, 10],
        ...objects.flatMap((o) => o.points),
      ];
      points = points.map((p) => {
        let best = null,
          distance = 0.08;
        for (const target of targets) {
          const d = Math.hypot(p[0] - target[0], p[1] - target[1]);
          if (d <= distance) {
            distance = d;
            best = target;
          }
        }
        if (best) {
          snapCount++;
          return [...best];
        }
        return p;
      });
    }
    const canvas = map.getCanvas();
    sightLines = {
      screen: points.map((p) => map.project(toGeo(p))),
      matrix: layer.lastMatrix?.slice(),
      w: canvas.clientWidth,
      h: canvas.clientHeight,
    };
    const needsResolution = !split && map.getPitch() > 0 && !surfaceChoice;
    if (!needsResolution)
      validateObject(site, makeObject(site, $('kind').value, points, 'map footprint'));
    $('surfaceResolution').hidden = !needsResolution;
    $('attach').disabled = needsResolution;
    $('rotate').disabled = needsResolution;
    if (points.length === 4 && $('kind').value === 'deck' && !needsResolution) {
      $('refine').hidden = false;
      const lengths = polygonEdgeLengths(points);
      $('length').value = lengths[0].toFixed(3);
      $('width').value = lengths[1].toFixed(3);
    }
    if (surfaceChoice === 'mesh') {
      map.setLayoutProperty('draft-edge', 'visibility', 'none');
      spatial.preview(points, $('kind').value, site.slope);
      map.triggerRepaint();
    }
    announce(
      `Unanchored footprint · ${points.length} vertices · ${snapCount} snapped. ${map.getPitch() > 0 ? 'Pitched map uses the horizontal plane. ' : ''}Review its ground attachment.`,
    );
  } catch (e) {
    $('attach').disabled = true;
    $('rotate').disabled = true;
    announce(e.message);
  }
}
async function discard() {
  $('refine').hidden = $('surfaceResolution').hidden = true;
  spatial.preview([], null, site.slope);
  if (editor) await editor.disableAllModes();
  if (geoman) await geoman.features.deleteAll();
  draft = null;
  draftRevision = null;
  points = [];
  requestId = null;
  pointerSamples = [];
  lastPointer = null;
  map.getSource('draft')?.setData(collection([]));
  $('attach').disabled = $('rotate').disabled = true;
  announce(stateText());
}
function standaloneCommit() {
  const type = $('kind').value;
  const obj = makeObject(
    site,
    type,
    points,
    'reviewed map footprint · ' + (surfaceChoice ?? 'horizontal plan'),
  );
  const commands = [];
  if (pointerSamples.length) {
    const stroke = {
      id: crypto.randomUUID(),
      baselineId: site.id,
      frame: 'WGS84 / screen',
      samples: structuredClone(pointerSamples),
      interpretation: 'unanchored geographic input',
      source: 'map',
    };
    commands.push({ type: 'AddStroke', value: stroke });
    obj.footprintStrokeId = stroke.id;
  }
  history.commit([...commands, { type: 'CreateObject', value: obj }], 'map-user');
  objects = history.state.objects;
  selectedId = obj.id;
  localStorage.setItem(key, JSON.stringify(history.json()));
  updateViews();
}
$('attach').onclick = async () => {
  if (!draft || $('attach').disabled) return;
  try {
    if (embedded) {
      post({
        kind: 'slopepack-footprint',
        geometryType: $('kind').value,
        coordinates: points,
        rawSamples: pointerSamples,
        planSource: surfaceChoice ?? 'horizontal plan',
        origin,
        crs: 'local-ENU',
        requestId,
        siteId: site.site,
        revision: draftRevision,
      });
      await discard();
      announce('Review attachment in the site editor.');
    } else {
      standaloneCommit();
      await discard();
    }
  } catch (e) {
    announce(e.message);
  }
};
$('clear').onclick = discard;
$('snap').onchange = () => {
  editor?.setSnapping($('snap').checked);
  if (draft) selectDraft(draft);
};
$('kind').onchange = () => {
  if (draft) selectDraft(draft);
  $('draw').textContent = $('kind').value === 'path' ? 'Draw path' : 'Draw footprint';
};
$('draw').onclick = async () => {
  if (!editor) return;
  await discard();
  editor.enableDrawMode($('kind').value === 'path' ? 'line' : 'freehand');
  announce(
    $('kind').value === 'path'
      ? 'Click vertices. Double-click to finish the path.'
      : 'Drag an outline on the map. Its surface will be reviewed separately.',
  );
};
async function replaceDraft(updated, options = {}) {
  const f = feature(
    $('kind').value === 'path'
      ? { type: 'LineString', coordinates: updated.map(toGeo) }
      : polygon(updated),
  );
  await editor.disableAllModes();
  await geoman.features.deleteAll();
  // A metric overlay is drawn directly on the ground; geographic editors would
  // draw a second, flat copy. Later numeric edits still use the same polygon.
  if (options.surfaceChoice !== 'mesh') await geoman.features.importGeoJsonFeature(f);
  selectDraft(f, options);
}
$('rotate').onclick = async () => {
  if (!draft || !points.length) return;
  const c = points.reduce(([x, y], p) => [x + p[0] / points.length, y + p[1] / points.length], [0, 0]);
  const a = Math.PI / 12;
  const updated = points.map(([x, y]) => [
    c[0] + (x - c[0]) * Math.cos(a) - (y - c[1]) * Math.sin(a),
    c[1] + (x - c[0]) * Math.sin(a) + (y - c[1]) * Math.cos(a),
  ]);
  await replaceDraft(updated, { surfaceChoice });
};
$('size').onclick = async () => {
  if (points.length !== 4) return;
  const length = $('length').valueAsNumber,
    width = $('width').valueAsNumber;
  if (![length, width].every((v) => Number.isFinite(v) && v > 0 && v <= 35)) {
    announce('Enter lengths between 0 and 35 m.');
    return;
  }
  const [a, b, , d] = points,
    edge = [b[0] - a[0], b[1] - a[1]];
  const len = Math.hypot(...edge);
  if (len < 0.001) return;
  const sign = Math.sign(edge[0] * (d[1] - a[1]) - edge[1] * (d[0] - a[0])) || 1;
  const ex = edge[0] / len,
    ey = edge[1] / len;
  const p = (along, across) => [
    a[0] + along * ex - across * ey * sign,
    a[1] + along * ey + across * ex * sign,
  ];
  await replaceDraft([a, p(length, 0), p(length, width), p(0, width)], { surfaceChoice, precise: true });
};
$('plan').onclick = () => {
  if (draft) selectDraft(draft, { surfaceChoice: 'horizontal plan' });
};
$('mesh').onclick = async () => {
  if (!draft || draftCamera !== cameraKey()) {
    announce('View changed. Redraw to resolve the original line of sight.');
    return;
  }
  const { screen, matrix, w, h } = sightLines,
    ground = [];
  const pick = (p) => layer.pick(p, w, h, matrix);
  for (let i = 0; i < screen.length; i++) {
    const a = screen[i],
      b = screen[(i + 1) % screen.length],
      hit = pick(a);
    if (hit?.surface !== 'terrain') {
      announce('A vertex hits the house or empty space. Redraw in the native view.');
      return;
    }
    ground.push(hit.enu.slice(0, 2));
    if (i === screen.length - 1 && $('kind').value === 'path') break;
    const steps = Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 3);
    for (let j = 1; j < steps; j++) {
      if (
        pick({ x: a.x + ((b.x - a.x) * j) / steps, y: a.y + ((b.y - a.y) * j) / steps })?.surface !==
        'terrain'
      ) {
        announce('Part of this mark is occluded. Redraw on visible ground.');
        return;
      }
    }
  }
  await replaceDraft(ground, { surfaceChoice: 'mesh', precise: true });
};
$('tap').onclick = async () => {
  if (!editor) return;
  await discard();
  editor.enableDrawMode($('kind').value === 'path' ? 'line' : 'polygon');
  announce(
    'Tap each corner. Tap the first corner to close a footprint, or the last vertex to finish a path.',
  );
};
for (const action of ['undo', 'redo'])
  $(action).onclick = () => {
    if (embedded) return;
    history[action]();
    objects = history.state.objects;
    localStorage.setItem(key, JSON.stringify(history.json()));
    updateViews();
    announce(stateText());
  };
$('mode').onclick = () => {
  split = !split;
  $('preview').hidden = !split;
  $('mode').textContent = split ? 'Integrated view' : 'Split view';
  map.resize();
  updateViews();
};
$('site').onclick = () => {
  map.jumpTo({ center: origin, zoom: 20.1, pitch: 0, bearing: 0 });
  marker.remove();
};
$('district').onclick = () => {
  map.jumpTo({ center: origin, zoom: 13.4, pitch: 0, bearing: 0 });
  marker.addTo(map);
};
$('pitch').onclick = () => {
  const pitched = map.getPitch() === 0;
  map.jumpTo({ pitch: pitched ? 50 : 0, bearing: pitched ? 25 : 0 });
  $('pitch').textContent = pitched ? 'Top view' : 'Pitch 50°';
};
if (embedded) {
  $('undo').hidden = $('redo').hidden = true;
  $('attach').textContent = 'Send footprint';
}
window.addEventListener('message', (e) => {
  if (
    !embedded ||
    e.origin !== location.origin ||
    e.source !== parent ||
    e.data?.kind !== 'slopepack-revision'
  )
    return;
  const m = e.data;
  if (!Array.isArray(m.objects) || !['flat', 'moderate', 'steep'].includes(m.siteId)) return;
  const next = base(m.siteId);
  if (next.id !== site.id || parentRevision !== m.revision) void discard();
  parentRevision = m.revision;
  site = next;
  objects = m.objects.filter(
    (o) =>
      Array.isArray(o.points) &&
      o.points.length &&
      o.points.every((p) => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite)),
  );
  selectedId = m.selectedId ?? null;
  updateViews();
  if (!draft) announce(stateText());
});
map.on('load', async () => {
  function geoSource(id, features) {
    map.addSource(id, { type: 'geojson', data: collection(features), maxzoom: 22, tolerance: 0 });
  }
  function drawLayer(id, source, type, paint, filter) {
    map.addLayer({ id, source, type, paint, ...(filter ? { filter } : {}) });
  }
  geoSource('parcel', [footprint, feature(polygon(house), { house: true })]);
  drawLayer('parcel-fill', 'parcel', 'fill', {
    'fill-color': ['case', ['has', 'house'], '#d3c6ac', '#b9cda6'],
  });
  drawLayer('parcel-edge', 'parcel', 'line', { 'line-color': '#4a6651', 'line-width': 2 });
  geoSource('accepted', []);
  drawLayer(
    'accepted-fill',
    'accepted',
    'fill',
    { 'fill-color': ['match', ['get', 'kind'], 'deck', '#b38259', '#668c65'] },
    ['==', ['geometry-type'], 'Polygon'],
  );
  drawLayer('accepted-line', 'accepted', 'line', { 'line-color': '#6f634d', 'line-width': 2 });
  geoSource('draft', []);
  map.addLayer(layer);
  drawLayer('draft-edge', 'draft', 'line', {
    'line-color': '#d35328',
    'line-width': 3,
    'line-dasharray': [2, 1],
  });
  geoman = new Geoman(map, { settings: { controlsUiEnabledByDefault: false } });
  await geoman.waitForGeomanLoaded();
  editor = new GeoEditor({
    position: 'top-left',
    collapsed: true,
    columns: 2,
    drawModes: ['freehand', 'line', 'polygon'],
    editModes: ['change', 'rotate'],
    helperModes: ['snapping'],
    fileModes: [],
    snappingEnabled: true,
    snapEventsEnabled: true,
    onSnap: (s) => snapEvents.push({ kind: s.target.kind, coordinate: s.coordinate }),
    enableHistory: false,
    fitBoundsOnLoad: false,
    showFeatureProperties: false,
    onFeatureCreate: selectDraft,
    onFeatureEdit: selectDraft,
  });
  editor.setGeoman(geoman);
  map.addControl(editor, 'top-left');
  const canvas = map.getCanvas();
  function capture(e) {
    if (!editor.getState().activeDrawMode || pointerSamples.length >= 16000) return;
    if (e.type === 'pointermove' && !e.buttons) return;
    const r = canvas.getBoundingClientRect(),
      screen = [e.clientX - r.left, e.clientY - r.top];
    const ll = map.unproject(screen);
    pointerSamples.push({
      screen,
      time: e.timeStamp,
      pressure: e.pressure,
      lngLat: [ll.lng, ll.lat],
      hit: null,
    });
    lastPointer = e.timeStamp;
  }
  for (const event of ['pointerdown', 'pointermove', 'pointerup'])
    map.getCanvasContainer().addEventListener(event, capture, { capture: true });
  map.on('render', () => {
    if (lastPointer !== null) {
      inputToFrame.push(performance.now() - lastPointer);
      lastPointer = null;
    }
  });
  map.on('click', (e) => {
    if (editor.getState().activeDrawMode || editor.getState().activeEditMode) return;
    const picked = layer.pick(e.point, canvas.clientWidth, canvas.clientHeight, undefined, true);
    const id = split
      ? map.queryRenderedFeatures(e.point, { layers: ['accepted-fill', 'accepted-line'] })[0]?.properties
          ?.id
      : picked?.id;
    if (id) {
      selectedId = id;
      if (embedded) post({ kind: 'slopepack-selection', id: selectedId });
      updateViews();
      return;
    }
    if (picked)
      announce(
        `${picked.surface} · ${picked.enu.map((v) => v.toFixed(2)).join(' / ')} m (east / north / up, synthetic)`,
      );
  });
  map.on('zoomend', () => {
    if (map.getZoom() > 17) marker.remove();
    else marker.addTo(map);
    for (const label of districtLabels) {
      if (map.getZoom() <= 15) label.addTo(map);
      else label.remove();
    }
  });
  new ResizeObserver(() => {
    map.resize();
    preview.render();
  }).observe($('map'));
  updateViews();
  announce(stateText());
  requestAnimationFrame(() => {
    ready = true;
    if (embedded) post({ kind: 'slopepack-map-ready' });
  });
});
window.mapStudy = {
  map,
  get editor() {
    return editor;
  },
  layer,
  provider,
  origin,
  toGeo,
  toWorld,
  proposal,
  get snapCount() {
    return snapCount;
  },
  get inputToFrame() {
    return inputToFrame;
  },
  get snapEvents() {
    return snapEvents;
  },
  get ready() {
    return ready;
  },
  get draft() {
    return draft;
  },
  get points() {
    return points;
  },
  get history() {
    return history;
  },
  get selectedId() {
    return selectedId;
  },
  get objects() {
    return objects;
  },
  get split() {
    return split;
  },
  get contextAvailable() {
    return contextAvailable;
  },
};
