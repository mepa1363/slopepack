# SlopePack Studio setup and operation

## Operator setup

Studio currently runs from a repository checkout on macOS or Linux. Install Python 3.12 through `uv`, Node 24 and GDAL command-line tools. Install the locked environment, engine binaries and browser once from the checkout.

```sh
uv sync --locked
uv run python -m slopepack.wbt fetch
uv run python -m slopepack.grids fetch
uv run playwright install chromium
npm ci --prefix viewer
npm run build --prefix viewer
```

On Linux, install the Chromium OS libraries with `uv run playwright install --with-deps chromium` if needed. For the optional scan workflow run `uv sync --locked --extra scan`. See [ADR 0012](adr/0012-metric-scan-fusion.md) for the Open3D runtime libraries. Township Canada is optional. Set `TOWNSHIP_CANADA_API_KEY` locally if you need DLS lookup.

## Launch and work in the browser

On macOS, open **SlopePack Studio.command** in Finder after setup. The operator launch command on either supported platform is `uv run slopepack studio`. The launcher opens the browser on `127.0.0.1:8765`. Keep the launcher running while Studio is open. Use `--root` for a different local library or `--port` if 8765 is occupied. The project's view preferences are tied to the browser origin, so use the same port to restore them after a restart.

Studio guides you through four steps: **Site**, **Design**, **Compare** and **Deliver**. One primary button at the top right always names the next action: **New project**, **Finish setup**, **Prepare for Studio**, **Start a design**, **Run checks**, **Create client pack** or **Download client pack**. Use the step tabs to go back to any earlier step.

1. Select **New project**, enter your Calgary street address or parcel identifier and select **Find my yard**. Review the boundary, roof footprint and coverage, then confirm the candidate and terrain project.
2. **Site.** Use the terrain probe, evidence, measurements and sections. Saved annotations stay in this browser profile.
3. **Design.** Create an alternative, draw terraces and enter absolute CGVD2013 grades. Draw walls along terrace edges and use Keep for protected areas. The inspector accepts projected coordinates as an alternative to pointer input. Use **Run checks** after committing draft edits.
4. **Compare** and **Deliver.** Review quantities, ranges and rule evidence in **Compare**. Under **Deliver**, select the alternatives and formats, acknowledge the preliminary limitations, then generate and download the ZIP. Deselect all alternatives for an existing-conditions delivery. Open the generated client viewer and the PDF before sharing.

Optional terrain work lives under the **Advanced** menu in the header, not in the step tabs. **Improve terrain (scan, checkpoints, City DEM)** opens the former Capture screen for a phone scan, independent checkpoints or a purchased DEM. Use the original City `.asc` and matching `.prj` together and confirm the vertical datum from the delivery notes. **Rebuild terrain from source** reruns the site build. **Load options file edited in QGIS** imports a saved options GeoPackage as the draft and is disabled when there is none. **Prepare for Studio** appears when a project needs it (see below).

### Reconnect screen

Studio talks to the launcher with a private, per-launch session. If the page has no valid session, for example after the launcher restarted or you opened `127.0.0.1:8765` in a new tab, Studio shows **Reconnect to Studio** instead of an empty library. Your projects are safe on this computer. Open **SlopePack Studio.command** again, or use the URL that `uv run slopepack studio --no-open` prints, to continue. The screen **Studio isn't running** means the launcher itself cannot be reached. Start it again and reload.

### Projects built with the command line

Studio lists any folder under the library that has a `project.yaml`. A lot built only with the command line is marked **Made with the command line** and shows **Prepare for Studio**. Select it to run the `adopt` job. It makes no network call and changes no source data. It requires a current accepted clip, derives surfaces if needed, builds the site preview and records the accepted-surface fingerprint that delivery needs. Without it, delivery fails with `stale_surface`. It never runs by itself. Adopting resets scan alignment, fused-surface state and QA results, and leaves checks unconfirmed until you run them. If the clip is missing or stale, the lot is unchanged and Studio asks you to rebuild the terrain. See [ADR 0020](adr/0020-adopt-cli-lots.md).

Store a verified federal observation bundle under the lot’s `observations/` folder to retain the paired DTM, DSM and height difference when Studio regenerates its preview. The CLI can build this local bundle with `slopepack surfaces --lot LOT --output LOT/observations` on a compatible HRDEM lot.

## Jobs, local storage and recovery

Projects live under `lots/` unless the launcher specifies another root. Studio discovers existing CLI projects by `project.yaml` and reads valid saved options. Use **Archive** to take a project out of the active list and **Show archived** to restore it. Each lot's `.studio/` holds the job history, draft, private uploads, previews and delivery snapshots. Studio leaves the canonical CLI `pack/` to the CLI. Make backups of private lots and keep uploads and alignment previews local.

Cancellation is checked at engine step boundaries. If a job is interrupted, restart Studio before retrying or using the CLI on that lot. A previous delivery remains available in history. For changes made directly to an options GeoPackage, close any external editor, then use **Import existing options file** from Design before continuing. For externally regenerated terrain, rebuild or refresh the Studio site before export.

The default service listens only on loopback. `--no-open` prints a private, per-launch browser URL. Keep it local. Studio generates files locally. If a static host is used later, access and expiry must cover the HTML and all sidecars. Scan-derived sharing is disabled pending a sanitization review.

See the [approved Studio scope](STUDIO_V0.md) and [release evidence](verification/STUDIO_V0_REPORT.md).

## Place a scan against the site map

Build the viewer and generate a private standalone page from an existing lot
pack. Open the generated HTML directly in your browser.

```sh
npm run build --prefix viewer
uv run slopepack scan-workspace --lot LOT --output LOT/place-scan.html
```

Choose a local PLY point cloud. Start in **Plan view** to move or turn the
scan, then use **3D view** to check height and tilt. Use the handles or enter
the pivot’s projected easting, northing and elevation. Heading increases
clockwise from grid north. The scale applies uniformly. The pivot starts at
the lower centre of the displayed scan bounds. Select **Draw through terrain**
to inspect points that sit below the current map surface.

The browser loads at most 400,000 display points from the file and keeps
the source PLY local. Save the placement JSON and restore it after reopening
the same PLY on the same site coordinate frame. The draft records the scan
checksum and pivot transform. The measured alignment and terrain fusion
workflow continues to require metric scale, gravity alignment and confirmed
controls.

Use **Terrain comparison** to color scan points by their vertical distance
to the displayed terrain triangles. Green points fall within the selected
tolerance, amber are above, and blue are below. Grey indicates that the
terrain quad is inferred or lacks data. **Show only near-terrain points**
isolates the overlap band. Counts describe displayed points, including
walls, vegetation and snow. Confirm a placement against known features
and independent measurements.
