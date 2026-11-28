# Reproduce the research

The frozen inputs include only small licensed public park clips. A fresh offline reconstruction needs the pinned SlopePack source, installed Python dependencies and verified PROJ grids. It needs no private property record, purchased dataset or external inference. Use a separate work directory and a copy of this research folder if regenerating evidence. Experiment programs write into the folder containing their parent directory.

## Environment and offline run

Use SlopePack commit 6a5d7c406593f9524a8841197a843784495a06d9. From an existing clone containing that commit, set RESEARCH to the absolute location of a copy of calgary-fusion. The first dependency and grid installation requires network access. The measurements were taken on arm64 macOS. Keep elapsed-time metrics separate from deterministic geometry hashes.

```sh
WORK=$(mktemp -d)
git archive 6a5d7c406593f9524a8841197a843784495a06d9 | tar -x -C "$WORK"
cd "$WORK"
uv sync --locked --extra scan
uv run python -m slopepack.grids fetch
uv run --with 'matplotlib==3.10.8' python "$RESEARCH/experiments/reconstruct.py"
uv run --with 'matplotlib==3.10.8' python "$RESEARCH/experiments/controlled.py"
uv run --with 'matplotlib==3.10.8' python "$RESEARCH/experiments/verify.py"
uv run pytest -q tests/test_fuse.py tests/test_qa.py tests/test_grids.py
```

The numerical outputs in verification.json are decoded from exported assets. Existing fusion and QA tests exercised 25 cases in the original run. The controlled hillside uses no noise, an analytic grade and an explicit step. Its coordinates are local engineering metres without an actual geographical origin. Its exact-surface probes exclude the undefined vertical edge.

## Optional free reacquisition

The public collection scripts use HTTPS and command-line GDAL with the OpenFileGDB driver. Allow several GB for the municipal source archives, expanded geodatabase, federal footprint file and COPC cache. The City ATS data downloads are large even for one study window. A streaming implementation should prioritize range requests where the source supports them. The first script uses the official park polygons, fresh STAC asset discovery and point-cloud tile index. The supplement freezes the separate federal building feed, tree identity and regional metadata. Catalogue changes can produce different results.

```sh
CACHE=$(mktemp -d)
uv run --with 'laspy[lazrs,requests]==2.6.1' python "$RESEARCH/experiments/acquire.py" "$CACHE"
uv run --with 'laspy[lazrs,requests]==2.6.1' python "$RESEARCH/experiments/supplement.py" "$CACHE"
uv run --with 'matplotlib==3.10.8' python "$RESEARCH/experiments/reconstruct.py"
uv run --with 'laspy[lazrs,requests]==2.6.1' --with 'matplotlib==3.10.8' python "$RESEARCH/experiments/returns.py" "$CACHE"
uv run --with 'matplotlib==3.10.8' python "$RESEARCH/experiments/controlled.py"
uv run --with 'matplotlib==3.10.8' python "$RESEARCH/experiments/verify.py"
```

## Reading the files

- Each park has eight full-resolution GLBs for combinations 01–07 and 09, clipped to the study window. A mode with no supporting objects can legitimately be identical to the base. The absent 08 is the unavailable homeowner capture. Open 09-semantic.glb first in a local glTF viewer. Ground is tan, buildings brown and canopy green. The intermediate 03 contains distinct ground and outer surfaces. Colours are diagnostic.
- The binary GLBs embed semantic names, local origin and axis convention. World coordinates in EPSG:2955/CGVD2013 are recovered as origin easting plus X, origin northing minus Z, and origin height plus Y. Meshes lie between valid cell centres and can stop half a sample inside the nominal edge. The PLY is local east/north/up metres and includes every clipped point with its original class. The native clips and full height grids remain separately available.
- The scene manifest links per-object provenance and retained source IDs. The aligned NPZ contains the authoritative production terrain crop and status mask, DSM, signed normalized heights, City–federal terrain difference, canopy, independent source roof outline mask, City roof envelope samples and the unfilled 25 cm ground-return grid. “Independent source” here describes a distinct product, not survey ground truth.
- Each input folder contains original-resolution raster windows, a native CGVD28 City 2 m window, individual projected tree records, clipped crown/roof footprints, complete City building face coordinates in native 3776/CGVD28, clipped federal building attributes and the original COPC XYZ/class and supplemental return attributes. Projected vector JSON uses EPSG:2955 unless explicitly noted for building faces. The source receipts give AOI, flight project, WKT and asset links.
- Open the views, differences and returns boards in evidence. They use measured geometry. The intensity images show the uppermost usable returns per 25 cm cell with a percentile intensity stretch; the sensor files contain no RGB channel. Multiple-return counts can be high over canopy. The OGL attributions in the source inventory should travel with derived files.
- Native City grid shifts include GSD95 legacy uncertainty. The 2 m City export is normalized on a 2 m EPSG:2955 grid; source comparisons also sample it on the federal 1 m grid. Increasing the sample count in that comparison adds no native detail. Union/intersection masks and footprint agreement use nominal 1 m cell centres. Offsets in the sensitivity test are whole-cell shifts, zero-padded at the boundary.
- Reproducing cold acquisition or the historic City 20 cm residential path requires the corresponding external materials and permission. The study acquisition script deliberately accepts only its two declared public park sites. For an approved residential project reuse the private product lot workflow, including slopepack fuse with scan/metadata/checkpoints and slopepack qa. Keep the identities and field data in the authorized private project rather than this public benchmark.
