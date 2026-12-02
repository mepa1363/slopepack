"""Generate src/slopepack/design_ops_models.py from schema/design_ops.schema.json.

`--check` writes nothing and exits 1 when the file is out of date.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schema" / "design_ops.schema.json"
TARGET = ROOT / "src" / "slopepack" / "design_ops_models.py"


def generate(out: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "datamodel_code_generator",
            "--input",
            str(SCHEMA),
            "--input-file-type",
            "jsonschema",
            "--output",
            str(out),
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--target-python-version",
            "3.12",
            "--use-annotated",
            "--use-union-operator",
            "--use-standard-collections",
            "--strict-types",
            "str",
            "float",
            "bool",
            "--disable-timestamp",
            "--formatters",
            "ruff-format",
            "ruff-check",
        ],
        check=True,
        cwd=ROOT,
    )


def main() -> int:
    if "--check" in sys.argv:
        # Next to the target, so the repository's ruff settings format it the same way.
        with tempfile.NamedTemporaryFile(
            "w", dir=TARGET.parent, prefix="_check_", suffix=".py", delete=False
        ) as handle:
            out = Path(handle.name)
        try:
            generate(out)
            current = TARGET.read_text() if TARGET.is_file() else None
            if current != out.read_text():
                print(f"{TARGET} is out of date: run uv run python scripts/gen_ops.py")
                return 1
        finally:
            out.unlink(missing_ok=True)
        return 0
    generate(TARGET)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
