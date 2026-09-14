"""Exercise the installed SDK without network or credentials."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from optiply import OptiplyClient
from optiply.client import ConfirmationRequired, KnownBroken, TenantMismatch
from optiply.spec import default_spec_path, load_spec


class OfflineSDKTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {k: v for k, v in os.environ.items()
                             if not k.startswith("OPTIPLY_")}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.network = patch.object(httpx.Client, "request", side_effect=AssertionError("Network prohibited"))
        self.network.start()
        self.addCleanup(self.network.stop)
        self.client = OptiplyClient(bearer_token="offline-fixture-not-a-token",
                                    default_webshop_uuid="00000000-0000-0000-0000-000000000001",
                                    allow_writes=False, allow_destructive=False, strict_tenant=True)
        self.addCleanup(self.client.close)

    def test_default_spec_discovery_and_all_operation_descriptions(self):
        from optiply import mcp_server
        mcp_server._client = self.client
        try:
            count = len(self.client.spec)
            self.assertGreater(count, 0)
            self.assertEqual(sum(s["operations"] for s in self.client.spec.services()), count)
            for op in self.client.spec:
                info = mcp_server.optiply_describe_operation(op.operation_id)
                self.assertEqual(info["operation_id"], op.operation_id)
            self.assertEqual(mcp_server.optiply_session_info()["operations_available"], count)
        finally:
            mcp_server._client = None

    def test_pagination_dry_run_and_tenant_rejection(self):
        result = self.client.call("SupplierService_findAll", body={"queryData": {"page": {"size": 5}}}, dry_run=True)
        self.assertEqual(result.data["body"]["queryData"]["page"]["size"], 5)
        self.assertEqual(result.data["method"], "POST")
        with self.assertRaises(TenantMismatch):
            self.client.call("SupplierService_findAll", path_params={"webshop_uuid": "other"}, dry_run=True)

    def test_writes_still_refused_and_broken_reads_still_refused(self):
        writes = [op for op in self.client.spec if op.risk != "read"]
        self.assertTrue(writes)
        with self.assertRaises(ConfirmationRequired):
            self.client.call(writes[0].operation_id)
        from optiply import params
        broken = [op for op in self.client.spec if params.verification(op.operation_id) == "live-broken"]
        for op in broken:
            with self.assertRaises(KnownBroken):
                self.client.call(op.operation_id, body={"queryData": {"page": {"size": 1}}})

    def test_external_rejects_replacement_spec(self):
        surface = Path(__import__("optiply.spec", fromlist=["__file__"]).__file__).with_name("external_surface.json")
        if not surface.exists():
            return  # internal edition intentionally has a different boundary
        doc = copy.deepcopy(self.client.spec.document)
        doc["info"] = {"title": "different spec"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "other.json"
            path.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "external SDK revision"):
                load_spec(path)


if __name__ == "__main__":
    unittest.main()
