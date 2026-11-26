from pathlib import Path

import pytest
from pydantic import ValidationError

from slopepack.project import Lock, LotPaths, ProjectConfig, hash_files

YAML = """\
name: lot-001
address: "1 Example St SW"
crs: EPSG:2955
vdatum: CGVD2013
dem:
  source: hrdem
  buffer_m: 5
rules: rules/calgary.yaml
"""


def test_config_round_trip(tmp_path: Path) -> None:
    p = tmp_path / "project.yaml"
    p.write_text(YAML)
    cfg = ProjectConfig.load(p)
    assert cfg.crs == "EPSG:2955"
    assert cfg.dem.buffer_m == 5
    out = tmp_path / "out.yaml"
    cfg.save(out)
    assert ProjectConfig.load(out) == cfg


def test_config_rejects_wrong_crs_and_datum(tmp_path: Path) -> None:
    for bad in (YAML.replace("EPSG:2955", "EPSG:4326"), YAML.replace("CGVD2013", "CGVD28")):
        with pytest.raises(ValidationError):
            ProjectConfig.model_validate(__import__("yaml").safe_load(bad))


def test_paths(tmp_path: Path) -> None:
    lp = LotPaths(tmp_path / "lots" / "lot-001")
    assert lp.project_yaml.name == "project.yaml"
    assert lp.lock.name == "project.lock"
    assert lp.work.name == "work" and lp.raw.name == "raw" and lp.pack.name == "pack"


def test_hash_is_content_based_and_order_independent(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("1")
    b.write_text("2")
    h = hash_files([a, b])
    assert h == hash_files([b, a])
    b.write_text("3")
    assert hash_files([a, b]) != h


def test_hash_missing_input_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        hash_files([tmp_path / "nope"])


def _setup(tmp_path: Path) -> tuple[Lock, Path, Path]:
    inp, outp = tmp_path / "in", tmp_path / "out"
    inp.write_text("x")
    outp.write_text("y")
    return Lock(tmp_path / "project.lock"), inp, outp


def test_unrun_step_is_stale(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    assert lock.is_stale("clip", [inp], [outp])


def test_unchanged_inputs_skip(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    lock.record("clip", [inp])
    lock.save()
    lock2 = Lock(tmp_path / "project.lock")
    assert not lock2.is_stale("clip", [inp], [outp])


def test_changed_input_reruns(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    lock.record("clip", [inp])
    inp.write_text("changed")
    assert lock.is_stale("clip", [inp], [outp])


def test_missing_output_reruns(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    lock.record("clip", [inp])
    outp.unlink()
    assert lock.is_stale("clip", [inp], [outp])


def test_corrupt_lock_fails_loudly(tmp_path: Path) -> None:
    (tmp_path / "project.lock").write_text("{not json")
    with pytest.raises(ValueError, match="project.lock"):
        Lock(tmp_path / "project.lock")
