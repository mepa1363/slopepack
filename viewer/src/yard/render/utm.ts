// Inverse UTM zone 11N (EPSG:2955: NAD83(CSRS), GRS80, central meridian -117, k0 0.9996, false easting
// 500 000): the pack origin to latitude and longitude, for the sun only. Krüger series to n^4 (Karney
// 2011), good to well under a millimetre of arc inside a zone. Heights are not involved. Checked against
// pyproj in tests/yard/utm.test.ts. The NAD83(CSRS) to WGS84 difference (under a metre) is ignored: it is
// far below what a sun direction needs (ADR 0029 M2-05 note).
const A = 6378137, F = 1 / 298.257222101, K0 = 0.9996, E0 = 500000, LON0 = -117;

export function utm11nToLatLon(easting: number, northing: number): { latitude: number; longitude: number } {
  const n = F / (2 - F), n2 = n * n, n3 = n2 * n, n4 = n3 * n;
  const radius = (A / (1 + n)) * (1 + n2 / 4 + n4 / 64);
  const beta = [n / 2 - (2 * n2) / 3 + (37 * n3) / 96 - n4 / 360, n2 / 48 + n3 / 15 - (437 * n4) / 1440, (17 * n3) / 480 - (37 * n4) / 840, (4397 * n4) / 161280];
  const delta = [2 * n - (2 * n2) / 3 - 2 * n3 + (116 * n4) / 45, (7 * n2) / 3 - (8 * n3) / 5 - (227 * n4) / 45, (56 * n3) / 15 - (136 * n4) / 35, (4279 * n4) / 630];
  const xi = northing / (K0 * radius), eta = (easting - E0) / (K0 * radius);
  let xiP = xi, etaP = eta;
  beta.forEach((b, i) => {
    const j = 2 * (i + 1);
    xiP -= b * Math.sin(j * xi) * Math.cosh(j * eta);
    etaP -= b * Math.cos(j * xi) * Math.sinh(j * eta);
  });
  const chi = Math.asin(Math.sin(xiP) / Math.cosh(etaP));
  let phi = chi;
  delta.forEach((d, i) => { phi += d * Math.sin(2 * (i + 1) * chi); });
  const lambda = (LON0 * Math.PI) / 180 + Math.atan2(Math.sinh(etaP), Math.cos(xiP));
  return { latitude: (phi * 180) / Math.PI, longitude: (lambda * 180) / Math.PI };
}
