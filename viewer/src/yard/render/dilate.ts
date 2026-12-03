// CPU reference for the selection outline (M2-06): the mask dilated by exactly `r` pixels with a
// disc kernel (|dx|² + |dy|² ≤ r²). The GPU pass in post.ts is tested to match this pixel for pixel.

export function dilateMask(mask: Uint8Array, width: number, height: number, r: number): Uint8Array {
  const out = new Uint8Array(mask.length);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (!mask[y * width + x]) continue;
      for (let dy = -r; dy <= r; dy++) {
        for (let dx = -r; dx <= r; dx++) {
          const nx = x + dx, ny = y + dy;
          if (dx * dx + dy * dy <= r * r && nx >= 0 && ny >= 0 && nx < width && ny < height) out[ny * width + nx] = 1;
        }
      }
    }
  }
  return out;
}

/** The outline: dilated mask minus the object, so the object's own pixels keep their colour. */
export function outlineRing(mask: Uint8Array, width: number, height: number, r: number): Uint8Array {
  const d = dilateMask(mask, width, height, r);
  for (let i = 0; i < d.length; i++) if (mask[i]) d[i] = 0;
  return d;
}
