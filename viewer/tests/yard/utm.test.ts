// M2-05: the pack origin is EPSG:2955 (UTM 11N, NAD83(CSRS)); the sun needs latitude and longitude.
// utm11nToLatLon is checked against pyproj (tests/fixtures/yard/sun/utm11.json). The datum difference to WGS84
// is below a metre, far under what a sun direction needs; the assumption is written in ADR 0029.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { utm11nToLatLon } from "../../src/yard/render/utm.ts";

const fixture = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/sun/utm11.json", import.meta.url), "utf8")) as {
  rows: { e: number; n: number; lat: number; lon: number }[];
};

test("the inverse UTM 11N matches pyproj to better than a millimetre of arc (1e-8 degrees)", () => {
  for (const row of fixture.rows) {
    const { latitude, longitude } = utm11nToLatLon(row.e, row.n);
    assert.ok(Math.abs(latitude - row.lat) < 1e-8, `lat ${latitude} vs ${row.lat}`);
    assert.ok(Math.abs(longitude - row.lon) < 1e-8, `lon ${longitude} vs ${row.lon}`);
  }
});

test("a point on the central meridian has longitude -117", () => {
  assert.ok(Math.abs(utm11nToLatLon(500000, 5650000).longitude + 117) < 1e-12);
});
