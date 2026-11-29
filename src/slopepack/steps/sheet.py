"""One-page landscape site sheet printed by Chromium from local, validated pack data."""

import math
import re
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

from slopepack.checkschema import Drainage, OptionChecks, Quantity, WallCheck
from slopepack.packschema import Pack, Point
from slopepack.provenance import Provenance

WIDTH, HEIGHT = 450, 320
STYLE = """
@page { size: letter landscape; margin: .35in }
* { box-sizing: border-box }
body { margin: 0; color: #192922; font: 13px Arial, sans-serif }
main { width: 10.3in }
header { border-bottom: 2px solid #284e3e; padding-bottom: 10px; margin-bottom: 13px }
h1 { margin: 0; font-size: 26px }
h2 { margin: 0 0 7px; font-size: 15px }
h3 { margin: 11px 0 4px; font-size: 12px }
p { margin: 0 0 4px }
.columns { display: grid; grid-template-columns: 1fr 1.06fr; gap: 22px }
section { min-width: 0 }
svg { width: 100%; display: block; border: 1px solid #acb8ac; background: #fbfcf9 }
svg path { fill: none; stroke-linecap: round; stroke-linejoin: round }
.contour { stroke: #b1a186; stroke-width: .7 }
.index { stroke: #87724d; stroke-width: 1.2 }
.inferred { stroke-dasharray: 3 3 }
svg .roof { fill: #e0e8df; stroke: #526d5f; stroke-width: 1.4; fill-rule: evenodd }
.parcel { stroke: #284e3e; stroke-width: 2 }
svg text { fill: #192922; font: 11px Arial, sans-serif }
.marker circle { fill: #284e3e; stroke: #fff; stroke-width: 1 }
.marker text { fill: #fff; font-size: 9px; font-weight: 700; text-anchor: middle }
.legend { margin: 5px 0 10px; font-size: 11px; color: #47554b }
.spots { display: grid; grid-template-columns: repeat(2, 1fr); gap: 3px 8px; font-size: 11px }
.spots b { display: inline-block; min-width: 19px }
table { border-collapse: collapse; width: 100%; table-layout: fixed; font-size: 12px }
th, td { text-align: left; vertical-align: top; padding: 6px 7px; overflow-wrap: anywhere }
thead { background: #e9efe8 }
tr { border-bottom: 1px solid #d6ded5 }
tr > th:first-child { width: 86px }
.detail { color: #47554b; font-size: 11px }
.entry + .entry { margin-top: 5px }
ul { padding-left: 17px; margin: 3px 0 }
footer { border-top: 1px solid #819285; margin-top: 14px; padding-top: 7px; font-size: 10px }
footer strong { display: block; margin-bottom: 4px; font-size: 11px }
"""


def _precision(sigma: float | None) -> int:
    return -math.floor(math.log10(float(f"{sigma:.1g}"))) if sigma else 2


def _value(value: float, sigma: float | None, unit: str) -> str:
    """Match the viewer's one significant figure rule for positive uncertainties."""
    if not sigma:
        return f"{value:.2f} {unit}"
    precision = _precision(sigma)
    places = max(0, precision)
    h = round(value, precision)
    s = round(sigma, precision)
    return f"{h:.{places}f} ± {s:.{places}f} {unit}"


def _quantity(q: Quantity) -> str:
    if q.value is None:
        return f'<b>unknown</b><div class="detail">{escape(q.reason or "")}</div>'
    unit = {"m3": "m³"}.get(q.unit, q.unit)
    value = _value(q.value, q.sigma, unit)
    bounds = ""
    if q.low is not None and q.high is not None:
        precision = _precision(q.sigma)
        places = max(0, precision)
        factor = 10**precision
        low, high = math.floor(q.low * factor) / factor, math.ceil(q.high * factor) / factor
        bounds = f" ({low:.{places}f} to {high:.{places}f})"
    return f'{value}{bounds} <span class="detail">{escape(q.status)}</span>'


def _drainage(drainage: Drainage) -> str:
    reason = f'<div class="detail">{escape(drainage.reason)}</div>' if drainage.reason else ""
    return f"<b>{drainage.status}</b>{reason}"


def _wall(wall: WallCheck, missing: int) -> str:
    permit = {True: "permit review required", False: "below permit screen", None: "permit unknown"}[
        wall.permit
    ]
    reason = (
        f'<div class="detail">{escape(wall.reason)}</div>'
        if wall.permit is None and wall.reason
        else ""
    )
    height = _quantity(wall.max_height_m)
    if missing and wall.max_height_m.value is not None:
        height = f"highest known {height}"
    if missing and wall.permit is not None:
        samples = "sample has" if missing == 1 else "samples have"
        reason = f'<div class="detail">{missing} wall {samples} no data</div>'
    combined = (
        f'<div class="detail">Permit check includes {escape(", ".join(wall.combined_with))}</div>'
        if wall.combined_with
        else ""
    )
    return (
        f'<div class="entry">{escape(wall.id)} · {height}'
        f"<div><b>{permit}</b>{combined}{reason}</div></div>"
    )


def _options(pack: Pack) -> str:
    checks = pack.checks
    if checks is None or not checks.options:
        return "<p>No terrace options checked.</p>"
    missing_samples = {
        (option.option, wall.id): sum(h is None for _, h, _ in wall.samples)
        for option in pack.options
        for wall in option.walls
    }

    def cells(label: str, items: list[str]) -> str:
        return (
            f'<tr><th scope="row">{label}</th>'
            + "".join(f"<td>{item}</td>" for item in items)
            + "</tr>"
        )

    def walls(option: OptionChecks) -> str:
        return (
            "".join(
                _wall(wall, missing_samples.get((option.option, wall.id), 0))
                for wall in option.walls
            )
            or "None drawn"
        )

    headings = "".join(f'<th scope="col">Option {o.option}</th>' for o in checks.options)
    rows = (
        cells("Cut", [_quantity(o.cut_m3) for o in checks.options])
        + cells("Fill", [_quantity(o.fill_m3) for o in checks.options])
        + cells("Walls", [walls(o) for o in checks.options])
        + cells("Drainage", [_drainage(o.drainage) for o in checks.options])
    )
    existing = (
        f"<h3>Existing drainage</h3>{_drainage(checks.existing_drainage)}"
        if checks.existing_drainage
        else ""
    )
    untested = "".join(f"<li>{escape(item)}</li>" for item in checks.not_checked)
    untested = f'<h3>Not checked</h3><ul class="detail">{untested}</ul>' if untested else ""
    return (
        f'<table><thead><tr><th scope="col">Check</th>{headings}</tr></thead>'
        f"<tbody>{rows}</tbody></table>{existing}{untested}"
    )


def _markers(points: list[Point]) -> str:
    # Keep nearby label badges legible while their leaders still point to the actual sample.
    offsets = sorted(
        ((x, y) for x in range(-32, 33, 16) for y in range(-32, 33, 16)),
        key=lambda d: math.hypot(*d),
    )
    placed: list[Point] = []
    shapes: list[str] = []
    for number, (x, y) in enumerate(points, 1):
        for dx, dy in offsets:
            label_x, label_y = x + dx, y + dy
            if (
                9 <= label_x <= WIDTH - 61
                and 9 <= label_y <= HEIGHT - 33
                and all(math.dist((label_x, label_y), prior) >= 15 for prior in placed)
            ):
                break
        else:
            label_x, label_y = x, y
        placed.append((label_x, label_y))
        if (label_x, label_y) != (x, y):
            shapes.append(
                f'<path d="M{x:.2f},{y:.2f} L{label_x:.2f},{label_y:.2f}" stroke="#284e3e"/>'
            )
        shapes.append(
            f'<g class="marker" transform="translate({label_x:.2f},{label_y:.2f})">'
            f'<circle r="7"/><text y="3">{number}</text></g>'
        )
    return "".join(shapes)


def _plan(pack: Pack) -> str:
    layers = pack.layers
    points = [p for rings in layers.parcel.polygons for ring in rings for p in ring]
    points.extend(p for contour in layers.contours for p in contour.line)
    points.extend(
        p
        for footprint in layers.footprints
        for rings in footprint.polygons
        for ring in rings
        for p in ring
    )
    points.extend((s.x, s.y) for s in layers.spots)
    west, east = min(x for x, _ in points), max(x for x, _ in points)
    south, north = min(y for _, y in points), max(y for _, y in points)
    # Use the same linear scale for both axes. The SVG y axis points down.
    scale = min((WIDTH - 90) / (east - west), (HEIGHT - 50) / (north - south))

    def xy(point: Point) -> tuple[float, float]:
        x, y = point
        return (WIDTH - 50) / 2 + (x - (west + east) / 2) * scale, (HEIGHT - 25) / 2 - (
            y - (south + north) / 2
        ) * scale

    def path(points: list[Point], *, closed: bool = False) -> str:
        coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in map(xy, points))
        return f"M{coords}{'Z' if closed else ''}"

    contours = "".join(
        f'<path class="contour{" index" if c.index else ""}'
        f'{" inferred" if c.status == "inferred" else ""}"'
        f' d="{path(c.line)}"/>'
        for c in layers.contours
    )
    roofs = "".join(
        f'<path class="roof" d="{" ".join(path(r, closed=True) for r in polygon)}"/>'
        for footprint in layers.footprints
        for polygon in footprint.polygons
    )
    parcel = "".join(
        f'<path class="parcel" d="{path(ring, closed=True)}"/>'
        for polygon in layers.parcel.polygons
        for ring in polygon
    )
    markers = _markers([xy((spot.x, spot.y)) for spot in layers.spots])
    target = 90 / scale
    decade = 10 ** math.floor(math.log10(target))
    bar_m = max(value * decade for value in (1, 2, 5) if value * decade <= target)
    end = 18 + scale * bar_m
    return (
        f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="North-up site plan">'
        f"{contours}{roofs}{parcel}{markers}"
        '<text x="395" y="24">Grid N</text>'
        '<path d="M411,55 V32 l-5,7 M411,32 l5,7" stroke="#192922" stroke-width="1.5"/>'
        f'<path d="M18,299 v-6 h{end - 18:.2f} v6" stroke="#192922" stroke-width="1.5"/>'
        f'<text x="18" y="313">0</text><text x="{end:.2f}" y="313" text-anchor="end">'
        f"{bar_m:g} m</text></svg>"
    )


def _sources(pack: Pack) -> str:
    records: list[Provenance] = [
        p
        for layer in ("parcel", "footprints", "contours", "spots", "dem")
        for p in pack.provenance.get(layer, {}).values()
    ]
    if pack.checks:
        records.extend(pack.checks.provenance.values())
    sources = dict.fromkeys((p.source, p.project, p.acquired) for p in records)
    return " · ".join(
        escape(f"{source}{f' ({project})' if project else ''}, {date}")
        for source, project, date in sources
    )


def _rule_sources(pack: Pack) -> str:
    if not pack.checks:
        return ""
    sources = dict.fromkeys(
        (rule.source, rule.status)
        for key, rule in pack.checks.rules.items()
        if key.startswith(("retaining_wall.", "foundation_drainage."))
    )
    detail = " · ".join(escape(f"{source} ({status})") for source, status in sources)
    return f"<p>Rule sources · {detail}</p>" if detail else ""


def sheet_html(pack: Pack) -> str:
    """Render escaped HTML with no external assets."""
    title = escape(pack.site.address or pack.site.name)
    spots = "".join(
        f"<div><b>{i}</b> {_value(s.h, s.sigma_v_m, 'm')} "
        f'<span class="detail">{s.status}</span></div>'
        for i, s in enumerate(pack.layers.spots, 1)
    )
    intervals = ", ".join(
        f"{value:g} m" for value in sorted({c.interval_m for c in pack.layers.contours})
    )
    contour_note = (
        f" · Contour intervals {intervals}. Dashed contours are inferred." if intervals else ""
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <title>Site sheet</title><style>{STYLE}</style></head><body><main>
    <header><p>Site sheet</p><h1>{title}</h1></header>
    <div class="columns"><section><h2>Existing site</h2>{_plan(pack)}
    <p class="legend">Parcel boundary · Building roof outline{contour_note}</p>
    <h2>Spot elevations</h2><div class="spots">{spots or "No spot elevations available."}</div>
    </section><section><h2>Terrace options</h2>{_options(pack)}</section></div>
    <footer><strong>{pack.origin.crs} · Elevations {pack.origin.vdatum} · Preliminary feasibility
    · Not a legal survey
    </strong>
    <p>Sources and acquisition dates · {_sources(pack)}</p>{_rule_sources(pack)}</footer>
    </main></body></html>"""


def _print_pdf(html: str) -> bytes:
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            page.route("**/*", lambda route: route.abort())
            page.set_content(html)
            print_options = {"prefer_css_page_size": True, "print_background": True}
            pdf = page.pdf(**print_options)
            if len(re.findall(rb"/Type\s*/Page\b", pdf)) > 1:
                pdf = page.pdf(**print_options, scale=0.88)
            browser.close()
    except Error as exc:
        raise ValueError(
            "could not print sheet.pdf with Chromium. Run `uv run playwright install chromium` "
            "or pass --no-pdf."
        ) from exc
    if len(re.findall(rb"/Type\s*/Page\b", pdf)) != 1:
        raise ValueError("the site sheet does not fit on one letter landscape page")
    return pdf


def write_sheet(pack: Pack, path: Path) -> None:
    # The sync Playwright driver needs its own event loop, including for callers already
    # running Playwright or asyncio on the calling thread.
    with ThreadPoolExecutor(max_workers=1) as worker:
        pdf = worker.submit(_print_pdf, sheet_html(pack)).result()
    tmp = path.with_suffix(".pdf.tmp")
    tmp.write_bytes(pdf)
    tmp.replace(path)
