"""Run the project's local automated verification suite.

This script is intended as a single entry point before manual testing:
- validate the SQLite schema and dictionary seed data
- seed deterministic demo data
- run the full unit test suite
- compile Python sources

It prints a concise stage summary and exits non-zero on the first failed stage.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Stage:
    name: str
    command: list[str]


@dataclass
class StageResult:
    name: str
    command: list[str]
    returncode: int
    elapsed_seconds: float

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def run_stage(stage: Stage) -> StageResult:
    print(f"\n== {stage.name} ==")
    print(" ".join(stage.command))
    started_at = time.perf_counter()
    completed = subprocess.run(stage.command, cwd=PROJECT_ROOT)
    elapsed = time.perf_counter() - started_at
    status = "PASS" if completed.returncode == 0 else "FAIL"
    print(f"[{status}] {stage.name} ({elapsed:.1f}s)")
    return StageResult(stage.name, stage.command, completed.returncode, elapsed)


def build_stages(skip_seed: bool, include_user_workflow: bool) -> list[Stage]:
    python = sys.executable
    stages = [
        Stage("database validation", [python, "scripts/validate_database.py"]),
    ]
    if not skip_seed:
        stages.append(Stage("demo data seed", [python, "scripts/seed_demo_data.py"]))
        stages.append(Stage("database validation after seed", [python, "scripts/validate_database.py"]))
    stages.extend(
        [
            Stage("unit tests", [python, "-m", "unittest", "discover", "-s", "tests", "-v"]),
            Stage(
                "compile check",
                [python, "-m", "compileall", "-q", "main.py", "src", "scripts", "tests"],
            ),
        ]
    )
    if include_user_workflow:
        stages.append(
            Stage("user workflow tests", [python, "scripts/run_user_workflow_tests.py"])
        )
    return stages


def print_summary(results: list[StageResult]) -> None:
    print("\n== Summary ==")
    for result in results:
        status = "PASS" if result.ok else "FAIL"
        print(f"{status:4}  {result.elapsed_seconds:6.1f}s  {result.name}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run local automated tests for the ledger app.")
    parser.add_argument(
        "--skip-seed",
        action="store_true",
        help="Do not refresh deterministic demo data before running tests.",
    )
    parser.add_argument(
        "--user-workflow",
        action="store_true",
        help="Run the isolated Windows desktop user-workflow suite after fast checks.",
    )
    args = parser.parse_args()

    results: list[StageResult] = []
    for stage in build_stages(
        skip_seed=args.skip_seed,
        include_user_workflow=args.user_workflow,
    ):
        result = run_stage(stage)
        results.append(result)
        if not result.ok:
            print_summary(results)
            return result.returncode

    print_summary(results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
