;async (camera) => {
  const THREE = await import("three")
  const { GLTFLoader } = await import("three/addons/loaders/GLTFLoader.js")
  const model = (await new GLTFLoader().loadAsync("yard.gltf")).scene
  model.updateMatrixWorld(true)
  const objects = [],
    world = []
  const point = new THREE.Vector3()
  model.traverse((node) => {
    if (!node.isMesh) return
    if (node.isInstancedMesh)
      throw Error("Expand instances for this adapter before use")
    const geometry = node.geometry,
      vertices = []
    for (let i = 0; i < geometry.attributes.position.count; i++) {
      point
        .fromBufferAttribute(geometry.attributes.position, i)
        .applyMatrix4(node.matrixWorld)
      world.push(...point.toArray())
      vertices.push([point.x, -point.z, point.y])
    }
    const indices = geometry.index
      ? Array.from(geometry.index.array)
      : vertices.map((_, i) => i)
    world.push(...indices)
    let source = node
    while (source && !source.userData.surface && !source.userData.kind)
      source = source.parent
    if (!source) throw Error("Missing object classification")
    const kind = source.userData.surface || source.userData.kind
    const id = source.userData.id || kind
    objects.push({
      id,
      code: objects.length + 1,
      kind: { house: "building", path: "route" }[kind] || kind,
      protected: ["terrain", "house"].includes(kind),
      primitive: "triangles",
      vertices,
      indices,
    })
  })
  const pose = {
    eye: camera.eye,
    target: camera.target,
    up: camera.up,
    near_m: camera.near,
    far_m: camera.far,
    width_px: innerWidth,
    height_px: innerHeight,
    projection: { type: "perspective", vertical_fov_deg: camera.fovY },
  }
  const geometryHash = Array.from(
    new Uint8Array(
      await crypto.subtle.digest("SHA-256", new Float64Array(world).buffer),
    ),
    (b) => b.toString(16).padStart(2, "0"),
  ).join("")
  const rendered = window.slopepackRender({ camera: pose, objects })
  const { rgb, three, render_ms, geometry_error_m, renderer } = rendered
  return {
    geometryHash,
    labels: objects.map((o) => o.kind),
    triangles: objects.reduce((n, o) => n + o.indices.length / 3, 0),
    rgb,
    three,
    render_ms,
    geometry_error_m,
    renderer,
  }
}
