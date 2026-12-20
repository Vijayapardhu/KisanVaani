"""Run the full suite with line coverage, including all backend application modules."""

from pathlib import Path
import sys
import tempfile
import coverage
import pytest

root = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as folder:
        cov = coverage.Coverage(
            source=[str(root / "backend/app")],
            data_file=str(Path(folder) / ".coverage"),
            config_file=False,
        )
        with cov.collect():
            result = pytest.main(sys.argv[1:] or [str(root / "backend"), "-q"])
        if result:
            return int(result)
        return int(cov.report() < 60)


if __name__ == "__main__":
    raise SystemExit(main())
