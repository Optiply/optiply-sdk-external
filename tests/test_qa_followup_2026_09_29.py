"""QA follow-up 2026-09-29: paged truncation reports the page it really
returned, and body values the API would wrongly accept are refused before
sending (deprecated promotion fields, enums, minimums). Promotion dates in the
past are not among them: the API accepts and stores them (live, 2026-12-04)."""

from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx

from optiply.client import InvalidBody, OptiplyClient, body_value_problems

SPEC = Path(__file__).resolve().parent.parent / "api_swagger.json"
WEBSHOP = "00000000-0000-0000-0000-000000000001"
SUPPLIER = "00000000-0000-0000-0000-000000000002"
TODAY = datetime.now(ZoneInfo("Europe/Amsterdam")).date()


def _rows(n: int) -> list[dict]:
    return [{"uuid": f"{i:08d}", "name": f"Supplier product {i}", "notes": "x" * 400} for i in range(n)]


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        env = patch.dict(
            os.environ, {k: v for k, v in os.environ.items() if not k.startswith("OPTIPLY_")}, clear=True
        )
        env.start()
        self.addCleanup(env.stop)
        self.requests: list[httpx.Request] = []

    def client(self, response: dict | None = None, **kwargs) -> OptiplyClient:
        c = OptiplyClient(
            spec_path=SPEC,
            bearer_token="offline-fixture-not-a-token",
            default_webshop_uuid=WEBSHOP,
            **kwargs,
        )

        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return httpx.Response(200, json=response if response is not None else {"code": 0})

        c._http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
        self.addCleanup(c.close)
        return c

    def problems(self, client: OptiplyClient, operation_id: str, body: dict) -> list[str]:
        return body_value_problems(client.spec, client.spec.get(operation_id), body)


class PagedTruncation(_Base):
    def _call(self, size: int, page: int):
        client = self.client(
            {"supplierProducts": _rows(size), "meta": {"page": {"current": str(page), "size": size, "totalElements": 5000}}}
        )
        return client, client.call(
            "SupplierProductService_findAllSupplierProducts",
            body={"queryData": {"page": {"size": size, "from": str(page)}}},
        ).data

    def test_first_page_reports_the_size_really_used_and_the_next_page(self):
        _, data = self._call(200, 0)
        kept = len(data["supplierProducts"])
        self.assertTrue(0 < kept < 200)
        self.assertEqual(data["meta"]["page"]["size"], kept)
        self.assertEqual(data["meta"]["page"]["current"], "0")
        self.assertEqual(data["_truncated"]["next_page"], {"size": kept, "from": "1"})
        self.assertEqual(data["_truncated"]["requested_page"], {"size": 200, "from": "0"})
        self.assertEqual(data["meta"]["page"]["totalElements"], 5000)

    def test_a_later_page_is_aligned_so_continuing_skips_nothing(self):
        client, data = self._call(200, 1)
        kept = len(data["supplierProducts"])
        effective = int(data["_truncated"]["effective_page"]["from"])
        # The rows returned are exactly rows [200, 200 + kept) of the list.
        self.assertEqual(effective * kept, 200)
        self.assertEqual(int(data["_truncated"]["next_page"]["from"]), effective + 1)
        self.assertLessEqual(len(json.dumps(data)), client.max_response_chars)

    def test_unpaged_responses_keep_the_plain_marker(self):
        client = self.client()
        rows = {"suppliers": _rows(300)}
        marker = client._truncate(rows, json.dumps(rows))
        self.assertNotIn("next_page", marker["_truncated"])


class BodyValues(_Base):
    def test_values_the_api_would_wrongly_store_are_refused_without_a_request(self):
        client = self.client()
        cases = [
            ("BuyOrderConceptServiceV2_create", {"supplierUuid": SUPPLIER, "orderType": "BOGUS",
                                                  "planningTrigger": False, "assembly": False}),
            ("SupplierService_update", {"minimumOrderValue": -5}),
            ("SupplierService_update", {"deliveryTime": -3}),
            ("PromotionServiceV2_update", {"webshopUUID": WEBSHOP, "increase": 65}),
            ("PromotionServiceV2_update", {"webshopUUID": WEBSHOP, "upliftType": "RELATIVE"}),
        ]
        for operation_id, body in cases:
            with self.subTest(operation_id=operation_id, body=body):
                path = {"uuid": SUPPLIER} if operation_id.endswith("_update") else None
                with self.assertRaises(InvalidBody) as caught:
                    client.call(operation_id, path_params=path, body=body, confirm=True)
                self.assertIn("was not sent", str(caught.exception))
        self.assertEqual(self.requests, [])

    def test_the_messages_name_the_field_and_the_fix(self):
        client = self.client()
        (flat,) = self.problems(client, "PromotionServiceV2_update", {"increase": 65})
        self.assertIn("increase is deprecated", flat)
        self.assertIn('"increase": {"value": N}', flat)
        (bogus,) = self.problems(client, "BuyOrderConceptServiceV2_create", {"orderType": "BOGUS"})
        self.assertIn("PROPOSED", bogus)

    def test_valid_bodies_pass(self):
        client = self.client()
        future = (TODAY + timedelta(days=7)).isoformat()
        cases = [
            ("PromotionServiceV2_update", {"webshopUUID": WEBSHOP,
                                            "uplift": {"increase": {"value": 65}, "type": "RELATIVE"}}),
            ("PromotionServiceV2_create", {"webshopUUID": WEBSHOP, "name": "Now",
                                            "startDate": TODAY.isoformat(), "endDate": future}),
            ("SupplierService_update", {"minimumOrderValue": 0, "deliveryTime": 7}),
            ("BuyOrderConceptServiceV2_create", {"supplierUuid": SUPPLIER, "orderType": "PROPOSED"}),
            ("PromotionServiceV2_update", {"notes": {"null": "NULL_VALUE"}}),
            # Past promotion dates are valid on create, update and bulk update
            # (live on the test webshop, 2026-12-04).
            ("PromotionServiceV2_create", {"webshopUUID": WEBSHOP, "name": "Black Friday",
                                            "startDate": "2026-11-16", "endDate": "2026-11-30"}),
            ("PromotionServiceV2_update", {"webshopUUID": WEBSHOP,
                                            "startDate": "2020-01-06", "endDate": "2020-01-12"}),
            ("PromotionServiceV2_updatePromotions", {"webshopUUID": WEBSHOP, "promotions": [
                {"uuid": SUPPLIER, "startDate": "2025-11-17", "endDate": "2025-11-30"}]}),
        ]
        for operation_id, body in cases:
            with self.subTest(operation_id=operation_id):
                self.assertEqual(self.problems(client, operation_id, body), [])

    def test_an_object_where_the_spec_wants_a_plain_number_is_refused(self):
        client = self.client()
        problems = self.problems(client, "PromotionServiceV2_create",
                                 {"uplift": {"increase": {"value": 20}, "type": "RELATIVE"}})
        self.assertEqual(problems, ["uplift.increase must be a plain integer here, not an object"])
        self.assertEqual(self.problems(client, "PromotionServiceV2_create",
                                       {"uplift": {"increase": 20, "type": "RELATIVE"}}), [])

    def test_a_nullable_wrapper_is_held_to_its_minimum(self):
        client = self.client()
        problems = self.problems(client, "SupplierService_create", {"deliveryTime": {"value": -3}})
        self.assertEqual(problems, ["deliveryTime.value=-3 is below the minimum 1"])


class AllowedRanges(_Base):
    """Optiply's own allowed values (2026-12-22): the frontend's limits, which
    the API does not enforce: it stores a supplier lead time of 0 with a 200."""

    def test_values_outside_the_allowed_range_are_refused(self):
        client = self.client()
        cases = [
            ("SupplierService_update", {"deliveryTime": 0},
             "deliveryTime=0 is below the minimum 1"),
            ("SupplierService_update", {"deliveryTime": 366},
             "deliveryTime=366 is above the maximum 365"),
            ("SupplierService_update", {"replenishmentPeriodUserSpecified": 0},
             "replenishmentPeriodUserSpecified=0 is below the minimum 1"),
            ("SupplierService_update", {"coverageTime": 400},
             "coverageTime=400 is above the maximum 365"),
            ("SupplierService_update", {"fixedCosts": -1},
             "fixedCosts=-1 is below the minimum 0"),
            # One entry per supplier, each with its own fields.
            ("SupplierService_updateMultiple", {"suppliers": [{"uuid": SUPPLIER, "deliveryTime": 0}]},
             "suppliers[0].deliveryTime=0 is below the minimum 1"),
            ("SupplierService_create", {"deliveryTime": {"value": 0}},
             "deliveryTime.value=0 is below the minimum 1"),
            ("SupplierProductService_updateUsingUUID", {"deliveryTime": 0},
             "deliveryTime=0 is below the minimum 1"),
            ("SupplierProductService_updateUsingUUID", {"purchaseInQuantitiesOf": 0},
             "purchaseInQuantitiesOf=0 is below the minimum 1"),
            # lotSize sets the same field: no way around the minimum.
            ("SupplierProductService_updateUsingUUID", {"lotSize": 0},
             "lotSize=0 is below the minimum 1"),
            ("SupplierProductService_updateUsingUUID", {"minimumPurchaseQuantity": 0},
             "minimumPurchaseQuantity=0 is below the minimum 1"),
            ("SupplierService_update", {"backorderThreshold": 10},
             "backorderThreshold=10 is above the maximum 9.9"),
            ("SupplierService_update", {"minimumOrderValue": 1000000},
             "minimumOrderValue=1000000 is above the maximum 999999.99"),
            # Percentage points: 95 is 95%.
            ("WebshopProductService_update", {"manualServiceLevel": {"value": 100}},
             "manualServiceLevel.value=100 is above the maximum 99"),
            ("WebshopService_updateAdvancedCategorization", {"serviceLevelCatAX": 100},
             "serviceLevelCatAX=100 is above the maximum 99.99"),
            # Quantity 0 is not a removal on the bulk line update.
            ("BuyOrderService_multipleBuyOrderLinesUpdate", {"lines": [{"uuid": SUPPLIER, "quantity": 0}]},
             "lines[0].quantity=0 is below the minimum 1"),
            ("SupplierProductService_batchUpdateSupplierProducts",
             {"supplierProducts": [{"uuid": SUPPLIER, "deliveryTime": {"value": 400}}]},
             "supplierProducts[0].deliveryTime.value=400 is above the maximum 365"),
            ("WebshopProductService_update", {"minimumStock": {"value": -1}},
             "minimumStock.value=-1 is below the minimum 0"),
            ("OrderMomentService_userManualReplanAgenda", {"replenishmentPeriod": 0},
             "replenishmentPeriod=0 is below the minimum 1"),
            ("BuyOrderConceptServiceV2_update", {"factor": 0},
             "factor=0 must be above 0"),
            ("BuyOrderService_createBuyOrderLine", {"buyOrderLine": {"quantity": 0}},
             "buyOrderLine.quantity=0 must be above 0"),
            # A quoted number is still the number.
            ("SupplierService_update", {"deliveryTime": "0"},
             "deliveryTime=0.0 is below the minimum 1"),
            ("SupplierService_update", {"containerVolume": 0},
             "containerVolume=0 must be above 0"),
        ]
        for operation_id, body, expected in cases:
            with self.subTest(operation_id=operation_id, body=body):
                self.assertIn(expected, self.problems(client, operation_id, body))

    def test_the_edges_of_the_allowed_range_pass(self):
        client = self.client()
        cases = [
            ("SupplierService_update", {"deliveryTime": 1, "coverageTime": 365,
                                        "replenishmentPeriodUserSpecified": 365, "fixedCosts": 0}),
            ("SupplierService_create", {"deliveryTime": {"value": 365}}),
            # A purchase price of 0 is allowed; an EOQ of 0 too.
            ("SupplierProductService_updateUsingUUID", {"deliveryTime": 1, "purchaseInQuantitiesOf": 1,
                                                        "minimumPurchaseQuantity": 1, "eoq": 0, "price": 0}),
            ("SupplierService_update", {"backorderThreshold": 0.5, "lostSalesReaction": 9.9}),
            ("WebshopProductService_update", {"manualServiceLevel": {"value": 95}}),
            ("BuyOrderConceptServiceV2_update", {"factor": 0.5}),
            ("OrderMomentService_userManualReplanAgenda", {"replenishmentPeriod": 365}),
        ]
        for operation_id, body in cases:
            with self.subTest(operation_id=operation_id):
                self.assertEqual(self.problems(client, operation_id, body), [])

