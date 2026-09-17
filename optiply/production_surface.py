#!/usr/bin/env python3
"""Production URL ceiling. URL presence is not HTTP-method/schema approval.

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
    if spec.get('host') not in (None, 'api.optiply.com') or spec.get('basePath') not in (None, '', '/'):
        raise ValueError('Unexpected Swagger origin/basePath')
    rows = []
    for path, methods in spec['paths'].items():
        if path.startswith('/com.optiply.'):
            continue
        for method, op in methods.items():
            if method in METHODS:
                if not isinstance(op.get('operationId'), str) or not op['operationId']:
                    raise ValueError('Missing operationId')
                rows.append({'operation_id': op['operationId'], 'method': method.upper(), 'path': path})
    if not rows:
        raise ValueError('Empty REST operation set')
    return sorted(rows, key=lambda row: (row['path'], row['method']))


def compare(rows, spec):
    if not rows:
        raise ValueError('Empty route catalog')
    allowed = {route_key(row['url']) for row in rows}
    ops = operations(spec)
    outside = [op for op in ops if route_key(SDK_ORIGIN + op['path']) not in allowed]
    return {'operation_count': len(ops), 'within_url_ceiling': len(ops) - len(outside),
            'outside_url_ceiling': outside, 'conforms_to_url_ceiling': not outside,
            'method_and_contract_approval': 'not-established-by-configuration'}


def restrict_spec(rows, spec):
    """Removal-only candidate; keep existing contracts, prune transitive definitions/tags."""
    outside = {(op['method'].lower(), op['path']) for op in compare(rows, spec)['outside_url_ceiling']}
    result = copy.deepcopy(spec)
    result['paths'] = {p: {m: op for m, op in ms.items() if (m, p) not in outside}
                       for p, ms in result['paths'].items() if not p.startswith('/com.optiply.')}
    result['paths'] = {p: ms for p, ms in result['paths'].items() if set(ms) & METHODS}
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
    tags = {tag for ms in result['paths'].values() for m, op in ms.items()
            if m in METHODS for tag in op.get('tags', [])}
    result['tags'] = [tag for tag in result.get('tags', []) if tag['name'] in tags]
    return result


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
