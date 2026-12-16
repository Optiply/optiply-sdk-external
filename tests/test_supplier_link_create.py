"""Offline: the create contract says a product holds one link per supplier."""
import re
import unittest

from optiply import params
from optiply.spec import default_spec_path, load_spec

CREATE = "SupplierProductService_create"
PRECHECK = "SupplierService_findDisconnectedWebshopProducts"
UPDATE = "SupplierProductService_updateUsingUUID"


class SupplierLinkCreateTests(unittest.TestCase):
    def setUp(self):
        self.spec = load_spec(default_spec_path())
        self.note = params.body_contract(CREATE)["existing_link"]
        self.text = " ".join(self.note.values())

    def test_every_operation_it_names_exists(self):
        named = set(re.findall(r"\b[A-Z]\w*Service(?:V2)?_\w+", self.text))
        self.assertGreaterEqual(named, {PRECHECK, UPDATE})
        for operation in named:
            self.assertIsNotNone(self.spec.get(operation), operation)

    def test_the_precheck_is_a_read_by_supplier(self):
        precheck = self.spec.get(PRECHECK)
        self.assertEqual(precheck.risk, "read")
        self.assertIn("{supplierUuid}", precheck.path)
        self.assertIn(PRECHECK, self.note["precheck"])

    def test_the_update_takes_a_status(self):
        import json

        with open(default_spec_path()) as fh:
            definitions = json.load(fh)["definitions"]
        self.assertIn("status", definitions["SupplierProductServiceupdateUsingUUIDBody"]["properties"])
        self.assertIn('"enabled"', self.note["already_linked"])

    def test_it_names_when_it_stops_applying(self):
        self.assertTrue(self.note["observed_at"])
        self.assertIn("4xx", self.note["lift_when"])


if __name__ == "__main__":
    unittest.main()
