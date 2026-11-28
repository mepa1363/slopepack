# 0014: Backyard exploration in the existing pack frame

Status: accepted (2026-11-27).

The optional `exploration.json` uses the local east and north metres defined in ADR 0005.
Its deck start is the midpoint of the near edge. A unit vector points along the platform.
Packing checks the full footprints and route against the source parcel and roof polygons.
The hybrid has its own depth limit so it leaves the lower play area and route open. Draft
dimensions come from the layout's named design source and date.

The level platform starts at the modeled ground height at its near-edge midpoint. The
viewer uses the existing bilinear sampler and CGVD2013 heightfield for that value and the
section. It reports the signed vertical difference between the deck top and the ground at
the far end of the centreline. Both sampled values have terrain provenance. A missing
sample leaves the difference unknown. The value conveys model geometry at one point.
Field, structural and play-safety checks remain unknown.

The offline browser regression uses a plane that drops 0.25 m per metre north. A platform
projecting north reads 1 m at 4 m and 2 m at 8 m. The measurement at the same terrain
coordinate stays constant through a design edit and return to Today. The separate level
platform and grade-following overlays leave the original buffer and terrain mesh intact.
