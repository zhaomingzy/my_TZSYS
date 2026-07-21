import importlib
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import src.runtime_paths as runtime_paths


class RuntimePathsTests(unittest.TestCase):
    def test_environment_override_controls_writable_data(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"LEDGER_APP_DATA_DIR": directory}
        ):
            self.assertEqual(runtime_paths.data_root(), Path(directory).resolve())
            self.assertEqual(runtime_paths.data_path("ledger.db"), str(Path(directory).resolve() / "ledger.db"))

    def test_frozen_data_uses_programdata(self):
        with patch.object(sys, "frozen", True, create=True), patch.dict(
            os.environ, {"PROGRAMDATA": r"C:\ProgramData"}, clear=False
        ):
            os.environ.pop("LEDGER_APP_DATA_DIR", None)
            self.assertEqual(
                runtime_paths.data_root(),
                Path(r"C:\ProgramData") / runtime_paths.APP_NAME,
            )

    def test_demo_template_is_copied_once_and_attachment_paths_are_rebased(self):
        with tempfile.TemporaryDirectory() as resource_dir, tempfile.TemporaryDirectory() as data_dir:
            resource = Path(resource_dir)
            demo = resource / "demo_data"
            attachments = demo / "demo_attachments"
            attachments.mkdir(parents=True)
            (attachments / "sample.txt").write_text("demo", encoding="utf-8")
            connection = sqlite3.connect(demo / "ledger.db")
            connection.execute("CREATE TABLE attachment (attachment_id INTEGER PRIMARY KEY, file_path TEXT)")
            connection.execute("INSERT INTO attachment VALUES (1, ?)", (r"X:\staging\sample.txt",))
            connection.commit()
            connection.close()

            with patch.dict(os.environ, {"LEDGER_APP_DATA_DIR": data_dir}), patch.object(
                runtime_paths, "resource_root", return_value=resource
            ):
                runtime_paths.initialize_runtime_data()
                runtime_paths.initialize_runtime_data()

            connection = sqlite3.connect(Path(data_dir) / "ledger.db")
            stored = connection.execute("SELECT file_path FROM attachment").fetchone()[0]
            connection.close()
            self.assertTrue(os.path.samefile(stored, Path(data_dir) / "demo_attachments" / "sample.txt"))


if __name__ == "__main__":
    unittest.main()
