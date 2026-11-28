import * as THREE from "three";
import { toThree } from "./scene";

type XYZ = [number, number, number];
interface Pose {
  eye: XYZ;
  target: XYZ;
  up: XYZ;
  near_m: number;
  far_m: number;
  width_px: number;
  height_px: number;
  projection: { type: "perspective"; vertical_fov_deg: number } |
    { type: "orthographic"; vertical_span_m: number };
}
interface ObjectInput {
  code: number;
  kind: string;
  protected: boolean;
  vertices: XYZ[];
  indices: number[];
  primitive: "triangles" | "lines";
}
interface RenderInput {
  camera: Pose;
  objects: ObjectInput[];
  fiducials?: Record<string, XYZ>;
}

const colours: Record<string, number> = {
  terrain: 0x82966b, terrace: 0xbaa88b, wall: 0x79695d, deck: 0xa7774f,
  planting: 0x507247, play: 0xc1a45f, route: 0x3d5744,
  building: 0x8b5847, keep: 0x306245, parcel: 0x666861,
};

function cameraFor(pose: Pose): THREE.Camera {
  const aspect = pose.width_px / pose.height_px;
  const projection = pose.projection;
  let camera: THREE.Camera;
  if (projection.type === "perspective") {
    camera = new THREE.PerspectiveCamera(projection.vertical_fov_deg, aspect, pose.near_m, pose.far_m);
  } else {
    const h = projection.vertical_span_m / 2;
    camera = new THREE.OrthographicCamera(-h * aspect, h * aspect, h, -h, pose.near_m, pose.far_m);
  }
  camera.position.copy(toThree(...pose.eye));
  camera.up.copy(toThree(...pose.up));
  camera.lookAt(toThree(...pose.target));
  camera.updateMatrixWorld(true);
  return camera;
}

function base64(bytes: Uint8Array): string {
  const pieces: string[] = [];
  for (let i = 0; i < bytes.length; i += 0x8000) {
    pieces.push(String.fromCharCode(...bytes.subarray(i, i + 0x8000)));
  }
  return btoa(pieces.join(""));
}

// Move depth tests toward the eye by a few micrometres while leaving pixel position
// and reported axial depth tied to the original geometry.
const depthBias = `
  vec4 closer = projectionMatrix * (view + vec4(0.0, 0.0, overlayBias, 0.0));
  gl_Position.z = closer.z / closer.w * gl_Position.w;
`;

function controlMaterial(code: number, depthOnly: boolean, bias: number): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    side: THREE.DoubleSide,
    uniforms: {
      objectCode: { value: code }, depthOnly: { value: depthOnly }, overlayBias: { value: bias },
    },
    vertexShader: `
      out float axialDepth;
      uniform float overlayBias;
      void main() {
        vec4 view = modelViewMatrix * vec4(position, 1.0);
        axialDepth = -view.z;
        gl_Position = projectionMatrix * view;
        if (overlayBias > 0.0) { ${depthBias} }
      }`,
    fragmentShader: `
      in float axialDepth;
      uniform highp uint objectCode;
      uniform bool depthOnly;
      layout(location = 0) out vec4 pixel;
      void main() {
        highp uint value = depthOnly ? floatBitsToUint(axialDepth) : objectCode;
        uvec4 bytes = uvec4(value, value >> 8u, value >> 16u, value >> 24u) & uvec4(255u);
        pixel = vec4(bytes) / 255.0;
      }`,
  });
}

function render(input: RenderInput) {
  const { width_px: width, height_px: height } = input.camera;
  const canvas = document.createElement("canvas");
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(width, height, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.BasicShadowMap;
  const scene = new THREE.Scene();
  const camera = cameraFor(input.camera);
  let geometryError = 0;
  const objects = input.objects.map((data) => {
    const line = data.primitive === "lines";
    const overlay = data.kind === "planting" || data.kind === "play";
    const bias = line ? 0.0001 : overlay ? 0.00005 : 0;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(
      data.vertices.flatMap(([e, n, u]) => toThree(e, n, u).toArray()), 3,
    ));
    const attribute = geometry.getAttribute("position");
    data.vertices.forEach(([e, n, u], i) => {
      geometryError = Math.max(geometryError, Math.hypot(
        attribute.getX(i) - e, -attribute.getZ(i) - n, attribute.getY(i) - u,
      ));
    });
    geometry.setIndex(data.indices);
    if (!line) geometry.computeVertexNormals();
    const mesh = line ? new THREE.LineSegments(geometry) : new THREE.Mesh(geometry);
    mesh.castShadow = !line;
    mesh.receiveShadow = !line;
    mesh.renderOrder = line ? 2 : overlay ? 1 : 0;
    scene.add(mesh);
    return { mesh, data, line, bias };
  });
  const sunlight = new THREE.DirectionalLight(0xfff3db, 2.3);
  sunlight.position.set(-35, 55, 25);
  sunlight.castShadow = true;
  sunlight.shadow.camera.left = sunlight.shadow.camera.bottom = -70;
  sunlight.shadow.camera.right = sunlight.shadow.camera.top = 70;
  sunlight.shadow.camera.far = 170;
  sunlight.shadow.mapSize.set(1024, 1024);
  sunlight.shadow.normalBias = 0.025;
  sunlight.shadow.bias = -0.001;
  scene.add(sunlight, new THREE.HemisphereLight(0xe4eeff, 0xa8987b, 1.0));
  const materials: THREE.Material[] = [];
  const target = new THREE.WebGLRenderTarget(width, height, {
    format: THREE.RGBAFormat, type: THREE.UnsignedByteType, depthBuffer: true,
  });
  const browserRenderer = renderer.getContext().getParameter(renderer.getContext().RENDERER) as string;
  const started = performance.now();
  try {
    const display = (clay: boolean) => {
      renderer.setClearColor(clay ? 0xd8d7d3 : 0xcddce5, 1);
      for (const { mesh, data, line, bias } of objects) {
        const color = clay ? 0xbab5ad : colours[data.kind] ?? 0xa1a09a;
        mesh.material = line
          ? new THREE.LineBasicMaterial({ color: !clay && data.protected ? 0x224c38 : color })
          : new THREE.MeshStandardMaterial({ color, roughness: 0.86, side: THREE.DoubleSide });
        if (bias > 0) {
          mesh.material.onBeforeCompile = (shader) => {
            shader.uniforms.overlayBias = { value: bias };
            shader.vertexShader = "uniform float overlayBias;\n" + shader.vertexShader.replace(
              "#include <project_vertex>",
              "#include <project_vertex>\nvec4 view = mvPosition;\n" + depthBias,
            );
          };
        }
        materials.push(mesh.material);
      }
      renderer.render(scene, camera);
      return canvas.toDataURL("image/png").split(",")[1]!;
    };
    const rgb = display(false);
    const clay = display(true);
    renderer.shadowMap.enabled = false;
    const control = (depth: boolean) => {
      for (const { mesh, data, bias } of objects) {
        mesh.material = controlMaterial(data.code, depth, bias);
        materials.push(mesh.material);
      }
      renderer.setClearColor(0, 0);
      renderer.setRenderTarget(target);
      renderer.render(scene, camera);
      const raw = new Uint8Array(width * height * 4);
      renderer.readRenderTargetPixels(target, 0, 0, width, height, raw);
      const flipped = new Uint8Array(raw.length);
      for (let y = 0; y < height; y++) {
        flipped.set(raw.subarray(y * width * 4, (y + 1) * width * 4), (height - 1 - y) * width * 4);
      }
      return base64(flipped);
    };
    const fiducials: Record<string, number[]> = {};
    for (const [label, coordinates] of Object.entries(input.fiducials ?? {})) {
      const point = toThree(...coordinates);
      const axial = -point.clone().applyMatrix4(camera.matrixWorldInverse).z;
      point.project(camera);
      fiducials[label] = [(1 + point.x) * width / 2, (1 - point.y) * height / 2, axial];
    }
    return { rgb, clay, ids: control(false), depth: control(true), renderer: browserRenderer,
      three: THREE.REVISION, render_ms: performance.now() - started, fiducials, geometry_error_m: geometryError };
  } finally {
    renderer.setRenderTarget(null);
    target.dispose();
    for (const { mesh } of objects) mesh.geometry.dispose();
    for (const material of materials) material.dispose();
    sunlight.shadow.map?.dispose();
    renderer.dispose();
  }
}

declare global {
  interface Window {
    slopepackRender: (input: RenderInput) => ReturnType<typeof render>;
  }
}

window.slopepackRender = render;
