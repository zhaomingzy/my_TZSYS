"""Runtime locations shared by source and packaged builds."""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
from pathlib import Path


APP_NAME = "地产成本台账管理系统"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Return the read-only application resource directory."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)).resolve()
    return Path(__file__).resolve().parents[1]


def data_root() -> Path:
    """Return the writable application data directory."""
    override = os.environ.get("LEDGER_APP_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if is_frozen():
        program_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
        return (Path(program_data) / APP_NAME).resolve()
    return resource_root() / "data"


def resource_path(*parts: str) -> str:
    return str(resource_root().joinpath(*parts))


def data_path(*parts: str, create_parent: bool = False) -> str:
    path = data_root().joinpath(*parts)
    if create_parent:
        path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


def bundled_tool(name: str) -> str | None:
    """Locate an executable shipped below resources/tools."""
    candidates = [
        resource_root() / "tools" / name,
        resource_root() / "tools" / "bin" / name,
        resource_root() / "tools" / "poppler" / "Library" / "bin" / name,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def initialize_runtime_data() -> Path:
    """Create writable storage and install the demo template only once."""
    target = data_root()
    target.mkdir(parents=True, exist_ok=True)
    for child in ("files", "logs", "backups"):
        (target / child).mkdir(exist_ok=True)

    database = target / "ledger.db"
    template = resource_root() / "demo_data" / "ledger.db"
    if not database.exists() and template.is_file():
        shutil.copy2(template, database)
        source_files = resource_root() / "demo_data" / "demo_attachments"
        target_files = target / "demo_attachments"
        if source_files.is_dir() and not target_files.exists():
            shutil.copytree(source_files, target_files)
        if target_files.is_dir():
            connection = sqlite3.connect(database)
            try:
                rows = connection.execute("SELECT attachment_id, file_path FROM attachment").fetchall()
                for attachment_id, old_path in rows:
                    replacement = target_files / Path(old_path).name
                    if replacement.is_file():
                        connection.execute(
                            "UPDATE attachment SET file_path = ? WHERE attachment_id = ?",
                            (str(replacement), attachment_id),
                        )
                connection.commit()
            finally:
                connection.close()
    return target
