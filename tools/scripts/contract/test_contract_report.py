"""Offline tests of the actual --check path and the bundled report CLI."""

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("export_openapi.py")


class ContractReportTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("export_openapi", SCRIPT)
        self.cli = importlib.util.module_from_spec(spec)
        with patch.dict("os.environ"), patch.object(sys, "path", sys.path.copy()):
            spec.loader.exec_module(self.cli)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "baseline.json"
        self.base = {
            "info": {"version": "1"},
            "components": {"schemas": {"Model": {"properties": {"field": {}}}}},
            "paths": {
                "/items": {
                    "get": {
                        "responses": {
                            "200": {
                                "content": {
                                    "application/json": {
                                        "schema": {"$ref": "#/components/schemas/Model"}
                                    }
                                }
                            }
                        }
                    }
                }
            },
        }
        self.file.write_text(json.dumps(self.base, indent=2), encoding="utf-8")

    def check(self, current, expected):
        args = [str(SCRIPT), "--check", str(self.file)]
        err = io.StringIO()
        before = self.file.read_bytes() if self.file.exists() else None
        with (
            patch.object(sys, "argv", args),
            patch.object(self.cli, "export_spec", return_value=current),
            redirect_stderr(err),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(self.cli.main(), expected)
        self.assertEqual(self.file.read_bytes() if self.file.exists() else None, before)
        return err.getvalue()

    def test_unchanged_and_version(self):
        self.assertEqual(self.check(deepcopy(self.base), 0), "")
        self.base["info"]["version"] = "2"
        self.assertEqual(self.check(self.base, 0), "")

    def test_deleted_property(self):
        del self.base["components"]["schemas"]["Model"]["properties"]["field"]
        err = self.check(self.base, 1)
        self.assertIn(
            "删除 /components/schemas/Model/properties/field → GET /items", err
        )

    def test_added_route(self):
        self.base["paths"]["/new"] = {"post": {}}
        err = self.check(self.base, 1)
        self.assertIn("新增 /paths/~1new → POST /new", err)
        self.assertIn("新增路由", err)

    def test_missing_snapshot(self):
        self.file.unlink()
        self.check(self.base, 2)

    def test_missing_report_still_fails(self):
        self.base["paths"] = {}
        with patch.object(self.cli, "_REPORT_LOCK", self.file.parent / "missing"):
            self.assertIn("报告不可用", self.check(self.base, 1))

    def test_wrong_digest_never_runs_report(self):
        self.base["paths"] = {}
        lock = self.file.parent / "contract.lock.json"
        lock.write_text(json.dumps({"version": "0.0.1", "sha256": "wrong"}))
        lock.with_name("3yearsz-contract-0.0.1.pyz").write_bytes(b"invalid")
        with (
            patch.object(self.cli, "_REPORT_LOCK", lock),
            patch("subprocess.run") as run,
        ):
            self.assertIn("报告不可用", self.check(self.base, 1))
            run.assert_not_called()

    def test_format_only(self):
        self.file.write_text(json.dumps(self.base), encoding="utf-8")
        self.assertEqual(self.check(self.base, 0), "")


if __name__ == "__main__":
    unittest.main()
