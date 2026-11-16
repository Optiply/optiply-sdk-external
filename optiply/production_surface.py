#!/usr/bin/env python3
"""Two-way production URL coverage. URLs do not establish HTTP methods/schemas.

No network or SDK imports. Compare host + case-sensitive literal path segments;
only parameter casing may differ. Broader path-shape hits are review candidates only.
"""
from __future__ import annotations
import copy
import json
import re
from urllib.parse import urlsplit

METHODS = {'get', 'post', 'put', 'patch', 'delete'}
SDK_ORIGIN = 'https://api.optiply.com'


# Explicit task scope: configured resources with no SDK operation, never silently
# lost. Legacy authentication and the retired import service are owner exclusions;
# the rest are entries the FE production build does not call (FE-exact, 2026-11-16).
# OPERATOR_SCOPE.md records each decision; the surface files carry the reasons.
EXCLUDED_RESOURCES = {
    'account.v2.fetchIntercomData': 'https://api.optiply.com/api/account/v2/intercom/identity/{accountUuid}',
    'account.v2.generateIntercomToken': 'https://api.optiply.com/api/account/v2/{accountUuid}/intercom/messenger/token',
    'account.v2.getHubspotIdToken': 'https://api.optiply.com/api/account/v2/hubspot/identification-token',
    'accountWebshop.v1.findAll': 'https://api.optiply.com/api/webshop/v1/{webshopUuid}/accounts',
    'agents.v1.addStep': 'https://app.optiply.com/api/agents/v1/{webshopUuid}/plans/{planId}/steps',
    'agents.v1.deleteStep': 'https://app.optiply.com/api/agents/v1/{webshopUuid}/plans/{planId}/steps/{stepId}',
    'agents.v1.insightSnooze': 'https://app.optiply.com/api/agents/v1/{webshopUuid}/insights/{insightId}/snooze',
    'agents.v1.insightSubCardSnooze': 'https://app.optiply.com/api/agents/v1/{webshopUuid}/insights/{insightId}/sub_cards/{subjectUuid}/snooze',
    'agents.v1.reorderSteps': 'https://app.optiply.com/api/agents/v1/{webshopUuid}/plans/{planId}/steps/reorder',
    'auth.v2.token': 'https://app.optiply.com/api/auth/oauth/token',
    'deliveriesGRPC.v2.findAllIssues': 'https://api.optiply.com/api/buy-order/v2/{webshopUuid}/delivery/issues',
    'emails.v1.updateDefaultTemplate': 'https://app.optiply.com/api/email/v1/{webshopUuid}/email/template/admin',
    'imports.v1.upload': 'https://app.optiply.com/api/import/v1/{webshopUUID}/import/use-csv/webshop-product?operation=UPDATE&identifier={identifier}',
    'imports.v1.uploadSuppliers': 'https://app.optiply.com/api/import/v1/{webshopUUID}/import/use-csv/supplier?operation={operation}&identifier={identifier}',
    'importsGRPC.v1.findAll': 'https://api.optiply.com/api/import/v1/{webshopUuid}/imports',
    'importsGRPC.v1.findOne': 'https://api.optiply.com/api/import/v1/{webshopUuid}/import/{uuid}',
    'importsGRPC.v1.retry': 'https://api.optiply.com/api/import/v1/{webshopUuid}/import/{uuid}/retry',
    'integrations.v1.updateLinkedSource': 'https://app.optiply.com/api/hotglue/v1/hotglue/{webshopUUID}/sources/{flowID}/{webshopID}/linkedSources',
    'invoiceMatching.v1.match': 'https://app.optiply.com/api/waymatch/v1/{webshopUuid}/api/v1/match',
    'invoiceMatching.v1.parseInvoice': 'https://app.optiply.com/api/waymatch/v1/{webshopUuid}/api/v1/parse-invoice',
    'metrics.v1.timeSeries': 'https://api.optiply.com/api/dashboard/v1/{webshopUuid}/graph/categories',
    'productImport.v1.fetchErrorLines': 'https://api.optiply.com/api/product-import/v1/{webshopUuid}/import/{uuid}/errors',
    'proposedBuyOrdersGRPC.v2.findAllIssues': 'https://api.optiply.com/api/buy-order/v2/{webshopUuid}/proposed/issues',
    'supplyGRPC.v1.createSupplier': 'https://api.optiply.com/api/supply/v1/{webshopUUID}/supplier',
    'supplyGRPC.v1.disconnectedWebshopProducts': 'https://api.optiply.com/api/supply/v1/{webshopUuid}/supplier/{supplierUuid}/webshop-products/disconnected',
    'supplyGRPC.v1.fetchSuppliers': 'https://api.optiply.com/api/supply/v1/{webshopUUID}/suppliers/name',
    'supplyGRPC.v1.links': 'https://api.optiply.com/api/supply/v1/supplier/products/links',
    'supplyGRPC.v1.updateMultiple': 'https://api.optiply.com/api/supply/v1/supplier/products',
    'supplyGRPC.v2.batchCreateSupplierProducts': 'https://api.optiply.com/api/supply/v2/{webshopUuid}/supplier-products/create',
    'supplyImport.v1.fetchErrorLines': 'https://api.optiply.com/api/supply-import/v1/{webshopUuid}/import/{uuid}/errors',
    'webshop.v1.fetchAll': 'https://app.optiply.com/api/webshop/v1/webshops',
    'webshop.v1.fetchOne': 'https://app.optiply.com/api/webshop/v1/webshop/{id}',
    'webshopGRPC.v1.associate': 'https://api.optiply.com/api/webshop/v1/{webshopUuid}/accounts',
    'webshopLegacy.v1.dashboardCache': 'https://app.optiply.com/api/legacy/webshops/{id}/dashboardcache',
    'webshopLegacy.v1.fetchEmailTemplates': 'https://app.optiply.com/api/legacy/webshops/{webshopUUID}/emailtemplates',
    'webshopLegacy.v1.parameters': 'https://app.optiply.com/api/legacy/webshops/{id}/servicelevelparameters',
    'webshopLegacy.v1.saveEmailTemplates': 'https://app.optiply.com/api/legacy/webshops/{webshopUUID}/emailtemplates',
    'webshopLegacy.v1.updateEmailTemplates': 'https://app.optiply.com/api/legacy/webshops/{webshopUUID}/emailtemplates/{emailTemplateId}',
}


def path_items(spec):
    """Swagger vendor extension for same path/verb on distinct origins."""
    for path, methods in spec.get('paths', {}).items():
        yield path, methods
        variants = methods.get('x-optiply-origins', {})
        if not isinstance(variants, dict):
            raise ValueError('Invalid origin variants')
        for origin, extra in variants.items():
            if origin not in (SDK_ORIGIN, 'https://app.optiply.com') or not isinstance(extra, dict):
                raise ValueError('Unreviewed origin variant')
            for method, op in extra.items():
                if method not in METHODS or op.get('x-optiply-origin') != origin:
                    raise ValueError('Invalid origin-specific operation')
                if method in methods and methods[method].get('x-optiply-origin', 'https://' + (spec.get('host') or 'api.optiply.com')) == origin:
                    raise ValueError('Duplicate origin/path/method')
            yield path, extra


def route_key(url):
    parts = urlsplit(url)
    if (parts.scheme != 'https' or not parts.hostname or parts.username or
            parts.password or parts.fragment or parts.port not in (None, 443)):
        raise ValueError('Invalid production route origin')
    # Query requirements are retained in the catalog, but never used to infer verbs.
    path = parts.path
    if not path.startswith('/') or '//' in path or any(x in ('.', '..') for x in path.split('/')):
        raise ValueError('Invalid production route path')
    path = re.sub(r'\{([A-Za-z][A-Za-z0-9_]*)\}', lambda match: '{' + match[1].lower() + '}', path)
    return 'https://' + parts.hostname, path  # no lowercasing literals/trailing slash erasure


def route_shape_key(url):
    """Broader diagnostic match only; never used to grant ceiling conformity."""
    origin, path = route_key(url)
    return origin, re.sub(r'\{[^}]+\}', '{}', path)


def catalog(config):
    api = config.get('api')
    if not isinstance(api, dict) or not api:
        raise ValueError('Missing nonempty API configuration')
    rows = []
    for service, versions in api.items():
        if not isinstance(versions, dict) or not versions:
            raise ValueError('Invalid API versions')
        for version, entry in versions.items():
            meta, endpoints = entry['metadata'], entry['endpoints']
            if not isinstance(endpoints, dict) or not endpoints:
                raise ValueError('Missing nonempty endpoints')
            for name, suffix in endpoints.items():
                if not isinstance(suffix, str):
                    raise ValueError('Invalid endpoint')
                url = meta['baseUrl'] + meta['basePath'] + suffix
                origin, path = route_key(url)
                rows.append({'resource': '.'.join((service, version, name)),
                             'url': url, 'origin': origin, 'path_template': path})
    # Only whitelisted URL fields leave this function. Never preserve auth metadata.
    return sorted(rows, key=lambda row: row['resource'])


def operations(spec):
    if spec.get('swagger') != '2.0' or not isinstance(spec.get('paths'), dict) or not spec['paths']:
        raise ValueError('Invalid or empty Swagger')
    if spec.get('host') not in (None, 'api.optiply.com', 'app.optiply.com') or spec.get('basePath') not in (None, '', '/'):
        raise ValueError('Unexpected Swagger origin/basePath')
    default_origin = 'https://' + (spec.get('host') or 'api.optiply.com')
    rows = []
    for path, methods in path_items(spec):
        if path.startswith('/com.optiply.'):
            continue
        for method, op in methods.items():
            if method in METHODS:
                if not isinstance(op.get('operationId'), str) or not op['operationId']:
                    raise ValueError('Missing operationId')
                origin = op.get('x-optiply-origin', default_origin)
                if origin not in (SDK_ORIGIN, 'https://app.optiply.com'):
                    raise ValueError('Unexpected operation origin')
                rows.append({'operation_id': op['operationId'], 'method': method.upper(),
                             'path': path, 'origin': origin})
    if not rows:
        raise ValueError('Empty REST operation set')
    return sorted(rows, key=lambda row: (row['path'], row['method']))


def compare(rows, spec):
    if not rows:
        raise ValueError('Empty route catalog')
    original = rows
    excluded = [row for row in rows if row.get('resource') in EXCLUDED_RESOURCES]
    if any(row['url'] != EXCLUDED_RESOURCES[row['resource']] for row in excluded):
        raise ValueError('Excluded resource URL changed; new scope review required')
    rows = [row for row in rows if row.get('resource') not in EXCLUDED_RESOURCES]
    allowed = {route_key(row['url']) for row in rows}
    ops = operations(spec)
    present = {route_key(op['origin'] + op['path']) for op in ops}
    outside = [op for op in ops if route_key(op['origin'] + op['path']) not in allowed]
    configured_api = {key for key in allowed if key[0] == SDK_ORIGIN}
    missing_keys = allowed - present
    missing = [row for row in rows if route_key(row['url']) in missing_keys]
    by_origin = {}
    for origin in sorted({key[0] for key in allowed | present}):
        configured = {key for key in allowed if key[0] == origin}
        by_origin[origin] = {'configured': len(configured),
                             'covered': len(configured & present),
                             'missing': len(configured - present)}
    return {'operation_count': len(ops), 'within_url_ceiling': len(ops) - len(outside),
            'outside_url_ceiling': outside, 'conforms_to_url_ceiling': not outside,
            'raw_configured_entry_count': len(original),
            'raw_configured_url_count': len({route_key(r['url']) for r in original}),
            'excluded_configured_resources': excluded,
            'configured_entry_count': len(rows), 'configured_url_count': len(allowed),
            'covered_configured_url_count': len(allowed & present),
            'missing_configured_url_count': len(missing_keys), 'by_origin': by_origin,
            # Retain API-only diagnostics, never use them as the full-file verdict.
            'configured_api_url_count': len(configured_api),
            'covered_configured_api_url_count': len(configured_api & present),
            'missing_configured_api_url_count': len(configured_api - present),
            'missing_configured_urls': missing,
            'configured_url_coverage_complete': not missing_keys,
            'matches_configured_urls': not outside and not missing_keys,
            'method_and_contract_approval': 'not-established-by-configuration'}


def restrict_spec(rows, spec):
    """Removal-only candidate; keep existing contracts, prune transitive definitions/tags."""
    outside = {(op['origin'], op['method'], op['path']) for op in compare(rows, spec)['outside_url_ceiling']}
    result = copy.deepcopy(spec)
    default_origin = 'https://' + (spec.get('host') or 'api.optiply.com')
    def retained(path, methods):
        return {m: op for m, op in methods.items()
                if m not in METHODS or (op.get('x-optiply-origin', default_origin), m.upper(), path) not in outside}
    cleaned = {}
    for path, methods in result['paths'].items():
        if path.startswith('/com.optiply.'):
            continue
        item = retained(path, methods)
        variants = {origin: retained(path, group) for origin, group in item.get('x-optiply-origins', {}).items()}
        variants = {origin: group for origin, group in variants.items() if set(group) & METHODS}
        item.pop('x-optiply-origins', None)
        if variants:
            item['x-optiply-origins'] = variants
        if set(item) & METHODS or variants:
            cleaned[path] = item
    result['paths'] = cleaned
    if not result['paths']:
        raise ValueError('Refusing empty candidate; source review required')
    needed = set()
    def walk(node):
        if isinstance(node, dict):
            if '$ref' in node:
                ref = node['$ref']
                if not ref.startswith('#/definitions/'):
                    raise ValueError('Unsupported reference; review required')
                name = ref.removeprefix('#/definitions/')
                if name not in needed:
                    needed.add(name)
                    walk(spec['definitions'][name])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk({k: v for k, v in result.items() if k != 'definitions'})
    result['definitions'] = {k: v for k, v in result.get('definitions', {}).items() if k in needed}
    tags = {tag for _, ms in path_items(result) for m, op in ms.items()
            if m in METHODS for tag in op.get('tags', [])}
    result['tags'] = [tag for tag in result.get('tags', []) if tag['name'] in tags]
    return result


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
