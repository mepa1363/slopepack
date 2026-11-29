import proj4 from 'proj4';
import kinks from '@turf/kinks';
import { styleUrl, lngLatToTile } from '@unmap/core';
import fixture from '../fixtures.json' with { type: 'json' };
export const origin = fixture.frame.origin_wgs84;
// Site tangent projection. WGS84 ellipsoid, unit scale on the origin meridian.
// Synthetic height is independent of ellipsoidal/orthometric height.
const grid = proj4(
  'EPSG:4326',
  `+proj=tmerc +lat_0=${origin[1]} +lon_0=${origin[0]} +k=1 +ellps=WGS84 +units=m`,
);
export const toWorld = (ll) => grid.forward(ll.slice(0, 2));
export const toGeo = (en) => grid.inverse(en.slice(0, 2));
export const ring = (points) => [...points, points[0]];
export const polygon = (points) => ({ type: 'Polygon', coordinates: [ring(points.map(toGeo))] });
export function proposal(geometry, kind) {
  const type = kind === 'path' ? 'LineString' : 'Polygon';
  if (geometry.type !== type || (type === 'Polygon' && geometry.coordinates.length !== 1))
    throw Error('Choose a single footprint or an open path.');
  const points = (type === 'Polygon' ? geometry.coordinates[0].slice(0, -1) : geometry.coordinates).map(
    toWorld,
  );
  if (type === 'Polygon' && kinks(geometry).features.length)
    throw Error('Outline crosses itself. Refine before attachment.');
  // Geoman's double-click finish can repeat the final line vertex. Preserve the
  // original geometry in the draft, normalizing only coincident command vertices.
  return points.filter(
    (p, i) => i === 0 || Math.hypot(p[0] - points[i - 1][0], p[1] - points[i - 1][1]) >= 0.001,
  );
}
const exactOrigin = [...origin];
export const provider = Object.freeze({
  id: 'unmap-offline-contract',
  origin: exactOrigin,
  tile: lngLatToTile(...origin, 14),
  style: (gateway) => styleUrl('local-fixture', 'muted', { gateway }),
  imagery: null,
  elevation: null,
  coverage: 'Calgary district subset; synthetic site only',
  attribution: 'Contains information licensed under the Open Government Licence – City of Calgary.',
});
