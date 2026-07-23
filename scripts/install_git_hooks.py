"""Enable the repository-shared Git hooks for the current working copy."""

from __future__ import annotations

import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    hook = ROOT / ".githooks" / "pre-commit"
    if not hook.exists():
        raise SystemExit(f"Missing hook: {hook}")
    subprocess.run(["git", "config", "core.hooksPath", ".githooks"], cwd=ROOT, check=True)
    print("已启用 .githooks/pre-commit。提交前会更新并暂存项目知识库。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
