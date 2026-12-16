"""Offline: the create contract says a product holds one link per supplier."""
import unittest

from optiply import params
from optiply.spec import default_spec_path, load_spec

CREATE = "SupplierProductService_create"


class SupplierLinkCreateTests(unittest.TestCase):
    def test_create_says_to_look_for_an_existing_link_first(self):
        note = params.body_contract(CREATE)["existing_link"]
        self.assertIn("disabled ones included", note)
        self.assertIn("HTTP 500", note)
        self.assertIn("supplier.id", note)

    def test_the_operations_it_names_exist(self):
        spec = load_spec(default_spec_path())
        note = params.body_contract(CREATE)["existing_link"]
        for operation in (
            "SupplierProductService_findLinkedSupplierProducts",
            "SupplierProductService_updateUsingUUID",
        ):
            self.assertIn(operation, note)
            self.assertIsNotNone(spec.get(operation), operation)
        lookup = spec.get("SupplierProductService_findLinkedSupplierProducts")
        self.assertEqual(lookup.risk, "read")
        self.assertIn("webshopProductUuid", lookup.path)


if __name__ == "__main__":
    unittest.main()
