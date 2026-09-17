"""Offline source-bundle boundary regressions; no SDK/API credentials."""
import importlib.util
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch
import zipfile

PATH = Path(__file__).resolve().parents[1] / "tools" / "sdk_update.py"
spec = importlib.util.spec_from_file_location("sdk_bundle", PATH)
assert spec is not None and spec.loader is not None
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "sdk"
        self.root.mkdir()
        self.document = {"swagger": "2.0", "paths": {"/api/example": {"get": {
            "operationId": "Example" + "Service" + "_find", "responses": {"200": {
                "schema": {"$ref": "#/definitions/Result"}}}}}},
            "definitions": {"Result": {"type": "object"}}}
        self.config = {"audience": "external-agent-sdk", "api_baseline": {"revision": "a" * 40},
                       "compatibility": "fixture", "rollback_revision": "a" * 40}
        self.save("api_swagger.json", self.document)
        self.save("sdk-maintenance.json", self.config)
        self.save("optiply/external_surface.json", {"format_version": 1,
                  "spec_sha256": bundle.digest(bundle.encoded(self.document)),
                  "operations": sorted(bundle.operations(self.document))})
        (self.root / "pyproject.toml").write_text('[project]\nversion = "0.1.1"\n')
        (self.root / "UPDATING.md").write_text("Pull-only; no consumer callback.\n")

    def save(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bundle.encoded(data))

    def test_complete_manifest_no_callback_reproducible_and_tamper(self):
        first = bundle.generate(self.root)
        self.assertFalse(first["consumer_acknowledgement_required"])
        self.save(bundle.MANIFEST, first)
        self.assertEqual(first, bundle.verify(self.root))
        self.assertEqual(first, bundle.generate(self.root))
        (self.root / "UPDATING.md").write_text("tampered")
        with self.assertRaisesRegex(ValueError, "complete source tree"):
            bundle.verify(self.root)

    def test_snapshot_clean_extract_and_rollback(self):
        manifest = bundle.generate(self.root)
        self.save(bundle.MANIFEST, manifest)
        a, b = Path(self.tmp.name) / "a.zip", Path(self.tmp.name) / "b.zip"
        self.assertEqual(bundle.archive(self.root, a, manifest), bundle.archive(self.root, b, manifest))
        restored = Path(self.tmp.name) / "restored"
        with zipfile.ZipFile(a) as z:
            self.assertEqual(set(z.namelist()), set(manifest["files"]) | {bundle.MANIFEST})
            z.extractall(restored)
        self.assertEqual(manifest, bundle.verify(restored))

    def test_archive_failure_preserves_last_good_file(self):
        manifest = bundle.generate(self.root)
        self.save(bundle.MANIFEST, manifest)
        target = Path(self.tmp.name) / "last-good.zip"
        target.write_bytes(b"previous verified artifact")
        (self.root / "UPDATING.md").write_text("changed after verification")
        with self.assertRaisesRegex(ValueError, "complete source tree"):
            bundle.archive(self.root, target, manifest)
        self.assertEqual(target.read_bytes(), b"previous verified artifact")
        self.assertFalse(list(target.parent.glob(".last-good.zip.*")))

    def test_drift_during_archive_keeps_destination_and_no_partial_zip(self):
        manifest = bundle.generate(self.root)
        self.save(bundle.MANIFEST, manifest)
        target = Path(self.tmp.name) / "last-good.zip"
        target.write_bytes(b"previous verified artifact")
        with patch.object(bundle, "source_files", side_effect=[manifest["files"], {}]):
            with self.assertRaisesRegex(ValueError, "Source changed"):
                bundle.archive(self.root, target, manifest)
        self.assertEqual(target.read_bytes(), b"previous verified artifact")
        self.assertFalse(list(target.parent.glob(".last-good.zip.*")))

    def test_supplied_manifest_cannot_escape_or_bypass_verification(self):
        manifest = bundle.generate(self.root)
        self.save(bundle.MANIFEST, manifest)
        forged = json.loads(json.dumps(manifest))
        forged["files"]["../outside.txt"] = {"sha256": "0" * 64, "bytes": 1}
        target = Path(self.tmp.name) / "forged.zip"
        with self.assertRaisesRegex(ValueError, "verified source tree"):
            bundle.archive(self.root, target, forged)
        self.assertFalse(target.exists())

    def test_executable_mode_is_accounted_for(self):
        path = self.root / "tool.sh"
        path.write_text("exit 0\n")
        path.chmod(0o755)
        manifest = bundle.generate(self.root)
        self.assertTrue(manifest["files"]["tool.sh"]["executable"])
        self.save(bundle.MANIFEST, manifest)
        target = Path(self.tmp.name) / "exec.zip"
        bundle.archive(self.root, target, manifest)
        with zipfile.ZipFile(target) as z:
            self.assertEqual((z.getinfo("tool.sh").external_attr >> 16) & 0o777, 0o755)
        path.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "complete source tree"):
            bundle.verify(self.root)

    def test_new_operation_cannot_enlarge_external_surface(self):
        self.document["paths"]["/private"] = {"post": {
            "operationId": "Private" + "Service" + "_mutate", "responses": {}}}
        self.save("api_swagger.json", self.document)
        with self.assertRaisesRegex(ValueError, "reviewed external surface"):
            bundle.generate(self.root)

    def test_outside_operation_reference_and_internal_report_fail(self):
        (self.root / "README.md").write_text("Private" + "Service" + "_mutate")
        with self.assertRaisesRegex(ValueError, "Out-of-surface"):
            bundle.generate(self.root)
        (self.root / "README.md").unlink()
        self.save("for-atlas/report.json", {})
        with self.assertRaisesRegex(ValueError, "Internal evidence"):
            bundle.generate(self.root)

    def test_broken_refs_duplicate_ids_and_cross_audience_delta_fail(self):
        changed = json.loads(json.dumps(self.document))
        changed["definitions"].clear()
        with self.assertRaisesRegex(ValueError, "Unresolved schema"):
            bundle.validate_spec(changed, self.config)
        changed = json.loads(json.dumps(self.document))
        changed["paths"]["/duplicate"] = changed["paths"]["/api/example"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            bundle.validate_spec(changed, self.config)
        before = bundle.generate(self.root)
        after = dict(before, audience="internal-sdk")
        with self.assertRaisesRegex(ValueError, "audience"):
            bundle.delta(before, after)

    def test_missing_migration_guide_fails(self):
        (self.root / "UPDATING.md").unlink()
        with self.assertRaisesRegex(ValueError, "migration guide"):
            bundle.generate(self.root)

    def test_independent_baseline_rejects_joint_surface_and_schema_edits(self):
        baseline = Path(self.tmp.name) / "reviewed-external.json"
        baseline.write_bytes(bundle.encoded(self.document))
        self.assertEqual(bundle.verify_external_baseline(self.root, baseline),
                         bundle.digest(bundle.encoded(self.document)))
        for change in ("operation", "schema", "tag"):
            with self.subTest(change=change):
                document = json.loads(baseline.read_text())
                if change == "operation":
                    document["paths"]["/new"] = {"get": {
                        "operationId": "New" + "Service_find", "responses": {}}}
                elif change == "schema":
                    document["definitions"]["Excluded"] = {"type": "string"}
                else:
                    document["tags"] = [{"name": "unreviewed"}]
                self.save("api_swagger.json", document)
                self.save("optiply/external_surface.json", {"format_version": 1,
                          "spec_sha256": bundle.digest(bundle.encoded(document)),
                          "operations": sorted(bundle.operations(document))})
                bundle.generate(self.root)  # Consistency alone is not approval.
                with self.assertRaisesRegex(ValueError, "independently reviewed"):
                    bundle.verify_external_baseline(self.root, baseline)
        with self.assertRaisesRegex(ValueError, "outside the candidate"):
            bundle.verify_external_baseline(self.root, self.root / "api_swagger.json")

    def test_cli_reports_integrity_not_release_approval(self):
        baseline = Path(self.tmp.name) / "reviewed-external.json"
        baseline.write_bytes(bundle.encoded(self.document))
        for extra in ([], ["--reviewed-external-spec", str(baseline)]):
            run = subprocess.run([sys.executable, str(PATH), "--root", str(self.root),
                                  "--write", *extra], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            result = json.loads(run.stdout)
            self.assertEqual(result["verification_scope"], "candidate-integrity-only")
            self.assertFalse(result["sdk_publication_ready"])
            self.assertEqual(bool(result["reviewed_external_spec_sha256"]), bool(extra))

    def test_unsupported_runtime_methods_fail(self):
        for method in ("head", "options", "trace"):
            document = json.loads(json.dumps(self.document))
            document["paths"]["/api/example"][method] = {"operationId": "unsupported"}
            with self.assertRaisesRegex(ValueError, "not indexed"):
                bundle.validate_spec(document, self.config)

    def test_added_file_after_manifest_preserves_archive(self):
        manifest = bundle.generate(self.root)
        self.save(bundle.MANIFEST, manifest)
        target = Path(self.tmp.name) / "last-good.zip"
        target.write_bytes(b"last-good")
        (self.root / "new.txt").write_text("added after manifest")
        with self.assertRaisesRegex(ValueError, "complete source tree"):
            bundle.archive(self.root, target, manifest)
        self.assertEqual(target.read_bytes(), b"last-good")

    def test_synthetic_credential_is_rejected(self):
        (self.root / "accidental.txt").write_text("gh" + "p_" + "Z" * 24)
        with self.assertRaisesRegex(ValueError, "Credential material"):
            bundle.generate(self.root)

    def test_separate_internal_checkout_leaves_external_digest_unchanged(self):
        before = bundle.generate(self.root)
        other = Path(self.tmp.name) / "internal"
        other.mkdir()
        (other / "new.py").write_text("# independent internal change")
        self.assertEqual(before, bundle.generate(self.root))

    def test_extra_file_and_symlink_fail(self):
        before = bundle.generate(self.root)
        self.save(bundle.MANIFEST, before)
        (self.root / "extra.txt").write_text("unexpected")
        with self.assertRaisesRegex(ValueError, "complete source tree"):
            bundle.verify(self.root)
        (self.root / "extra.txt").unlink()
        (self.root / "escape.txt").symlink_to(Path(self.tmp.name) / "missing.txt")
        # A dangling link must not vanish from complete artifact accounting.
        with self.assertRaisesRegex(ValueError, "Unsafe source path"):
            bundle.generate(self.root)


if __name__ == "__main__":
    unittest.main()
