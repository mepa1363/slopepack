"""check: options.gpkg + the rule pack -> work/checks.json, on a synthetic plane lot."""

import json

import pytest
from shapely.geometry import LineString, box

from slopepack import gdalcli
from slopepack.checkschema import ChecksDoc
from slopepack.options import OptionsError
from slopepack.steps.check import check
from tests.conftest import make_plane_lot
from tests.synthetic import feature, write_options

pytestmark = pytest.mark.skipif(
    not (gdalcli.shutil.which("ogr2ogr") and gdalcli.shutil.which("ogrinfo")), reason="no GDAL"
)

# plane z = 1000 + 0.1 * (x - 705000), 1 m cells aligned to whole metres. The house is
# (705010..705020, 5659010..5659020) and its roofline band reaches 1 m out. This terrace is
# 10 x 8 m, clear of it: its centre x = 705007 is at 1000.7.
T1 = feature(
    box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.7, surface="patio"
)


def make_lot(lot, terraces, walls=None, keep=None):
    make_plane_lot(lot, a=0.1, b=0.0)
    write_options(lot.root / "options.gpkg", terraces=terraces, walls=walls, keep=keep)


def load(lot) -> ChecksDoc:
    return ChecksDoc.model_validate_json((lot.work / "checks.json").read_text())


def test_a_balanced_terrace_has_the_exact_volume_and_a_range(lot) -> None:
    make_lot(lot, [T1])
    check(lot)
    a = load(lot).options[0]
    assert a.option == "A"
    assert a.cut_m3.value == pytest.approx(10.0, rel=1e-6)  # closed form: 0.1 * 5 * 8 * 5 / 2 * 2
    assert a.fill_m3.value == pytest.approx(10.0, rel=1e-6)
    assert a.cut_m3.low < 10.0 < a.cut_m3.high and a.cut_m3.sigma > 0
    assert a.changed_area_m2.value == pytest.approx(80.0, rel=1e-9)
    assert a.inferred_area_m2.value == 0.0
    assert a.terraces[0].level_m.value == 1000.7 and a.terraces[0].area_m2.value == pytest.approx(
        80.0
    )


def test_a_wall_between_two_terraces_is_measured_and_flagged(lot) -> None:
    low = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.7, surface="lawn"
    )
    high = feature(
        box(705_012, 5_659_022, 705_022, 5_659_030), option="A", level_m=1002.0, surface="patio"
    )
    wall = feature(
        LineString([(705_012, 5_659_022), (705_012, 5_659_030)]), option="A", type="block"
    )
    make_lot(lot, [low, high], walls=[wall])
    check(lot)
    w = load(lot).options[0].walls[0]
    assert w.max_height_m.value == pytest.approx(1.3, abs=1e-9) and w.permit is True
    assert w.length_m.value == pytest.approx(8.0)
    assert "rules.retaining_wall.permit_height_m" in w.max_height_m.prov
    tk = load(lot).options[0].takeoff
    assert tk.block_courses.value == 9 and tk.base_gravel_m3.value == pytest.approx(8 * 0.6 * 0.15)


def test_drainage_is_unknown_while_the_thresholds_are_placeholders(lot) -> None:
    make_lot(lot, [T1])
    check(lot)
    doc = load(lot)
    for d in (doc.options[0].drainage, doc.existing_drainage):
        assert d.status == "unknown" and "placeholder" in d.reason
    assert doc.rules["foundation_drainage.zone_m"].status == "placeholder"
    assert doc.not_checked and "property-line setbacks" in doc.not_checked


def test_a_terrace_on_a_keep_area_fails_and_one_under_the_roofline_is_unknown(lot) -> None:
    on_keep = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.7, surface="lawn"
    )
    keep = feature(box(705_004, 5_659_024, 705_007, 5_659_026), kind="tree")
    under_roof = feature(
        box(705_009, 5_659_008, 705_013, 5_659_012), option="B", level_m=1000.5, surface="bed"
    )
    make_lot(lot, [on_keep, under_roof], keep=[keep])
    check(lot)
    a, b = load(lot).options
    c = a.conflicts[0]
    assert c.kind == "terrace_overlaps_keep" and c.status == "fail"
    assert c.overlap_m2.value == pytest.approx(6.0)
    assert b.conflicts[0].kind == "terrace_overlaps_building" and b.conflicts[0].status == "unknown"
    assert a.changed_area_m2.value == pytest.approx(80.0 - 6.0)  # keep areas are not reshaped


def test_a_relative_level_is_refused_with_a_clear_message(lot) -> None:
    rel = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1.5, surface="lawn"
    )
    make_lot(lot, [rel])
    with pytest.raises(ValueError, match="absolute CGVD2013 heights"):
        check(lot)
    assert not (lot.work / "checks.json").exists()


def test_a_terrace_partly_off_the_dem_has_unknown_volumes_not_a_partial_total(lot) -> None:
    off = feature(
        box(704_990, 5_659_022, 705_000, 5_659_030), option="A", level_m=1000.3, surface="lawn"
    )
    make_lot(lot, [off])
    check(lot)  # the clip area starts at x = 704995 (parcel minus 5 m): this reaches past it
    a = load(lot).options[0]
    assert a.cut_m3.value is None and a.cut_m3.status == "unknown" and a.cut_m3.reason


def test_missing_options_file_and_invalid_options_fail_loudly(lot) -> None:
    make_plane_lot(lot, a=0.1, b=0.0)
    with pytest.raises(FileNotFoundError, match="draw the terrace options"):
        check(lot)
    write_options(lot.root / "options.gpkg", terraces=[T1], srs="EPSG:3776")
    with pytest.raises(OptionsError):
        check(lot)


def test_skips_when_unchanged_and_reruns_when_options_change(lot) -> None:
    make_lot(lot, [T1])
    assert not check(lot)["skipped"]
    assert check(lot)["skipped"]
    other = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.9, surface="patio"
    )
    write_options(lot.root / "options.gpkg", terraces=[other])
    assert not check(lot)["skipped"]
    assert load(lot).options[0].terraces[0].level_m.value == 1000.9


def test_every_number_in_checks_json_has_provenance(lot) -> None:
    make_lot(lot, [T1])
    check(lot)
    doc = json.loads((lot.work / "checks.json").read_text())
    bad: list[str] = []

    def walk(node, path, in_record):
        if isinstance(node, dict):
            rec = in_record or {"value", "unit", "prov"} <= node.keys()
            for k, v in node.items():
                walk(v, f"{path}.{k}", rec or k in ("provenance", "rules"))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]", in_record)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            if not in_record and path != "$.version":
                bad.append(path)

    walk(doc, "$", False)
    assert bad == []
    ChecksDoc.model_validate(doc)  # every prov key resolves


def test_options_json_carries_what_the_pack_needs(lot) -> None:
    make_lot(lot, [T1], keep=[feature(box(705_004, 5_659_024, 705_007, 5_659_026), kind="tree")])
    check(lot)
    oj = json.loads((lot.work / "options.json").read_text())
    assert oj["keep"][0]["kind"] == "tree"
    assert any(o.get("terraces") for o in oj["options"])


def test_the_check_command(lot) -> None:
    from typer.testing import CliRunner

    from slopepack.cli import app

    make_lot(lot, [T1])
    r = CliRunner().invoke(app, ["check", "--lot", str(lot.root)])
    assert r.exit_code == 0 and "checks: work/checks.json" in r.output
    bad = CliRunner().invoke(app, ["check", "--lot", str(lot.root), "--options", "/no/such.gpkg"])
    assert bad.exit_code == 1 and "check failed" in bad.output


def test_unsaved_qgis_edits_are_refused_even_when_the_main_file_is_unchanged(lot) -> None:
    make_lot(lot, [T1])
    check(lot)
    (lot.root / "options.gpkg-wal").write_bytes(b"saved in QGIS, not yet in the main file")
    with pytest.raises(OptionsError, match="unsaved changes"):
        check(lot)  # must not answer "up to date"


def test_an_explicit_rules_path_is_never_replaced_by_the_bundled_pack(lot, tmp_path) -> None:
    make_lot(lot, [T1])
    with pytest.raises(FileNotFoundError, match="rules file"):
        check(lot, rules_path=tmp_path / "typo" / "calgary.yaml")


def test_changing_the_rules_reruns_the_check(lot, tmp_path) -> None:
    import yaml

    from slopepack.rules_model import BUNDLED

    make_lot(lot, [T1])
    check(lot)
    doc = yaml.safe_load(BUNDLED.read_text())
    doc["takeoff"]["base_width_m"]["value"] = 0.9
    custom = tmp_path / "r.yaml"
    custom.write_text(yaml.safe_dump(doc))
    assert not check(lot, rules_path=custom)["skipped"]
    assert load(lot).rules["takeoff.base_width_m"].value == 0.9


def test_two_terraces_add_their_volumes_and_bands(lot) -> None:
    a = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.7, surface="lawn"
    )
    b = feature(
        box(705_014, 5_659_022, 705_024, 5_659_030), option="A", level_m=1001.9, surface="patio"
    )
    make_lot(lot, [a, b])
    check(lot)
    opt = load(lot).options[0]
    one = [t for t in opt.terraces]
    assert len(one) == 2
    # each terrace is balanced against the plane at its own centre (x = 705007 and 705019)
    assert opt.cut_m3.value == pytest.approx(20.0, rel=1e-6)
    assert opt.fill_m3.value == pytest.approx(20.0, rel=1e-6)
    assert opt.cut_m3.sigma > 0 and opt.cut_m3.low < 20.0 < opt.cut_m3.high


def test_options_json_has_one_entry_per_option_with_terraces_and_walls(lot) -> None:
    low = feature(
        box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.7, surface="lawn"
    )
    high = feature(
        box(705_012, 5_659_022, 705_022, 5_659_030), option="A", level_m=1002.0, surface="patio"
    )
    wall = feature(
        LineString([(705_012, 5_659_022), (705_012, 5_659_030)]), option="A", type="block"
    )
    make_lot(lot, [low, high], walls=[wall])
    check(lot)
    oj = json.loads((lot.work / "options.json").read_text())
    assert oj["version"] == 1 and [o["option"] for o in oj["options"]] == ["A"]
    assert len(oj["options"][0]["terraces"]) == 2 and oj["options"][0]["walls"][0]["id"] == "A-1"
    assert oj["options"][0]["walls"][0]["samples"][0][1] == pytest.approx(1.3)


def test_drainage_cites_the_footprints_and_the_dem_classes(lot) -> None:
    make_lot(lot, [T1])
    check(lot)
    d = load(lot).existing_drainage
    keys = set(d.transects.prov)
    assert {"footprints", "dem.measured", "dem.inferred", "options"} <= keys
    assert "rules.foundation_drainage.zone_m" in keys
