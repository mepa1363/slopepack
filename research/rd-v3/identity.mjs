// Shared hashing for plain JSON records, including live browser revisions.
export function canonicalJSON(value) {
  function normalize(item) {
    if (Array.isArray(item)) return item.map(normalize);
    if (
      item &&
      typeof item === "object" &&
      Object.getPrototypeOf(item) === Object.prototype
    )
      return Object.fromEntries(
        Object.keys(item)
          .sort()
          .map((key) => [key, normalize(item[key])]),
      );
    if (
      item === null ||
      typeof item === "string" ||
      typeof item === "boolean" ||
      Number.isFinite(item)
    )
      return item;
    throw new TypeError("Identity requires finite JSON data");
  }
  return JSON.stringify(normalize(value));
}
export async function contentHash(value) {
  const bytes = new TextEncoder().encode(canonicalJSON(value));
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}
