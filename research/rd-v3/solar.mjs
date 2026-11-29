// Low-order solar coordinates from the US Naval Observatory's approximate solar coordinates.
// Angles are geometric; atmospheric refraction and topocentric parallax are excluded.
const rad = Math.PI / 180;
export function solarPosition(instant, latitude, longitude) {
  if (
    typeof instant !== "string" ||
    !/(Z|[+-]\d\d:\d\d)$/.test(instant) ||
    !Number.isFinite(Date.parse(instant)) ||
    !Number.isFinite(latitude) ||
    Math.abs(latitude) > 90 ||
    !Number.isFinite(longitude) ||
    Math.abs(longitude) > 180
  )
    throw new RangeError(
      "Provide an explicit-offset timestamp and geographic degrees",
    );
  const days = Date.parse(instant) / 86400000 - 10957.5; // from J2000.0 noon
  const meanAnomaly = (357.528 + 0.9856003 * days) * rad;
  const longitudeSun =
    (280.46 +
      0.9856474 * days +
      1.915 * Math.sin(meanAnomaly) +
      0.02 * Math.sin(2 * meanAnomaly)) *
    rad;
  const obliquity = (23.439 - 0.0000004 * days) * rad;
  const rightAscension = Math.atan2(
    Math.cos(obliquity) * Math.sin(longitudeSun),
    Math.cos(longitudeSun),
  );
  const declination = Math.asin(Math.sin(obliquity) * Math.sin(longitudeSun));
  const hourAngle =
    (280.46061837 + 360.98564736629 * days + longitude) * rad - rightAscension;
  const lat = latitude * rad;
  const east = -Math.cos(declination) * Math.sin(hourAngle);
  const north =
    Math.sin(declination) * Math.cos(lat) -
    Math.cos(declination) * Math.cos(hourAngle) * Math.sin(lat);
  const up =
    Math.sin(declination) * Math.sin(lat) +
    Math.cos(declination) * Math.cos(hourAngle) * Math.cos(lat);
  return {
    azimuthDeg: (Math.atan2(east, north) / rad + 360) % 360,
    elevationDeg: Math.atan2(up, Math.hypot(east, north)) / rad,
    enu: [east, north, up],
  };
}
