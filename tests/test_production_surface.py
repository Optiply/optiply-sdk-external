"""Offline host-aware production-configuration ceiling regressions."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import httpx
import optiply.spec as spec_module
from optiply import OptiplyClient, OptiplyError
from optiply.production_surface import compare, route_key
from optiply.spec import load_spec, default_spec_path


class ProductionCeilingTests(unittest.TestCase):
    def test_every_discoverable_operation_is_in_production_catalog(self):
        spec = load_spec(default_spec_path())
        production = json.loads(Path(spec_module.__file__).with_name('production_surface.json').read_text())
        from optiply.production_surface import path_items
        raw_operations = [(path, method) for path, methods in path_items(spec.document)
                          for method in methods if method in ("get", "post", "put", "patch", "delete")]
        self.assertEqual(len(spec), len(raw_operations))  # no duplicate-ID shadowing
        self.assertTrue(compare(production['routes'], spec.document)['conforms_to_url_ceiling'])
        allowed = {route_key(r['url']) for r in production['routes']}
        for op in spec:
            self.assertIn(route_key(op.origin + op.path), allowed)

    def test_same_path_on_legacy_host_does_not_approve_api_host(self):
        document = {'swagger': '2.0', 'paths': {'/api/export': {'post': {'operationId': 'Example_export'}}}}
        self.assertFalse(compare([{'url': 'https://app.optiply.com/api/export'}], document)['conforms_to_url_ceiling'])

    def test_identifier_kind_mismatch_is_not_conformity(self):
        document = {'swagger': '2.0', 'paths': {'/api/product/{productId}': {'patch': {'operationId': 'Example_update'}}}}
        self.assertFalse(compare([{'url': 'https://api.optiply.com/api/product/{productUUID}'}], document)['conforms_to_url_ceiling'])
        self.assertEqual(route_key('https://api.optiply.com/{webshopUUID}'), route_key('https://api.optiply.com/{webshopUuid}'))

    def test_removed_exports_cannot_be_discovered_or_dispatched(self):
        forbidden_paths = {
            '/api/promotion/v1/{webshopUUID}/export/promotions',
            '/api/promotion/v1/{webshopUUID}/export/promotions/webshop-product/{webshopProductUUID}',
            '/api/supply/v1/{webshopUUID}/export/supplierProductLinks/{webshopProductUUID}',
            '/api/supply/v1/{webshopUUID}/export/suppliers',
        }
        with patch.object(httpx.Client, 'request', side_effect=AssertionError('Network prohibited')):
            with OptiplyClient(bearer_token='offline-fixture-not-a-token') as client:
                for op in client.spec:
                    if op.path in forbidden_paths:
                        self.assertEqual(op.origin, 'https://app.optiply.com')
                self.assertFalse(forbidden_paths & {op.path for op in client.spec.search('export')
                                                   if op.origin == 'https://api.optiply.com'})
                with self.assertRaisesRegex(OptiplyError, 'Unknown operation'):
                    client.call('RemovedExport', dry_run=True)


if __name__ == '__main__': unittest.main()
