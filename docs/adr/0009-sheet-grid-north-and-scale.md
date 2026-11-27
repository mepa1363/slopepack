# 0009: Sheet grid north and scale

Status: accepted.

The PDF plan uses the pack's local EPSG:2955 metre offsets. Increasing easting goes right and
increasing northing goes up. The arrow denotes grid north. A single drawing scale applies to
both axes and to the metre scale bar. Resizing or printing the page scales the plan and bar together.
Spot height labels use the pack's absolute CGVD2013 elevations and their stated uncertainty.

`test_plan_is_grid_north_up_and_scale_bar_uses_the_plan_scale` checks the exact drawing coordinates
for a 30 m × 40 m parcel and the corresponding length of the 10 m scale bar.
