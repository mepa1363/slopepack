# Spatial integrity evidence

The synthetic 12 m² patio crosses the assessment parcel by 6 m². The checker retains that exact strip in EPSG:2955. The compiler and package refuse the design. Moving the patio fully inside produces an equivalent footprint in the portable GLB, offline pack, GeoPackage and DXF. The regression suite also exercises a parcel hole and partial and complete removal of the outside strip by a protected cutout.

- [Rejected patio in Studio Plan](issue-97-rejected-patio-plan.png)
- [Nearby valid patio with current Studio checks](issue-97-accepted-patio-plan.png)
- [Deck section through the full-footprint terrain maximum](deck-clearance-section.png)

The Studio screenshots come from a separate local integration with the existing operator editor. The browser test checks the highlighted polygon, confirms the invalid draft cannot produce checked options, and reopens the corrected design from the delivery GeoPackage.

The section comes from the clipped terrain mesh for the audited synthetic deck. The terrain rises 0.80 m above the deck at the uphill corner. The same design overlaps 1.00 m² of a protected tree in plan. The compiler and package reject it. This verification figure is generated outside Studio.

Run `uv run pytest -q tests/test_spatial_integrity.py` to verify these engine cases. The full issue still covers protected identity and authorization, inferred and fused support, complete Studio and Explore parity, and camera revision binding.
