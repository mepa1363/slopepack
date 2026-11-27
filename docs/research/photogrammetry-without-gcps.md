# Photogrammetry without ground control: state of the art and a slopepack input path

Research date and access date for every source: 2026-11-26. Citations are `[S#]` and resolve to the source list at the end (URL, version or date the source describes). "Derived" means my own arithmetic on a cited number, not a number from the source. Anything I could not confirm from a primary source is in the final section.

## Summary (recommendation first)

1. **Add one input path: a directly georeferenced RTK or PPK drone block (nadir plus oblique, per-flight self-calibration), ingested as a `photo_dsm` source by `fuse`, validated by `qa`.** Do not build processing into slopepack in v0. Ingest a GeoTIFF DSM and a LAZ cloud plus a small metadata sidecar (software and version, calibration mode, camera accuracy values, height datum).
2. **Realistic accuracy with a Mavic 3E class RTK drone and no GCPs is 3.5 to 4 cm horizontal and 4 to 7.5 cm vertical RMSE, not the 1 to 1.5 cm in the spec sheet.** Independent peer-reviewed numbers: RTK 3.7 cm H / 7.5 cm V and PPK 3.5 cm H / 7.1 cm V, 9 checkpoints [S6]; 4.7 cm vertical with an oblique self-calibration strip and Metashape [S9]. A 10 cm at 95% target needs RMSE_z of roughly 5 cm or better if errors are near-normal (derived, see section 7). That is borderline, so plan for a documented z-offset step.
3. **The dominant vertical error is a near-constant offset plus calibration (focal length) doming, not noise.** A vendor test found one run over-elevated by about 6 in (15 cm) while scatter was small [S7]. Peer-reviewed work found fixed factory calibration gave up to 3x worse vertical RMSE than per-flight free calibration with an oblique strip [S9], and RTK-only blocks can show offsets of "several meters" in bad configurations [S10].
4. **Heights: HT2 models are CGVD28, not CGVD2013.** I could not find any "HT2_2018". The CGVD2013 geoid is CGG2013a [S13]. Keep drone heights ellipsoidal (NAD83(CSRS)) and convert once, in slopepack, with PROJ and the NRCan grid. Never let the photogrammetry software pick a geoid.
5. **Important repo finding: the City of Calgary 20 cm DEM is CGVD28, EPSG:3776, +/-5 cm at 95% on flat hard surfaces, lidar flown 2022-05-26 to 30** [S16]. HRDEM is CGVD2013 with vertical accuracy stated as under 50 cm (lidar) [S14, S15]. Mixing them without a CGVD28 to CGVD2013 conversion will trip the datum guard, as it should. This answers the SPEC open item on City EPSG and datum.
6. **Learned feed-forward models (VGGT, DUSt3R, MASt3R, MapAnything, Depth Anything 3) are not accurate enough for a 10 cm target.** On aerial blocks at about 2 cm GSD they gave 0.4 to 2.5 m accuracy against COLMAP's 0.09 to 0.15 m [S21]. VGGT's scale is training-normalized, not metric [S22]. Use them, at most, to rescue image registration, then refine with classical bundle adjustment. Gaussian splatting and NeRF look good but have lower geometric accuracy [S25, S26]. Marble makes no metric claim [S28, S29].
7. **Phone-only capture is metric only if it carries metric poses (ARKit/LiDAR).** iPhone 14 Pro LiDAR gave 0.10 to 0.17 m vertical RMSE on rough terrain with control every 20 m [S19]. ARKit drift outdoors was 2.0 m over 514 m in one benchmark [S20]. That is far from 10 cm over a lot unless the walk is short and closed.
8. **Keep the 4-parameter rule honest by making scale and gravity an upstream, documented, measured step, never a fit.** If scale or tilt is unknown, add a `scale` step that sets scale from at least two taped baselines and levels the model from the phone gravity vector or level-surveyed points, records their sigma, and hands `fuse` a metric, gravity-aligned input. Never estimate scale against HRDEM (1 m, under 50 cm vertical) or the footprint (about 2 m).
9. **Validate against the lot checkpoints on hard surfaces only, stratified by surface and slope, report signed bias, RMSE_z, max, and n.** With "a handful" of checkpoints the 95th percentile is just the maximum; say so in `qa.json`. Use the City DEM on hard surfaces as a second, denser check after datum conversion, remembering it is from 2022 and bare-earth.
10. **Tool fit:** Metashape Professional 2.3.2 (Python module, rolling-shutter option, per-camera accuracy, LAZ/GLB export) is the most defensible processor. ODM 3.6.0 is the open option but is AGPL-3.0 and its `--gps-accuracy` defaults to 3 m. COLMAP is BSD and now includes the GLOMAP global mapper. Pix4D and RealityScan are workable but I could not verify their current terms from primary pages.

---

## 1. Direct georeferencing (RTK / PPK drones)

### 1.1 What the manufacturers claim

- **DJI Mavic 3 Enterprise RTK**: RTK fix horizontal 1 cm + 1 ppm, vertical 1.5 cm + 1 ppm. The specs page states no photogrammetric absolute accuracy figure. Wide camera is 4/3 inch, 20 MP, with a mechanical shutter (8 to 1/2000 s). Software updates were guaranteed until 2024/12/31 [S1]. The 1 cm + 1.5 cm figures are positioning accuracy of the camera station, not accuracy of the DSM.
- **DJI Zenmuse P1** (on Matrice 300/350 RTK): absolute accuracy horizontal 3 cm, vertical 5 cm, but only "using Mapping Mission at a GSD of 3 cm and flight speed of 15 m/s" with 75% front and 55% side overlap. Full-frame 45 MP, mechanical shutter to 1/2000 s [S2]. This is the only DJI photogrammetric accuracy claim I could confirm from a primary page.
- **Phantom 4 RTK**: I could not retrieve its spec numbers from a DJI page. Not cited here.

### 1.2 What independent evaluations measured

| Study | Drone / setup | No-GCP result |
| --- | --- | --- |
| Arkali and Atik, ISPRS 2025 [S6] | Mavic 3E, 70 m AGL, 15 m/s, 1,053 images, 9 checkpoints, RTK and PPK | RTK 3.7 cm H, 7.5 cm V. PPK 3.5 cm H, 7.1 cm V. |
| Goncalves et al., ISPRS 2025 [S9] | Mavic 3M RGB, Metashape, GSD 3.1 cm, 26 checkpoints, one oblique strip for calibration | X 2.8, Y 2.4, H 4.7 cm. With GCPs H 2.9 cm. |
| Niu et al., ISPRS Annals 2024 [S11] | Phantom 4 RTK, 71 checkpoints | Z RMSE 5.58 cm (X and Y not on the abstract page). |
| Przybilla et al., ISPRS 2020 [S10] | Phantom 4 RTK, Matrice 210 RTK, several blocks | Height errors up to about 30 GSD without any GCP in bad cases. With one central GCP, systematic height deviations dropped to about 15 to 30 mm. Reference-building case: under 4 cm in nadir and 45 degree flights, up to 30 cm height without RTK. |
| DroneDeploy white paper (vendor run), 2022 flights [S7] | M3E RTK, 120 and 200 ft AGL, 14 checkpoints | XY average under 1 in, worst 1.45 in (3.7 cm, derived). Z a little over 2 in on average (about 5 cm, derived). One run over-elevated about 6 in (15 cm, derived), checkpoint errors 5.1 to 7.6 in. |

Reading across these: **plan on about 4 cm horizontal and 5 to 7.5 cm vertical RMSE, with a possible constant vertical bias of up to about 15 cm that a single vertical shift removes.** The DroneDeploy author's own fix is exactly that (an "Elevation Calibration" that shifts all heights) [S7]. Przybilla also shows a single well-placed GCP removes the systematic height error [S10]. Two caveats: the Mavic 3E studies each used a single site and 9 to 14 checkpoints; and the vendor study is not independent.

The Mavic 3E PPK result was only slightly better than RTK (7.1 vs 7.5 cm vertical) [S6]. PPK matters more when the RTK link is poor, and DJI frames it as a backup that "can offer even higher accuracy" with no numbers [S5].

### 1.3 Base station, CORS and CSRS-PPP

- DJI's PPK workflow (page dated 2025-05-15) accepts a D-RTK 2 or D-RTK 3 base or a third-party base or CORS file. The base is entered as WGS84 with ellipsoidal height. DJI advises against a baseline over 20 miles for photogrammetry and a flight of at least 10 to 15 minutes. Required drone files are `.nav`, `.obs`, `.bin`/`.rtk`, and `.mrk`. The page does not discuss geoids [S5].
- DJI's Terra page says live NTRIP services (Topnet Live, SmartNet, VRS) can feed the drone, and D-RTK 2 base initialization is needed "for high global accuracy such as survey work" [S3].
- **Do not use kinematic PPP for the drone track.** Arkali and Atik ran CSRS-PPP on the non-RTK flight in kinematic mode (about 10 minutes): 62.9 cm horizontal and 65.9 cm vertical RMSE [S6].
- **Use CSRS-PPP for a static base position.** CSRS-PPP v5 was released 2025-05-14 with Galileo ambiguity resolution, and from 2026-01-11 outputs in the IGc20 frame. The page gives no centimetre accuracy numbers and does not describe NAD83(CSRS) or CGVD2013 output [S4]. I could not confirm an NRCan primary statement of static accuracy by session length (see unverified list).
- Frame hazard: the DJI base and drone use WGS84/ITRF-type coordinates, while slopepack works in NAD83(CSRS). That is a coordinate-frame and epoch conversion that needs an ADR and a test (the SPEC rule on geodetic assumptions). I did not verify the size of the shift.

### 1.4 Ellipsoidal to CGVD2013 heights

- NRCan GPS-H converts NAD83(CSRS) or ITRF ellipsoidal heights to orthometric heights using a gravimetric or hybrid geoid. With **CGG2013a, "the orthometric heights are directly integrated into" CGVD2013**. HTv2.0 gives heights compatible with CGVD28 only, and only at epoch 1997.0 ellipsoidal heights; GPS-H lists HTv2.0 for epochs 1997.0, 2002.0 and 2010.0 [S13]. A search snippet from the NRCan geoid page mentions epoch 2020 HTv2.0 grids recomputed with the v8.0 velocity grid (not confirmed on the fetched page).
- **I found no "HT2_2018" anywhere.** If a process or tool uses an HT2 grid for a CGVD2013 deliverable, it produces CGVD28-compatible heights. Treat as a red flag.
- Accuracy of the geoid itself: CGG2013 compared with GPS/levelling gave mean -15.7 cm and standard deviation 13.1 cm, and 7.3 cm after filtering systematic errors [S12]. For a 30 x 40 m lot the geoid is smooth, so this behaves as a nearly constant offset. It still goes into `sigma_v_m` for the absolute CGVD2013 height unless the offset is removed by checkpoints. Provenance should record both: "GNSS + CGG2013a" and "checkpoint-calibrated".
- Metashape defaults to ellipsoidal height input and ships only EGM96; additional geoid grids must be downloaded from Agisoft's list [S18]. I could not confirm that CGG2013a is on that list. Recommended: process in ellipsoidal heights, export, and convert in slopepack (the exact PROJ pipeline and grid choice is a decision for the ADR).
- Metashape warns that RTK/PPK camera coordinates need accuracy values entered on the Reference pane, otherwise a default of 10 m is assumed and "the value of the RTK/PPK measurements will effectively be lost" [S18]. This is a common silent failure to guard against in the metadata sidecar. Same for ODM: `--gps-accuracy` defaults to 3 m [S17].

### 1.5 Camera calibration and rolling shutter

- Vertical doming from near-parallel (nadir-only) imaging and imperfect radial distortion is the classic failure. James and Robson (2014) showed self-calibration in a nadir-only network gives wrong radial distortion and DEM error, and that adding oblique images, with flight plans given for rotary-wing UAVs, can cut DEM error by up to two orders of magnitude without control points [S23].
- Goncalves et al. (2025): over 21 flights the focal length varied by 9 pixels (SD 2.2 pixels, 0.06%). They cite that a 1 pixel focal error causes about 1 GSD systematic elevation error. Fixed factory calibration gave H RMSE 9.0 cm vs 4.0 cm free (January flight) and 6.0 vs 2.1 cm (June flight), "up to a factor of three" worse. Conclusion: recompute calibration per flight, using oblique images [S9].
- DJI's own P1 guidance (2023-07-14): calibrate with an oblique mission of more than 100 images, at least 80% frontal and 70% side overlap, at least two thirds oblique, over terrain with large height differences such as buildings or hillsides [S3]. A hillside lot with a house suits this.
- Przybilla also reports DJI cameras show "significant systematic residuals after self-calibration" and recommends the full Brown parameter set [S10].
- Rolling shutter: the Mavic 3E wide camera has a mechanical shutter [S1], so the effect is avoided there. Where an electronic shutter or a rolling-shutter camera is used, Vautherin et al. (Pix4D, 2016) showed a rolling-shutter model improves accuracy for faster flights while global shutter stays better [S24]. In Goncalves' multispectral test, uncompensated rolling shutter gave 15.4/26.4/19.2 cm (X/Y/H) vs 5.0/2.6/6.5 cm compensated [S9]. Metashape has an "Enable rolling shutter compensation" option in the camera calibration dialog [S18]. ODM has `--rolling-shutter` (default off) and a readout-time override (default 0) [S17].
- Flight altitude: DroneDeploy saw 200 ft flights about 20% more accurate than 120 ft on average, and says that is not a general rule [S7]. Do not treat lower as better.

### 1.6 Oblique and cross-hatch patterns

Evidence for them as an accuracy measure is strong for vertical error (sections 1.5 and 7). The DJI P1 recipe and the James and Robson mitigation are the two primary references [S3, S23]. I did not find a primary study that isolates "oblique vs nadir" for the Mavic 3E specifically.

---

## 2. Non-RTK consumer drones and phone photos

- **Non-RTK consumer drones**: DroneDeploy says the Air 2S and non-RTK M3E "give elevation values that could be considered arbitrary" in absolute Z. Their non-GCP, non-RTK maps are not usable for absolute height [S7]. I treat these as relative-only inputs.
- **Gravity and IMU priors**: ARKit uses visual-inertial odometry, and `worldAlignment` can set the world origin and orientation relative to real-world gravity [S19b]. Apple's page makes no accuracy claim. So gravity alignment is a documented capability, but its tilt error is not specified by Apple.
- **ARKit tracking accuracy (independent)**: Kim et al. (Sensors, 2022) against motion capture: relative pose error about 0.02 to 0.04 m/s and final drift 0.02 to 0.26 m on 50 to 69 m shapes. In real environments, final drift error was 0.79 m over 145 m (corridor), 0.14 m over 84 m (hallway), 2.01 m over 514 m (outdoor campus), 2.68 m over 3,052 m (roads). Dividing, that is about 0.5%, 0.17%, 0.39% and 0.09% of path length (derived). The paper reports no quantitative scale metric but says scale and orthogonality were "well maintained" indoors [S20].
- **iPhone LiDAR outdoors**: Krauskova et al. (Sensors, 2025), iPhone 14 Pro and 3D Scanner App, steep, rocky, vegetated stream bed, Trimble R12i GNSS and total station references. Vertical RMSE 0.16 m (mean -0.05 m, max 0.56 m) with control about every 20 m; 0.099 m on a forest road; 0.110 m on individually aligned cross profiles, positional 0.115 m. Reliable to about 60 to 70 m of scan length. Leaves hid a retention-structure edge; retention structures showed up to about 0.20 m deviation in complex or vegetated areas [S19].
- **Scale from known baselines**: Metashape supports scale bars (and can build a DEM for "scaled" projects using at least one scale bar), and reports per-bar estimated distance and error [S18]. A scale bar fixes scale only. It does not fix tilt, so a gravity or level reference is also needed.
- **Derived scale arithmetic**: scale error equals baseline error over baseline length. A 5 mm taped error over 10 m is 0.05%, which is about 2 cm over 40 m. A footprint with about 2 m uncertainty across a 12 m wall would give 17% scale error, so footprints cannot set scale. A tilt of 0.1 degrees across 40 m is about 7 cm of height (40 m x tan 0.1 degrees). Tilt must be known to well under 0.1 degrees for a 10 cm target.
- **Stereo rigs**: I found no primary accuracy evidence for phone stereo rigs, so I make no claim.

---

## 3. Control-free alignment against existing data

What the reference data can and cannot do:

| Reference | Stated vertical quality | Datum | Use in alignment |
| --- | --- | --- | --- |
| HRDEM 1 m DTM | "under 50 cm" for lidar-derived [S15]; the spec says "generally ... better than 1 m" and per-project accuracy sits in project metadata [S14] | CGVD2013 (EPSG:6647), NAD83(CSRS) UTM [S14] | Gross-error check only (blunders, datum or geoid mistakes). Too coarse to fix a centimetre bias. |
| City 20 cm DEM | +/-5 cm at 95% on flat, hard surfaces, 200+ surveyed points; 25 pts/m2; lidar flown 2022-05-26 to 30; bare-earth; interpolated under buildings, dense vegetation and bridges [S16] | **CGVD28**, geoid GSD95, EPSG:3776 (3TM NAD83 114W, NAD83 original) [S16] | Best dense reference on driveways, sidewalks, roads. Needs a CGVD28 to CGVD2013 conversion, and is 4 years old (new walls and regrading are not in it). |
| Building footprints | about 2 m horizontal (SPEC) | n/a | Heading and gross position sanity check only. Cannot constrain a 5 cm model. |
| Parcel polygon | legal, not surveyed in this task | n/a | Context only. |

Method notes:

- DEM-to-DEM co-registration: the standard analytic approach is Nuth and Kaab (2011), which solves a 3D shift from the relation between elevation difference, slope and aspect over stable terrain [S27]. It needs slope and aspect diversity on stable ground. A 30 x 40 m lot with a hillside has some slope diversity, but much of the lot is vegetated or changed, so the horizontal shift will be weakly constrained. The vertical shift is well constrained on flat hard surfaces.
- Point-to-plane ICP on hard surfaces is the SPEC's scan-fit approach. For the drone DSM the sensible use is 1 to 3 translation parameters only (z first). Heading comes from GNSS and should not be fitted.
- In the Wu et al. aerial evaluation, even the authors align outputs with ICP plus a similarity transform that includes scale to a hybrid TLS/MVS reference (reference point cloud accuracy 6.7 to 8.8 cm) [S21]. That is the opposite of the slopepack rule, which is exactly why those results show what the models could achieve when scale is handed to them.
- Limits: a DEM from 2022 cannot validate a 2026 retaining wall; vegetation makes the photo DSM higher than the bare-earth DEM; the two DEMs are different realizations of vertical datum; and a reference with +/-5 cm at 95% (about 2.55 cm one-sigma if near-normal, derived) adds to the comparison scatter. If the photo DSM has 4 cm sigma, expect about 4.7 cm sigma in the difference (derived).

---

## 4. Newer methods: which give metric geometry

| Method | Metric scale? | Geometry evidence | Verdict for slopepack |
| --- | --- | --- | --- |
| **VGGT** (CVPR 2025, arXiv 2025-03-14) [S22] | No. Training targets are normalized by the mean distance of points to the origin and the first camera is the reference frame [S22]. | On aerial blocks (about 2 cm GSD, 829 images) accuracy 0.54, 0.71, 0.72 m vs COLMAP at full resolution 0.086, 0.088, 0.114 m at 70% overlap [S21]. Code is commercial-friendly, but only the newly released checkpoint is licensed commercially; "VGGT-Omega" released 2026-05-18 [S30]. | Pose initialization or registration rescue only. |
| **DUSt3R** (arXiv 2023, v3 2024-12-02) [S31, S32] | Not stated as metric | 0.66 to 2.1 m in the same test [S21]. CC BY-NC-SA 4.0 [S32]. | Not usable commercially. |
| **MASt3R** (arXiv 2024-06-14) [S33] | The DUSt3R README describes MASt3R as having "metric pointmaps" [S32] | 0.43 to 1.16 m in the same test [S21]. Over 3 hours for 100 images in another aerial test [S34]. | Not usable. |
| **MapAnything** (arXiv 2025-09-16, v3 2026-01-23; 3DV 2026) [S35, S36] | Yes: "metric 3D geometry"; can take intrinsics, poses, depth, and a flag `is_metric_scale` (assumed true if absent) [S35, S36]. Code Apache-2.0; default weights CC-BY-NC 4.0; an Apache-weights variant exists [S36]. | No terrain accuracy figures in the sources I read. | Promising for metric priors, unvalidated. A test candidate, not an input. |
| **Depth Anything 3** (arXiv 2025-11-13) [S37] | Not stated on the abstract page | Authors claim +44.3% pose and +25.1% geometry over VGGT on their own benchmark [S37]. | Unvalidated for terrain. |
| **MegaSaM** (arXiv 2024-12-05) [S38] | Not stated | Aimed at casual dynamic video, no terrain evidence. | Not relevant. |
| **COLMAP / classical MVS** | Needs external scale | Li et al. (2026): COLMAP "reliable and geometrically consistent"; DUSt3R and VGGT competitive but with relatively large residuals in challenging scenes [S34]. | The accuracy baseline. |
| **3D Gaussian splatting, 2DGS** | No (scale comes from the SfM poses) | Li et al. 2026: geometric accuracy "somewhat lower" than photogrammetry, gap larger for small or low-resolution datasets [S25]. Fadilah et al. 2026: "rendering quality and geometric accuracy are not correlated" [S26]. 2DGS is designed for better surfaces but reports no terrain evidence [S39]. | Visualization only, never for volumes or wall heights. |
| **NeRF** | No | Evaluated alongside 3DGS in UAV work; I could not confirm numbers from a primary page (see unverified). | Same as 3DGS. |
| **World Labs Marble** (GA 2025-11-12) [S28, S29] | No claim. Docs list only pixel, splat and triangle counts; default coordinate system OpenCV [S29]. | Generative: text, image, video or coarse layout in; splats and meshes out. Intended for creative and game use. Collider mesh 100 to 200k triangles is "coarse mesh optimized for simple physics" [S28, S29]. | Reject for any measured number. Could only ever be marked `designed`, never `measured`. |

Summary: only classical SfM/MVS (Metashape, COLMAP, ODM, Pix4D, RealityScan) with metric constraints from GNSS or measured baselines deliver trustworthy metric geometry at this tolerance. Feed-forward models are a faster alternative for sparse, low-resolution data and complement rather than replace SfM and MVS, in the words of Wu et al. [S21].

---

## 5. Tools, licences and formats for a CLI pipeline

| Tool | Version described | Licence | CLI / API | Notes for slopepack |
| --- | --- | --- | --- | --- |
| **Agisoft Metashape Professional** | 2.3.2 installer; manual 2.3 [S18, S40] | Commercial. Node-locked (rehostable) or floating (Professional only), licence not time-limited, 12 months support, free updates within 2.x [S41]. List price not on primary pages (reseller figures unverified). | Python 3 module for stand-alone use [S18, S40]. Standard edition lacks some Python API commands and DEM/orthomosaic features [S18]. | Rolling-shutter option, per-camera accuracy, scale bars, ellipsoid or geoid heights, export LAS/LAZ/COPC/E57, GLB, OBJ, GeoTIFF DEM [S18]. Best-evidenced processor in the studies above [S9, S10]. |
| **OpenDroneMap (ODM)** | docs 3.6.0 [S17] | AGPL-3.0 [S42] | Docker or `run.py`, many flags [S17, S42] | Outputs: georeferenced LAS (`--pc-las`), DSM/DTM GeoTIFF (`--dsm`, `--dtm`), textured OBJ, PLY mesh, orthophoto. `--geo` for camera positions, `--gcp`, `--rolling-shutter`, `--gps-accuracy` default 3 m, `--force-gps` [S17, S42]. Vertical datum handling not described in the sources read. Ask counsel before linking AGPL code; running it as a separate process is a legal question I did not research. |
| **COLMAP** | docs 4.3.0.dev0 dated 2026-11-26 [S43] | New BSD [S44] | CLI incl. `model_aligner`, `pose_prior_mapper`, `global_mapper`, `rig_configurator` [S43] | Global mapper "depends on reasonably good focal length priors" [S43]. No built-in rolling shutter or vertical datum support in the docs I read. |
| **GLOMAP** | repo archived 2026-03-09 [S45] | BSD-3-Clause [S45] | Reads COLMAP database | "No longer maintained and ... fully migrated to COLMAP" as its global mapper [S45]. Use COLMAP's `global_mapper`. |
| **OpenSfM** | mapillary repo archived [S46] | BSD-style (BSD-2-Clause in sidebar) [S46] | Python | Points to a newer OpenSfM/OpenSfM repo; its status not verified [S46]. |
| **Pix4D (PIX4Dmatic, PIX4Dmapper)** | PIX4Dmatic 2.0 unification 2026-01-05 [S47] | Commercial, subscription and one-time licences, price increase in 2026 [S47] | Not verified | Pricing and feature claims came from search snippets only. |
| **RealityScan (ex-RealityCapture)** | 2.x | Free for individuals and businesses under USD 1M revenue in the last 12 months; USD 1,250 per seat per year above that [S48] | CLI documented by Epic; I could not read that page | Check the revenue threshold against the owner's employer before use. |

Formats to ingest: **GeoTIFF DSM** (ODM, Metashape), **LAS/LAZ** (ODM `--pc-las`; Metashape LAS, LAZ, COPC.LAZ, E57), **OBJ** (ODM textured, `odm_textured_model_geo.obj`), **PLY** (ODM mesh; Marble splats), **GLB** (Metashape binary glTF; Marble meshes) [S17, S18, S29, S42]. Record in the sidecar: CRS, height type (ellipsoidal or orthometric and which model), software and version, calibration mode, accuracy values given to the bundle adjustment, checkpoint report.

---

## 6. Published failure modes on small residential lots

- **Vegetation**: Krauskova saw dense canopy and steep slopes push horizontal errors above 1 m, leaves hid a retention-structure edge, and errors up to about 0.20 m on structures in vegetated areas [S19]. Photogrammetry sees the canopy top; HRDEM and the City DEM are bare-earth with interpolation under dense vegetation [S14, S16]. Compare only on hard surfaces and mark everything else `inferred`.
- **Flat hard surfaces and homogeneous texture**: HRDEM spec notes open water, vegetation and homogeneous terrain cause voids or artifacts in satellite-derived data [S14]. I did not find a primary source on photogrammetric failure on fresh snow or shadows for residential lots. This is general knowledge, listed as unverified.
- **Vertical walls and retaining walls**: a 2.5D DSM cannot represent a vertical face. Przybilla reports oblique flights are what recover such geometry and calibration [S10]; DJI's oblique recipe says to use terrain with large height differences such as buildings [S3]. Wall heights should come from the point cloud, not the raster, and DSM cells at wall edges should be `inferred` with a wider sigma.
- **Doming and tilt**: nadir-only blocks produce domes; a single GCP in a block with only RTK produces a tilt, not a fix [S10, S23].
- **Poor RTK fix**: DroneDeploy noted a mediocre RTK connection increases Z error more than XY. DJI says photos without a fixed flag (status 50 in the MRK) should not be used directly for mapping [S3, S7]. Add a fix-ratio check to the sidecar.
- **Metashape default accuracy**: unset camera accuracy (10 m default) silently discards RTK/PPK value [S18].
- **Datum mix-ups**: HT2 vs CGG2013a, CGVD28 City DEM vs CGVD2013 HRDEM, WGS84 vs NAD83(CSRS) base coordinates (section 1.3 and 1.4).
- **Phone**: ARKit drift grows with path length [S20]; Apple developer-forum users report static-origin drift on LiDAR iPhones on iOS 26.4 and later, which is user-reported, not Apple-acknowledged (unverified) [S49].

---

## 7. Recommendation for slopepack

### 7.1 Which input path to add

Add `photo_dsm` as a first-class input to `fuse` (and to `qa`), alongside the phone scan.

- **Primary path (accuracy)**: RTK or PPK drone, nadir block plus an oblique or cross-hatch set, per-flight self-calibration including oblique images, Metashape (or equivalent) with RTK/PPK accuracy entered per camera, processed in ellipsoidal heights, exported as GeoTIFF DSM (2 to 5 cm) and LAZ in EPSG:2955.
- **Secondary path (no RTK or phone only)**: accepted only after the `scale` step in 7.3, and always `status: inferred` or `user-confirmed`, never `measured`, unless checkpoints validate it.
- `fuse --photo-dsm dsm.tif --photo-cloud cloud.laz --photo-meta photo.json`. Refuse if the sidecar lacks a height datum, a calibration mode or accuracy values (matches the "fail loudly" rule). Convert ellipsoidal to CGVD2013 in slopepack with PROJ and the NRCan CGG2013a grid and record the grid name and version in provenance. Do not accept HT2 grids for CGVD2013.
- Merge: photo DSM supersedes DEM only where the source mask says hard surface or measured; elsewhere keep DEM and mark photo cells `inferred` (vegetation, under eaves, walls).
- Because the City DEM is CGVD28, `dem --source city20` and `clip` must convert CGVD28 to CGVD2013 explicitly (NRCan conversion grid) or refuse. This directly affects the SPEC test "HRDEM vs City 20 cm, lot-001" [S16]. Add the ADR: "City 20 cm DEM is CGVD28, EPSG:3776".

### 7.2 What `qa` should validate on the lot checkpoints

Target from the SPEC: 10 cm at 95%.

- Report per checkpoint: signed dz, dxy; and summary: n, mean (bias), RMSE_z, SD, max |dz|, and an empirical 95% only when n is large enough. With "a handful" (say 6 to 10), the sample 95th percentile is essentially the maximum, so report max |dz| and a normal-theory bound (mean removed, 1.96 x RMSE_z; the 1.96 factor is the usual NSSDA convention, not verified from a primary document here). **10 cm at 95% implies RMSE_z of about 5.1 cm (derived).** Published Mavic 3E results of 4.7 to 7.5 cm vertical RMSE sit right at that limit [S6, S9, S11].
- Stratify by surface (hard, lawn, bed, near wall), by slope, and by distance from the nearest control or footprint edge. Checkpoints on slopes mix horizontal and vertical error: a horizontal error of 3.7 cm on a 30% slope adds about 1.1 cm of apparent dz (derived).
- Use independent checkpoints. If any tape/level point is used to estimate the dz offset, hold out others. With a handful, use leave-one-out and report both calibrated and uncalibrated numbers.
- Second, denser check: City DEM on hard surfaces after datum conversion; report mean and RMS of the difference as the SPEC says. The DEM is +/-5 cm at 95% (flat, hard) and from 2022 [S16].
- Gross-error check against HRDEM: flag at differences far above its stated under-50 cm vertical accuracy [S15].
- `sigma_v_m` for photo cells: start from the measured RMSE_z on checkpoints (status `measured`, `sigma_from: measured`); until then use an assumed 0.075 m (the worst published Mavic 3E vertical RMSE [S6]) with `sigma_from: assumed`. Contours: interval at least 2 x sigma (0.15 m minimum at 0.075 m sigma; the SPEC's smallest allowed interval is 0.25 m after rounding up from {0.1, 0.25, 0.5, 1.0}).

### 7.3 Keeping the 4-parameter rule honest when scale is not known

The SPEC rule (x, y, z, heading; never free scale or tilt) is valid for a phone scan that is already metric and gravity-aligned. For inputs that are not, add one documented step before `fuse`, not a relaxation inside it:

1. **`scale` step (new, upstream)**: sets scale from at least two independent taped baselines on hard ground (ideally 10 m or longer, in different directions) and sets tilt from a gravity vector logged at capture (ARKit `worldAlignment` gravity) or from level-surveyed heights at three or more non-collinear points. Store the measured values, residuals and sigma in provenance, with `status: user-confirmed`. Validate on at least one held-out baseline and one held-out height.
2. The output is then a metric, levelled model. `fuse` fits exactly x, y, z, heading to it, as written in the SPEC.
3. **Never** estimate scale or tilt by ICP against HRDEM (1 m, under 50 cm), the footprint (about 2 m), or the City DEM. They are too coarse or too old to constrain scale at 0.1%.
4. If the capture has neither a trustworthy gravity vector nor level checkpoints, mark the result `inferred` with a stated large tilt sigma, or return `unknown` for checks that need absolute grade (drainage slopes, wall heights against design levels).
5. Note: estimating scale, tilt and translation from control points is a seven-parameter similarity fit, i.e. conventional ground control. It is legitimate but it is not "control-free", and it consumes the checkpoints, so more independent checkpoints are needed.
6. For RTK or PPK blocks no fit is needed because position and heading come from GNSS. If a vertical bias is found, apply a single documented dz shift, derived from hard-surface checkpoints, record it as its own provenance step with sigma, and show uncalibrated and calibrated errors. This mirrors the vendor and peer-reviewed practice [S7, S10]. Whether a dz shift counts under the 4-parameter rule is a decision for the ADR, because that rule was written for scan fitting.

### 7.4 Suggested first experiments

1. One hillside lot with 2 flights (nadir only, nadir plus oblique) and RTK-fixed and PPK processing, per-camera accuracy set, rolling-shutter off for the mechanical shutter. Compare uncalibrated, free-calibration and dz-shifted errors against held-out checkpoints.
2. Same images through ODM (with `--gps-accuracy` set low) and Metashape; compare the DSM difference on hard surfaces.
3. Datum test: process a hard-surface patch through CGG2013a vs an HT2 grid and show the difference (SPEC-style "test that would catch the assumption being wrong").
4. Try MapAnything with known phone intrinsics and ARKit poses as a metric-prior experiment only. No production use until it meets the same checkpoint test.

---

## Number table

| Number | Value | Source | Version / date described | Type |
| --- | --- | --- | --- | --- |
| M3E RTK horizontal / vertical | 1 cm + 1 ppm / 1.5 cm + 1 ppm | S1 | DJI page, updates guaranteed to 2024-12-31 | Manufacturer claim |
| M3E wide camera | 4/3 in, 20 MP, mechanical shutter 8 to 1/2000 s | S1 | same | Manufacturer claim |
| Zenmuse P1 absolute accuracy | H 3 cm, V 5 cm at 3 cm GSD, 15 m/s, 75/55 overlap | S2 | DJI page | Manufacturer claim |
| Zenmuse P1 sensor | 35.9 x 24 mm, 45 MP, 4.4 um | S2 | DJI page | Manufacturer claim |
| DJI P1 calibration flight | over 100 images, at least 80/70 overlap, at least 2/3 oblique | S3 | 2023-07-14 | Manufacturer guidance |
| DJI PPK baseline limit | over 20 miles not recommended; flight at least 10 to 15 min | S5 | 2025-05-15 | Manufacturer guidance |
| M3E RTK, 70 m: RTK H / V | 3.7 cm / 7.5 cm | S6 | ISPRS XLVIII-M-6-2025 | Independent measurement (9 checkpoints) |
| M3E PPK H / V | 3.5 cm / 7.1 cm | S6 | same | Independent measurement |
| Kinematic PPP-AR on drone, H / V | 62.9 cm / 65.9 cm | S6 | same | Independent measurement |
| M3E RTK no-GCP, XY worst average | 1.45 in (3.7 cm derived) | S7 | DroneDeploy, flights 2022-11 to 12 | Vendor-run measurement |
| M3E RTK no-GCP, Z average | a little over 2 in (about 5.1 cm derived) | S7 | same | Vendor-run measurement |
| M3E RTK worst run offset | about 6 in (15 cm derived); errors 5.1 to 7.6 in | S7 | same | Vendor-run measurement |
| M3E study checkpoints | 14 (no-GCP maps) | S7 | same | Vendor-run |
| Mavic 3M RGB no GCP, X / Y / H | 2.8 / 2.4 / 4.7 cm, GSD 3.1 cm, 26 checkpoints | S9 | ISPRS XLVIII-2/W11-2025 | Independent measurement |
| Same, with GCPs, H | 2.9 cm | S9 | same | Independent measurement |
| Free vs fixed calibration, H RMSE | 4.0 vs 9.0 cm; 2.1 vs 6.0 cm | S9 | same | Independent measurement |
| Focal length stability | range 9 px, SD 2.2 px (0.06%) | S9 | same | Independent measurement |
| 1 px focal error | about 1 GSD vertical error (cited from another paper) | S9 | same | Independent (secondary citation) |
| Rolling shutter ICP RMSE (MS camera) | 15.4/26.4/19.2 cm uncompensated; 5.0/2.6/6.5 cm compensated | S9 | same | Independent measurement |
| Estuary checks | RMSE_XY 2.1 cm, RMSE_H 3.9 cm (9 pts); RMSE_H 4.1 cm (18 pts) | S9 | same | Independent measurement |
| RTK-only blocks, bad cases | up to about 30 GSD height error; offsets up to several m in Z | S10 | ISPRS XLIII-B1-2020 | Independent measurement |
| RTK plus 1 GCP | height deviations about 15 to 30 mm | S10 | same | Independent measurement |
| Reference building, no GCP | under 4 cm (nadir, 45 degrees); up to 30 cm height without RTK | S10 | same | Independent measurement |
| Phantom 4 RTK, no GCP, Z | 5.58 cm, 71 checkpoints | S11 | ISPRS Annals X-1-2024 | Independent measurement |
| James and Robson doming mitigation | up to two orders of magnitude DEM error reduction | S23 | ESPL 2014 | Independent simulation and field claim |
| CGG2013 vs GPS/levelling | mean -15.7 cm, SD 13.1 cm; 7.3 cm after filtering | S12 | ISG page citing Huang and Veronneau 2016 | Independent validation |
| HRDEM vertical accuracy (lidar) | under 50 cm | S15 | geo.ca page modified 2025-09-25 | Producer claim |
| HRDEM spec positional accuracy | "generally ... better than 1 m" | S14 | Edition 1.7, 2026-05-19 | Producer claim |
| HRDEM resolution rule | 1 m if ANPD at least 2 pls/m2, else 2 m | S14 | Edition 1.7 | Producer spec |
| City DEM vertical accuracy | +/-5 cm at 95%, flat hard surfaces, 200+ points | S16 | Metadata 2022 DEM, updated 2023-06-06 | Producer claim |
| City DEM density and date | 25 pts/m2; flown 2022-05-26 to 30 | S16 | same | Producer spec |
| City DEM datum / CRS | CGVD28, GSD95, EPSG:3776 | S16 | same | Producer spec |
| iPhone 14 Pro LiDAR vertical RMSE | 0.16 m (mean -0.05, max 0.56); road 0.099; profiles 0.110 | S19 | Sensors 25(19):6141, 2025 | Independent measurement |
| iPhone LiDAR reliable range | about 60 to 70 m | S19 | same | Independent measurement |
| ARKit drift (outdoor campus) | 2.01 m over 513.81 m (0.39% derived) | S20 | Sensors 22(24):9873, 2022 | Independent measurement |
| ARKit drift (corridor, hallway) | 0.79 m / 145.21 m; 0.14 m / 83.98 m | S20 | same | Independent measurement |
| ARKit RPE vs mocap | 0.02 to 0.04 m/s; FDE 0.02 to 0.26 m | S20 | same | Independent measurement |
| Feed-forward vs COLMAP (accuracy, 70% overlap) | DUSt3R 0.656/2.085/1.829; MASt3R 0.433/0.898/1.158; VGGT 0.542/0.708/0.722; COLMAP HR 0.086/0.088/0.114 m | S21 | arXiv 2507.14798 v2, 2025-10-24 | Independent measurement (authors of evaluation) |
| Input limit in that test | 512 to 518 px | S21 | same | Independent |
| Aerial test reference | about 2 cm GSD, 829 images, reference cloud 6.7 to 8.8 cm | S21 | same | Independent |
| MASt3R runtime | over 3 hours for 100 images | S34 | arXiv 2604.10246, 2026-04-11 | Independent measurement |
| DA3 vs VGGT | +44.3% pose, +25.1% geometry | S37 | arXiv 2511.10647 v1 | Author claim |
| VGGT commercial checkpoint AUC@30 Co3D | 90.37 vs 89.98 | S30 | README, release note 2026-05-18 | Author claim |
| Marble export sizes | collider 100 to 200k tris; HQ mesh about 600k or 1M; splats about 2M or 500k | S29 | World Labs docs, undated | Manufacturer spec |
| Metashape default camera accuracy | 10 m if unset | S18 | Manual 2.3 | Manufacturer doc |
| ODM `--gps-accuracy` default | 3 m | S17 | Docs 3.6.0 | Project doc |
| ODM `--dem-resolution` default | 5 cm per pixel (capped by GSD) | S17 | Docs 3.6.0 | Project doc |
| RealityScan seat price | USD 1,250 per seat per year above USD 1M revenue | S48 | licence page, undated | Vendor |
| CSRS-PPP v5 | released 2025-05-14; IGc20 from 2026-01-11 | S4 | page modified 2026-06-18 | Producer |
| Calgary CGVD28 to CGVD2013 offset | about +0.12 m | search snippet only | not fetched | Unverified (see below) |

---

## Uncertain or unverified

- **"HT2_2018"**: no such model found on any NRCan page I could read. GPS-H lists HTv2.0 for epochs 1997.0, 2002.0, 2010.0 and says HTv2.0 yields CGVD28-compatible heights [S13]. Epoch 2020 HTv2.0 grids appear only in a search snippet of the NRCan geoid page.
- **Calgary CGVD28 to CGVD2013 offset (+0.12 m)**: appeared in a search snippet attributed to an Alberta Geodetic Control fact sheet; the fact sheet returned HTTP 520 twice, so I did not read it. Also an NRCan station report snippet gave a different sign and size at one point. Use the NRCan conversion grid, not a constant.
- **NRCan statement that GNSS + CGG2013a heights do not match published CGVD2013 benchmark values exactly**: seen only in a search summary of a French NRCan PDF; the fetch returned empty. Not relied on.
- **CSRS-PPP numeric accuracy by session length** and CGVD2013 height output: the CSRS-PPP info page gave no centimetre figures [S4]. Older figures (2 h under 10 cm; 24 h 1 to 2 cm) and Emlid's "at least 4 hours" appeared only in search snippets.
- **WGS84/ITRF vs NAD83(CSRS) shift in Calgary** and the epoch handling for DJI base coordinates: not verified. Needs an ADR and test.
- **Phantom 4 RTK spec numbers** (RTK vertical and photogrammetric accuracy): DJI page returned only a title; figures from a search summary only. The Przybilla paper also quotes system specs but I could not tell which system they apply to.
- **NSSDA 1.96 x RMSE rule** for 95%: standard practice, not fetched from FGDC or ASPRS in this session.
- **Metashape**: price (reseller figures only), whether CGG2013a is on Agisoft's geoid list, and which Python API functions Standard lacks (the manual only says "some").
- **Pix4D** pricing, 2026 plan structure details and feature claims came from search snippets and one support page index; no primary page read. Pix4D rolling shutter support is documented in [S24] only for 2016.
- **RealityScan** command-line features and whether an offline installer needs a subscription: only search snippets.
- **ODM**: vertical datum and geoid handling, and AGPL implications of embedding or calling it. Not researched, and not legal advice.
- **OpenSfM**: maintenance status of the successor repository, not read.
- **COLMAP**: how `pose_prior_mapper` and `model_aligner` consume GPS, gravity or rig priors; the CLI page lists names only. COLMAP's own docs say nothing about gravity priors.
- **MegaSaM, MASt3R, Depth Anything 3 metric scale**: abstract pages did not state it; I did not read the papers' full text. MapAnything accuracy numbers on terrain: none read.
- **NeRF and 3DGS numbers**: the quantitative claims (Atik 2025 M3C2 results, Schulte et al. 2026 M3C2 SD 0.11 m for MVS) came from search summaries; the MDPI and a Springer/Nature page returned 403 or redirects. Only the qualitative conclusions of [S25, S26] were read from primary pages.
- **iPhone/iPad LiDAR cliff study (Scientific Reports 2021, +/-10 cm)** and the ISPRS 2026 handheld-scanner comparison: snippets only.
- **Apple forum reports of ARKit drift on iOS 26.4+** and the "+/-0.8% scale on LiDAR devices" post: user-reported, not Apple-acknowledged [S49].
- **ARKit/ARCore gravity-vector accuracy** (tilt in degrees): Apple's page gives no number. Needed to know whether phone gravity alone can meet the 0.1 degree budget.
- **Snow, shadows and fresh-surface failure modes** on residential lots: no primary source found; stated only as a risk to test.
- **Mavic 3E oblique vs nadir**: no primary study isolating the effect found. Evidence is from the Mavic 3M, the P1 guidance and James and Robson.
- **Whether HRDEM covers lot-001 and its project accuracy**: not checked here; it sits in the project metadata per the spec [S14].
- **Calgary CORS or NTRIP network availability and cost**: not researched.

---

## Sources

All accessed 2026-11-26. "Describes" gives the version or date of the content as shown on the page.

| ID | URL | Describes |
| --- | --- | --- |
| S1 | https://enterprise.dji.com/mavic-3-enterprise/specs | Mavic 3E specs page, updates to 2024-12-31 |
| S2 | https://enterprise.dji.com/zenmuse-p1/specs | Zenmuse P1 specs page |
| S3 | https://enterprise-insights.dji.com/blog/geospatial-solutions-faq | DJI geospatial FAQ, article 2023-07-14 |
| S4 | https://webapp.csrs-scrs.nrcan-rncan.gc.ca/geod/tools-outils/ppp-info.php | CSRS-PPP updates, modified 2026-06-18 |
| S5 | https://enterprise-insights.dji.com/blog/ppk-post-processed-kinematics-workflow | DJI PPK workflow, 2025-05-15 |
| S6 | https://isprs-archives.copernicus.org/articles/XLVIII-M-6-2025/325/2025/isprs-archives-XLVIII-M-6-2025-325-2025.pdf | Arkali and Atik, ISPRS Archives XLVIII-M-6-2025, pp. 325 ff. |
| S7 | https://go.dronedeploy.com/rs/330-JZX-744/images/Measuring%20Accuracy%20of%20the%20DJI%20Mavic%203%20Enterprise%20RTK%20using%20DroneDeploy%20Photogrammetry.pdf?version=0 | DroneDeploy white paper, (c) 2023, flights Nov to Dec 2022 |
| S9 | https://isprs-archives.copernicus.org/articles/XLVIII-2-W11-2025/103/2025/isprs-archives-XLVIII-2-W11-2025-103-2025.pdf | Goncalves, Meyer, Bio, ISPRS Archives XLVIII-2/W11-2025, 2025-10-30 |
| S10 | https://isprs-archives.copernicus.org/articles/XLIII-B1-2020/485/2020/isprs-archives-XLIII-B1-2020-485-2020.pdf | Przybilla et al., ISPRS Archives XLIII-B1-2020 |
| S11 | https://isprs-annals.copernicus.org/articles/X-1-2024/169/2024/ | Niu et al., ISPRS Annals X-1-2024 (abstract page) |
| S12 | https://isgeoid.polimi.it/Geoid/America/Canada/canada2013_g.html | ISG page on CGG2013/CGG2013a citing Huang and Veronneau 2016 |
| S13 | https://webapp.csrs-scrs.nrcan-rncan.gc.ca/geod/tools-outils/gpsh.php?locale=en | NRCan GPS-H tool page |
| S14 | https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/highresolution_hauteresolution/HRDEM_Product_Specification.pdf | HRDEM product specification, Edition 1.7, 2026-05-19 |
| S15 | https://geo.ca/initiatives/national-elevation-data-strategy/ | National Elevation Data Strategy table, modified 2025-09-25 |
| S16 | https://files-us-prod.cms.commerce.dynamics.com/cms/api/tsbgmhdjmt/binary/MA3JwR | City of Calgary 2022 Lidar DEM metadata, updated 2023-06-06 (the 2020 edition is at .../binary/MA2tu9) |
| S17 | https://docs.opendronemap.org/arguments/ | ODM 3.6.0 arguments |
| S18 | https://www.agisoft.com/pdf/metashape-pro_2_3_en.pdf | Metashape Professional manual 2.3 |
| S19 | https://pmc.ncbi.nlm.nih.gov/articles/PMC12526706/ | Krauskova et al., Sensors 25(19):6141, 2025-10-04 |
| S19b | https://developer.apple.com/documentation/arkit/understanding-world-tracking.md | Apple ARKit "Understanding World Tracking" |
| S20 | https://pmc.ncbi.nlm.nih.gov/articles/PMC9785098/ | Kim et al., Sensors 22(24):9873, 2022 |
| S21 | https://arxiv.org/pdf/2507.14798 | Wu et al., DUSt3R/MASt3R/VGGT on aerial blocks, v2 2025-10-24 |
| S22 | https://arxiv.org/html/2503.11651 | VGGT paper, submitted 2025-03-14 (CVPR 2025) |
| S23 | https://discovery-pp.ucl.ac.uk/1443475/1/esp3609.pdf | James and Robson 2014, ESPL 39(10) (used via the UCL record and search summary of the abstract) |
| S24 | https://isprs-annals.copernicus.org/articles/III-3/139/2016/ | Vautherin et al., rolling shutter, ISPRS Annals III-3, 2016 (abstract via search summary) |
| S25 | https://isprs-archives.copernicus.org/articles/XLIX-B2-2026/451/2026/ | Li et al., photogrammetry vs 3DGS, 2026-07-23 |
| S26 | https://isprs-archives.copernicus.org/articles/XLVIII-2-W12-2026/143/2026/ | Fadilah et al., 3DGS metric assessment, 2026-02-12 |
| S27 | https://tc.copernicus.org/articles/5/271/2011/ | Nuth and Kaab 2011, The Cryosphere 5 (abstract via search summary) |
| S28 | https://www.worldlabs.ai/blog/marble-world-model | Marble announcement, 2025-11-12 |
| S29 | https://docs.worldlabs.ai/marble/export/specs | Marble export specs, undated |
| S30 | https://github.com/facebookresearch/vggt | VGGT README, release note 2026-05-18 |
| S31 | https://arxiv.org/abs/2312.14132 | DUSt3R, v3 2024-12-02 |
| S32 | https://github.com/naver/dust3r | DUSt3R README, licence CC BY-NC-SA 4.0 |
| S33 | https://arxiv.org/abs/2406.09756 | MASt3R, 2024-06-14 |
| S34 | https://arxiv.org/abs/2604.10246 | Li, Vosselman, Nex, 2026-04-11 (runtime figure via search summary) |
| S35 | https://arxiv.org/abs/2509.13414 | MapAnything, v3 2026-01-23 |
| S36 | https://github.com/facebookresearch/map-anything | MapAnything README, licences |
| S37 | https://arxiv.org/abs/2511.10647 | Depth Anything 3, 2025-11-13 |
| S38 | https://arxiv.org/abs/2412.04463 | MegaSaM, 2024-12-05 |
| S39 | https://arxiv.org/abs/2403.17888 | 2DGS, v3 2025-02-22 |
| S40 | https://www.agisoft.com/downloads/installer/ | Metashape 2.3.2 downloads page |
| S41 | https://www.agisoft.com/buy/licensing-options/ | Metashape licensing options |
| S42 | https://github.com/OpenDroneMap/ODM | ODM README, AGPL-3.0 |
| S43 | https://colmap.github.io/cli.html | COLMAP CLI docs "4.3.0.dev0 (2026-11-26)" |
| S44 | https://github.com/colmap/colmap | COLMAP README, new BSD licence |
| S45 | https://github.com/colmap/glomap | GLOMAP README, archived 2026-03-09 |
| S46 | https://github.com/mapillary/OpenSfM | OpenSfM README, archived |
| S47 | https://support.pix4d.com/hc/pix4dmatic-and-pix4dsurvey-unification | Pix4D unification notice (via search result, page not read in full) |
| S48 | https://www.realityscan.com/license | RealityScan licence page, undated |
| S49 | https://developer.apple.com/forums/thread/827240 | Apple forum thread on ARKit drift (user reports; via search summary) |
