// M8-02: file type from the header bytes (Spark cannot infer it from bytes alone). KSPLAT is not accepted.
export type SplatKind = "ply" | "spz" | "splat";
export function sniffSplatType(bytes: Uint8Array): SplatKind {
  if (bytes[0] === 0x70 && bytes[1] === 0x6c && bytes[2] === 0x79) return "ply";
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) return "spz";
  if (bytes.length > 0 && bytes.length % 32 === 0) return "splat";
  throw new Error("unrecognised splat file: expected .ply, .spz or .splat");
}
