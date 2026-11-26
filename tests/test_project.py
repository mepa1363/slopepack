from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from slopepack.project import Lock, LotPaths, ProjectConfig, fingerprint, hash_files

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
            ProjectConfig.model_validate(yaml.safe_load(bad))


@pytest.mark.parametrize(
    "bad",
    [
        YAML.replace("buffer_m: 5", "bufer_m: 5"),
        YAML + "vdatum_x: CGVD28\n",
        YAML.replace("buffer_m: 5", "buffer_m: -1"),
        YAML.replace("buffer_m: 5", "buffer_m: .nan"),
    ],
)
def test_config_rejects_typos_and_bad_buffer(bad: str) -> None:
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(yaml.safe_load(bad))


def test_paths(tmp_path: Path) -> None:
    lp = LotPaths(tmp_path / "lots" / "lot-001")
    assert lp.project_yaml.name == "project.yaml"
    assert lp.lock.name == "project.lock"
    assert lp.work.name == "work" and lp.raw.name == "raw" and lp.pack.name == "pack"


def test_ensure_creates_folders(tmp_path: Path) -> None:
    lp = LotPaths(tmp_path / "lot")
    lp.ensure()
    assert lp.raw.is_dir() and lp.work.is_dir() and lp.pack.is_dir()


def test_hash_is_order_independent_and_content_based(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("1")
    b.write_text("2")
    h = hash_files([a, b])
    assert h == hash_files([b, a])
    b.write_text("3")
    assert hash_files([a, b]) != h


def test_hash_changes_when_contents_swap(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("1")
    b.write_text("2")
    h = hash_files([a, b])
    a.write_text("2")
    b.write_text("1")
    assert hash_files([a, b]) != h


def test_hash_missing_input_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        hash_files([tmp_path / "nope"])


def test_params_change_fingerprint(tmp_path: Path) -> None:
    a = tmp_path / "a"
    a.write_text("1")
    assert fingerprint([a], {"buffer_m": 5}) != fingerprint([a], {"buffer_m": 20})
    assert fingerprint([a], {"x": 1, "y": 2}) == fingerprint([a], {"y": 2, "x": 1})


def _setup(tmp_path: Path) -> tuple[Lock, Path, Path]:
    inp, outp = tmp_path / "in", tmp_path / "out"
    inp.write_text("x")
    outp.write_text("y")
    return Lock(tmp_path / "project.lock"), inp, outp


def test_unrun_step_is_stale(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    assert lock.is_stale("clip", fingerprint([inp]), [outp])


def test_unchanged_inputs_skip_after_reload(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    fp = fingerprint([inp])
    lock.record("clip", fp, [outp])
    assert not Lock(tmp_path / "project.lock").is_stale("clip", fp, [outp])


def test_other_step_in_lock_does_not_count(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    lock.record("dem", fingerprint([inp]), [outp])
    assert lock.is_stale("clip", fingerprint([inp]), [outp])


def test_changed_input_reruns(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    lock.record("clip", fingerprint([inp]), [outp])
    inp.write_text("changed")
    assert lock.is_stale("clip", fingerprint([inp]), [outp])


def test_changed_params_rerun(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    lock.record("clip", fingerprint([inp], {"buffer_m": 5}), [outp])
    assert lock.is_stale("clip", fingerprint([inp], {"buffer_m": 20}), [outp])


def test_missing_output_reruns(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    fp = fingerprint([inp])
    lock.record("clip", fp, [outp])
    outp.unlink()
    assert lock.is_stale("clip", fp, [outp])


def test_edited_output_reruns(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    fp = fingerprint([inp])
    lock.record("clip", fp, [outp])
    outp.write_text("truncated")
    assert lock.is_stale("clip", fp, [outp])


def test_invalidate_forces_rerun(tmp_path: Path) -> None:
    lock, inp, outp = _setup(tmp_path)
    fp = fingerprint([inp])
    lock.record("clip", fp, [outp])
    lock.invalidate("clip")
    assert Lock(tmp_path / "project.lock").is_stale("clip", fp, [outp])


def test_no_outputs_is_an_error(tmp_path: Path) -> None:
    lock, inp, _ = _setup(tmp_path)
    with pytest.raises(ValueError, match="no outputs"):
        lock.is_stale("clip", fingerprint([inp]), [])


@pytest.mark.parametrize(
    "text", ["{not json", "[]", "null", '{"clip": 1}', '{"clip": {"inputs": 1}}']
)
def test_corrupt_lock_fails_loudly(tmp_path: Path, text: str) -> None:
    (tmp_path / "project.lock").write_text(text)
    with pytest.raises(ValueError, match="project.lock"):
        Lock(tmp_path / "project.lock")
