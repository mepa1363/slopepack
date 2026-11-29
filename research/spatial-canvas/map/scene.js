import * as T from 'three';
import { MercatorCoordinate } from 'maplibre-gl';
import { origin, toGeo } from './frame.js';
import fixture from '../fixtures.json' with { type: 'json' };

const pos = ([e, n], z) => new T.Vector3(e, z, -n);
function surface(points, height, color) {
  const shape = new T.Shape(points.map(([x, y]) => new T.Vector2(x, y)));
  const geo = new T.ShapeGeometry(shape);
  const attr = geo.getAttribute('position');
  for (let i = 0; i < attr.count; i++) {
    const x = attr.getX(i),
      y = attr.getY(i);
    attr.setXYZ(i, x, height(x, y), -y);
  }
  geo.computeVertexNormals();
  return new T.Mesh(geo, new T.MeshBasicMaterial({ color, side: T.DoubleSide }));
}
function outline(mesh, color) {
  return new T.LineSegments(new T.EdgesGeometry(mesh.geometry), new T.LineBasicMaterial({ color }));
}
function dispose(group) {
  group.traverse((item) => {
    item.geometry?.dispose();
    item.material?.dispose();
  });
  group.clear();
}
export function spatialScene() {
  const scene = new T.Scene(),
    model = new T.Group(),
    proposals = new T.Group();
  const draft = new T.Group();
  scene.add(model, proposals, draft);
  function update(site, objects, selectedId) {
    dispose(model);
    dispose(proposals);
    const h = (x) => x * site.slope;
    const [w, s, e, n] = site.bounds;
    const corners = [
      [w, s],
      [e, s],
      [e, n],
      [w, n],
    ];
    const terrain = surface(corners, h, 0x9cb88c);
    terrain.name = 'terrain';
    model.add(terrain);
    for (let x = -12; x <= 12; x += 2) {
      const l = new T.Line(
        new T.BufferGeometry().setFromPoints([pos([x, -10], h(x) + 0.01), pos([x, 10], h(x) + 0.01)]),
        new T.LineBasicMaterial({ color: 0x859f79 }),
      );
      model.add(l);
    }
    for (let y = -10; y <= 10; y += 2) {
      model.add(
        new T.Line(
          new T.BufferGeometry().setFromPoints([
            pos([-12, y], h(-12) + 0.01),
            pos([12, y], h(12) + 0.01),
          ]),
          new T.LineBasicMaterial({ color: 0x859f79 }),
        ),
      );
    }
    const bottom = Math.min(...fixture.house.footprint.map(([x]) => h(x))),
      roof = fixture.house.roof_local_m;
    const house = new T.Mesh(
      new T.BoxGeometry(6, roof - bottom, 6),
      new T.MeshBasicMaterial({ color: 0xd9cfb9 }),
    );
    house.name = 'house';
    house.add(outline(house, 0x806e59));
    house.position.set(-7, (roof + bottom) / 2, -6);
    model.add(house);
    for (const o of objects) {
      const addProposal = (mesh) => {
        mesh.userData.canonicalId = o.id;
        proposals.add(mesh);
      };
      if (o.kind === 'furniture' && o.points.length === 1) {
        const [p] = o.points,
          ch = new T.Mesh(new T.BoxGeometry(0.9, 1, 0.9), new T.MeshBasicMaterial({ color: 0x796654 }));
        ch.position.copy(pos(p, h(p[0]) + 0.5));
        addProposal(ch);
        continue;
      }
      if (o.kind === 'path') {
        const points = o.points.map((p) => pos(p, h(p[0]) + 0.035));
        for (let i = 1; i < points.length; i++) {
          const a = points[i - 1],
            b = points[i],
            dx = b.x - a.x,
            dz = b.z - a.z,
            l = Math.hypot(dx, dz);
          if (!l) continue;
          const off = [((-dz / l) * (o.width ?? 0.8)) / 2, ((-dx / l) * (o.width ?? 0.8)) / 2];
          const [s, e] = o.points.slice(i - 1, i + 1);
          const offsets = [s, e, e, s].map(([x, y], j) => [
            x + off[0] * (j < 2 ? 1 : -1),
            y + off[1] * (j < 2 ? 1 : -1),
          ]);
          addProposal(surface(offsets, (x) => h(x) + 0.035, 0xebe3ce));
        }
      } else if (['area', 'deck'].includes(o.kind) && o.points.length >= 3) {
        const m = surface(
          o.points,
          o.kind === 'deck' ? () => o.level ?? o.elevation : (x) => o.gradeLevel ?? h(x) + 0.025,
          o.kind === 'deck' ? 0xb67f51 : 0x497652,
        );
        m.add(outline(m, o.id === selectedId ? 0xffe19c : 0x6b503c));
        addProposal(m);
      }
    }
  }
  function preview(points, kind, slope) {
    dispose(draft);
    if (!points.length) return;
    const vertices = kind === 'path' ? points : [...points, points[0]];
    draft.add(
      new T.Line(
        new T.BufferGeometry().setFromPoints(vertices.map((p) => pos(p, p[0] * slope + 0.03))),
        new T.LineBasicMaterial({ color: 0xd35328 }),
      ),
    );
  }
  return { scene, update, preview };
}

export function customLayer(scene) {
  const at = MercatorCoordinate.fromLngLat(origin);
  const east = MercatorCoordinate.fromLngLat(toGeo([1, 0]));
  const north = MercatorCoordinate.fromLngLat(toGeo([0, 1]));
  const horizontalX = east.x - at.x,
    horizontalY = at.y - north.y;
  // Three (east, up, south) -> Mercator (east, south, up). Use ellipsoidal
  // directional scale for XY and MapLibre altitude scale for visualization only.
  const localToMap = new T.Matrix4().set(
    horizontalX,
    0,
    0,
    at.x,
    0,
    0,
    horizontalY,
    at.y,
    0,
    at.meterInMercatorCoordinateUnits(),
    0,
    0,
    0,
    0,
    0,
    1,
  );
  const camera = new T.Camera();
  let renderer;
  return {
    id: 'site-model',
    type: 'custom',
    renderingMode: '3d',
    active: true,
    onAdd(map, gl) {
      renderer = new T.WebGLRenderer({ canvas: map.getCanvas(), context: gl });
      renderer.autoClear = false;
    },
    render(gl, args) {
      if (!this.active) return;
      camera.projectionMatrix.fromArray(args.defaultProjectionData.mainMatrix).multiply(localToMap);
      camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
      renderer.resetState();
      renderer.render(scene, camera);
      this.lastMatrix = camera.projectionMatrix.toArray();
    },
    pick(screen, width, height, renderedMatrix, includeProposals = false) {
      if (!this.active || !this.lastMatrix) return null;
      const x = (2 * screen.x) / width - 1,
        y = 1 - (2 * screen.y) / height;
      const inverse = renderedMatrix
        ? new T.Matrix4().fromArray(renderedMatrix).invert()
        : camera.projectionMatrixInverse;
      const near = new T.Vector3(x, y, -1).applyMatrix4(inverse);
      const far = new T.Vector3(x, y, 1).applyMatrix4(inverse);
      const ray = new T.Raycaster(near, far.sub(near).normalize());
      const targets = scene.children[0].children.filter(
        (o) => o.name === 'terrain' || o.name === 'house',
      );
      if (includeProposals) targets.push(...scene.children[1].children);
      const hit = ray.intersectObjects(targets, false)[0];
      return hit
        ? {
            id: hit.object.userData.canonicalId,
            surface: hit.object.name,
            enu: [hit.point.x, -hit.point.z, hit.point.y],
          }
        : null;
    },
    onRemove() {
      renderer.dispose();
    },
  };
}
export function splitRenderer(scene, element) {
  let renderer, camera;
  return {
    render() {
      if (element.hidden) return;
      if (!renderer) {
        renderer = new T.WebGLRenderer({ antialias: true });
        renderer.setClearColor(0xeaf0e4);
        const view = fixture.cameras.oblique;
        camera = new T.PerspectiveCamera(fixture.vertical_fov_deg, 1, 0.1, 200);
        camera.position.copy(pos(view.eye, view.eye[2]));
        camera.lookAt(pos(view.target, view.target[2]));
        element.append(renderer.domElement);
      }
      const { width, height } = element.getBoundingClientRect();
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.render(scene, camera);
    },
  };
}
