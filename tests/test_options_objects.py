"""The `objects` layer of options.gpkg (ADR 0023): load, refuse, and migrate from version 1."""

import json

import pytest
from shapely.geometry import LineString, box

from slopepack import gdalcli, objects
from slopepack.options import OptionsError, load_options
from tests.synthetic import feature, object_feature, write_options

pytestmark = pytest.mark.skipif(
    not (gdalcli.shutil.which("ogr2ogr") and gdalcli.shutil.which("ogrinfo")), reason="no GDAL"
)

TERRACE = feature(
    box(705_002, 5_659_022, 705_012, 5_659_030), option="A", level_m=1000.7, surface="patio"
)
WALL = feature(LineString([(705_012, 5_659_022), (705_012, 5_659_030)]), option="A", type="block")
KEEP = feature(box(705_030, 5_659_000, 705_031, 5_659_001), kind="tree")
DECK = objects.build_geometry("deck", 705_025.0, 5_659_025.0, 0.0, objects.default_params("deck"))
BED = objects.build_geometry(
    "planting", 705_020.0, 5_659_030.0, 0.0, objects.default_params("planting")
)
FENCE = objects.build_geometry(
    "fence",
    705_010.0,
    5_659_030.0,
    0.0,
    objects.default_params("fence"),
    end=(705_013.0, 5_659_034.0),
)


def test_objects_load_with_geometry_params_and_provenance(tmp_path) -> None:
    path = write_options(
        tmp_path / "options.gpkg",
        terraces=[TERRACE],
        objects=[
            object_feature("deck", DECK, "A", studio_id="d" * 32),
            object_feature("fence", FENCE, "B", studio_id="f" * 32),
        ],
    )
    loaded = load_options(path)
    deck, fence = loaded.objects
    assert (deck.id, deck.kind, deck.option, deck.heading_deg) == ("d" * 32, "deck", "A", 0.0)
    assert deck.geometry.area == pytest.approx(17.28)
    assert deck.params == objects.default_params("deck")
    assert deck.provenance.sigma_v_m == 0.1 and deck.provenance.status == "designed"
    assert fence.geometry.geom_type == "LineString" and fence.option == "B"
    assert fence.geometry.length == pytest.approx(5.0)


def test_an_object_without_a_studio_id_is_named_by_option_and_order(tmp_path) -> None:
    path = write_options(
        tmp_path / "options.gpkg",
        terraces=[TERRACE],
        objects=[object_feature("deck", DECK), object_feature("planting", BED)],
    )
    assert [o.id for o in load_options(path).objects] == ["A-O1", "A-O2"]


def test_a_design_of_only_objects_loads_with_no_terraces(tmp_path) -> None:
    path = write_options(tmp_path / "options.gpkg", objects=[object_feature("deck", DECK)])
    loaded = load_options(path)
    assert loaded.terraces == [] and len(loaded.objects) == 1


def test_a_file_with_neither_terraces_nor_objects_is_still_refused(tmp_path) -> None:
    path = write_options(tmp_path / "options.gpkg", keep=[KEEP])
    with pytest.raises(OptionsError, match="no `terraces` layer"):
        load_options(path)


def test_version_1_file_opens_as_version_2_with_no_objects_and_the_same_features(tmp_path) -> None:
    v1 = write_options(tmp_path / "v1.gpkg", terraces=[TERRACE], walls=[WALL], keep=[KEEP])
    v2 = write_options(
        tmp_path / "v2.gpkg",
        terraces=[TERRACE],
        walls=[WALL],
        keep=[KEEP],
        objects=[object_feature("deck", DECK)],
    )
    old, new = load_options(v1), load_options(v2)
    assert old.objects == []
    for layer in ("terraces", "walls", "keep"):
        a, b = getattr(old, layer), getattr(new, layer)
        assert len(a) == len(b) == 1
        assert a[0].geometry.equals_exact(b[0].geometry, 0) and a[0] == b[0]


@pytest.mark.parametrize(
    ("feature_", "message"),
    [
        (object_feature("deck", DECK) | {"properties": {"kind": "gazebo", "option": "A"}}, "kind"),
        (object_feature("deck", FENCE), "geometry is LineString, expected Polygon"),
        (object_feature("fence", DECK), "geometry is Polygon, expected LineString"),
        (object_feature("deck", DECK, option="D"), "option"),
        (
            object_feature("deck", DECK, params={"rail": {"value": True, "source": "default"}}),
            "missing",
        ),
    ],
)
def test_bad_objects_are_refused_with_the_reason(tmp_path, feature_, message) -> None:
    path = write_options(tmp_path / "options.gpkg", terraces=[TERRACE], objects=[feature_])
    with pytest.raises(OptionsError, match=message):
        load_options(path)


def test_object_provenance_must_be_designed(tmp_path) -> None:
    bad = object_feature("deck", DECK)
    bad["properties"]["provenance"] = json.dumps({"source": "studio", "status": "measured"})
    path = write_options(tmp_path / "options.gpkg", terraces=[TERRACE], objects=[bad])
    with pytest.raises(OptionsError, match="provenance"):
        load_options(path)


def test_an_empty_objects_layer_with_no_terraces_is_refused_like_an_empty_terraces_layer(
    tmp_path,
) -> None:
    full = write_options(tmp_path / "full.gpkg", objects=[object_feature("deck", DECK)])
    empty = tmp_path / "empty.gpkg"
    gdalcli.run("ogr2ogr", ["-f", "GPKG", str(empty), str(full), "objects", "-where", "1=0"])
    assert gdalcli.read_layer(empty, "objects") == []
    with pytest.raises(OptionsError, match="`objects` layer is empty"):
        load_options(empty)
