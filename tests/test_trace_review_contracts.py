"""Offline regressions for the 2026-09-17..24 SDK trace contracts."""
import unittest
from typing import Any, cast

from optiply import params
from optiply.spec import default_spec_path, load_spec


class TraceReviewContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load_spec(default_spec_path())
        cls.document = cls.spec.document

    def fields(self, definition: str) -> dict[str, Any]:
        return cast(dict[str, Any], self.document["definitions"][definition]["properties"])

    def operation(self, operation_id: str) -> dict[str, Any]:
        for methods in self.document["paths"].values():
            for item in methods.values():
                if isinstance(item, dict) and item.get("operationId") == operation_id:
                    return cast(dict[str, Any], item)
        self.fail(f"missing operation {operation_id}")

    def contract(self, operation_id: str) -> dict[str, Any]:
        contract = params.body_contract(operation_id)
        self.assertIsInstance(contract, dict)
        return cast(dict[str, Any], contract)

    def test_compact_overviews_name_filters_and_ignore_page(self):
        expected = {
            "BuyOrderConceptServiceV2_findAllCompactBuyOrderConceptOverviews": "PLANNED_DATE",
            "ProposedBuyOrderServiceV2_findAllCompactProposedOrdersOverviews": "PLANNED_DATE",
            "DeliveryServiceV2_findCompactDeliveryOverviews": "EXPECTED_DELIVERY_DATE",
        }
        for operation_id, field in expected.items():
            with self.subTest(operation_id=operation_id):
                contract = self.contract(operation_id)["compact_overview"]
                self.assertIn(field, contract["required_filter"])
                self.assertIn("ignored/replaced", contract["paging"])
                self.assertIn("calendar year", contract["cross_year"])

    def test_concept_line_reads_require_session_and_websocket_editing(self):
        for operation_id, definition in (
            ("BuyOrderConceptServiceV2_findConceptOrderLines", "BuyOrderConceptServiceV2findConceptOrderLinesBody"),
            ("BuyOrderConceptServiceV2_findConceptOrderAvailableProducts", "BuyOrderConceptServiceV2findConceptOrderAvailableProductsBody"),
        ):
            with self.subTest(operation_id=operation_id):
                required = {field["name"] for field in self.spec.body_fields(definition)["required"]}
                self.assertEqual(required, {"sessionUuid", "queryData"})
                contract = self.contract(operation_id)
                self.assertIn("buyOrderConceptUuid", contract["session_recipe"])
        warning = params.NON_REST_NOTES["_concept_lines"]
        self.assertIn("WebSocket-only", warning)
        self.assertIn("/manual", warning)
        self.assertIn("BULK_EDIT", warning)
        create = self.contract("BuyOrderConceptServiceV2_create")
        self.assertIn("manual_line_workflow", create)
        self.assertIn("total units", create["numberOfProducts"])

    def test_concept_update_semantics_are_operation_specific(self):
        contract = self.contract("BuyOrderConceptServiceV2_update")
        self.assertEqual(contract["defaults"]["orderType"], "CONCEPT")
        self.assertIn("PROPOSED", contract["semantics"]["factor/containerSimulation"])
        self.assertIn("not read", contract["semantics"]["supplierUuid"])
        self.assertIn("No intentional", contract["semantics"]["empty_body"])

    def test_promotion_dates_wrappers_casing_and_products(self):
        for definition in ("apiv2CreateRequest", "v2PromotionServiceV2updateBody"):
            fields = self.fields(definition)
            self.assertEqual(fields["startDate"]["format"], "date")
            self.assertEqual(fields["endDate"]["format"], "date")
        update = self.contract("PromotionServiceV2_update")
        self.assertEqual(update["frontend_required"], ["webshopUUID", "name", "enabled"])
        self.assertEqual(update["uplift"]["increase_clear"], {"null": "NULL_VALUE"})
        self.assertEqual(update["uplift"]["types"], ["ABSOLUTE", "RELATIVE", "CLOSE_OUT"])
        products = self.contract("PromotionService_createPromotionWebshopProducts")
        self.assertEqual(products["required_body_field"], "products")
        self.assertIn("promotionProducts", products["wrong_field"])

    def test_delivery_receipts_and_optional_completion_body(self):
        item = self.fields("v2ItemDeliveryUpdateRequest")["delivered"]
        self.assertEqual(item["minimum"], 1)
        save = self.fields("DeliveryServiceV2saveDeliveriesBody")["deliveries"]
        self.assertEqual(save["minItems"], 1)
        complete = self.operation("DeliveryServiceV2_saveAndCompleteOrder")
        body = next(p for p in complete["parameters"] if p["in"] == "body")
        self.assertFalse(body["required"])
        contract = self.contract("DeliveryServiceV2_saveAndCompleteOrder")
        self.assertTrue(contract["optional_body"])
        self.assertIn("per-receipt", contract["deliveries"])

    def test_buy_order_line_and_page_bounds(self):
        line = self.fields("v2CreateBuyOrderLineRequestBuyOrderLine")
        self.assertEqual(line["price"]["minimum"], 0)
        self.assertTrue(line["price"]["exclusiveMinimum"])
        lines = self.fields("BuyOrderServicemultipleBuyOrderLinesUpdateBody")["lines"]
        self.assertEqual((lines["minItems"], lines["maxItems"]), (1, 199))
        maximums = params.QUERY_DATA_CONTRACT["max_page_size"]
        self.assertIn("1..201", maximums["buy-order service"])

    def test_simulator_sequence_categories_and_delete_identifier_warning(self):
        contract = self.contract("WebshopSimulatorService_SimulateDesiredServiceLevel")
        self.assertEqual(len(contract["categories"]["advanced"]), 9)
        self.assertEqual(contract["categories"]["advanced"][0], "AX")
        self.assertEqual(contract["categories"]["advanced"][-1], "CZ")
        self.assertIn("list response uuid", contract["lifecycle"])
        self.assertIn("does not apply settings", contract["lifecycle"])
        bootstrap = self.contract("WebshopSimulatorService_BootstrapSimulator")
        self.assertEqual(bootstrap["body"], {})

    def test_supplier_write_field_is_not_read_alias(self):
        contract = self.contract("SupplierService_update")
        self.assertEqual(contract["replenishment_period_write_field"], "replenishmentPeriodUserSpecified")
        self.assertIn("userReplenishmentPeriod", contract["wrong_write_field"])
        fields = self.fields("v1SupplierServiceupdateBody")
        self.assertIn("replenishmentPeriodUserSpecified", fields)
        self.assertNotIn("userReplenishmentPeriod", fields)

    def test_manual_agenda_replan_precondition_is_explicit(self):
        contract = self.contract("OrderMomentService_userManualReplanAgenda")
        precondition = contract["precondition"]
        self.assertEqual(precondition["field"], "supplier.agendaManagedManually")
        self.assertEqual(precondition["database_column"], "supplier.agenda_managed_manually")
        self.assertIs(precondition["required_value"], False)
        self.assertIn("Do not call", precondition["behavior"])
        rejection = contract["manual_agenda_rejection"]
        self.assertIn("nothing was done", rejection)
        self.assertIn("FAILED_PRECONDITION", rejection)
        self.assertIn("not customer-safe", rejection)


if __name__ == "__main__":
    unittest.main()
