"""Pinned FE environment routing; never infer destinations from arbitrary hosts."""
from functools import lru_cache
import json
from pathlib import Path
import re
from types import MappingProxyType
from urllib.parse import urlsplit

from .auth import ALLOWED_TOKEN_URLS
from .production_surface import EXCLUDED_RESOURCES, route_key

API_BASE_URLS = MappingProxyType({
    "production": "https://api.optiply.com",
    "acceptance": "https://api-accept.optiply.com",
})
APP_BASE_URLS = MappingProxyType({
    "production": "https://app.optiply.com",
    "acceptance": "https://dashboard.acceptance.optiply.com",
})
ACCEPTANCE_TOKEN_URL = "https://optiply-staging.eu.auth0.com/oauth/token"


def environment_for(base_url):
    for name, origin in API_BASE_URLS.items():
        if base_url == origin:
            return name
    raise ValueError("base_url must be the configured production or acceptance HTTPS API origin, without credentials, path, query or fragment")


def validate_token_environment(environment, token_url):
    allowed = ({ACCEPTANCE_TOKEN_URL} if environment == "acceptance"
               else ALLOWED_TOKEN_URLS - {ACCEPTANCE_TOKEN_URL})
    if token_url not in allowed:
        raise ValueError("M2M token endpoint does not match the API environment; use that tenant's credentials and explicit token_url / OPTIPLY_TOKEN_URL")


@lru_cache(maxsize=1)
def _routes():
    root = Path(__file__).parent
    documents = {env: json.loads((root / (env + "_surface.json")).read_text())
                 for env in API_BASE_URLS}
    catalogs = {}
    for env, document in documents.items():
        rows = document["routes"]
        catalog = {row["resource"]: row for row in rows}
        if not rows or len(catalog) != len(rows):
            raise ValueError("Missing or duplicate environment resources")
        for row in rows:
            parts = urlsplit(row["url"])
            if parts.scheme + '://' + parts.netloc not in (API_BASE_URLS[env], APP_BASE_URLS[env]):
                raise ValueError("Unreviewed environment destination")
            if route_key(row['url']) != (row['origin'], row['path_template']):
                raise ValueError("Environment route metadata disagrees with URL")
        catalogs[env] = catalog
    if set(catalogs['production']) != set(catalogs['acceptance']):
        raise ValueError("Environment resource sets differ; review required")
    result = {}
    for env, catalog in catalogs.items():
        routes = {}
        for resource, prod in catalogs['production'].items():
            if resource in EXCLUDED_RESOURCES:
                continue
            target = catalog[resource]
            source_key = route_key(prod['url'])
            target_key = route_key(target['url'])
            source_names = re.findall(r'\{([^}]+)\}', source_key[1])
            target_names = re.findall(r'\{([^}]+)\}', target_key[1])
            if source_names != target_names or urlsplit(prod['url']).query != urlsplit(target['url']).query:
                raise ValueError("Environment parameter/query contracts differ; review required")
            role = API_BASE_URLS if source_key[0] == API_BASE_URLS['production'] else APP_BASE_URLS
            if target_key[0] != role[env]:
                raise ValueError("Environment mapping changes the credential's host role")
            if source_key in routes and routes[source_key] != target_key:
                raise ValueError("Ambiguous environment route mapping")
            routes[source_key] = target_key
        result[env] = MappingProxyType(routes)
    return MappingProxyType(result)


def operation_route(op, environment):
    """Keep canonical operation IDs/contracts; select the exact configured URL."""
    source = route_key(op.origin + op.path)
    try:
        origin, path = _routes()[environment][source]
    except KeyError:
        raise ValueError("Operation has no reviewed route in the selected environment") from None
    names = {name.lower(): name for name in re.findall(r'\{([^}]+)\}', op.path)}
    path = re.sub(r'\{([^}]+)\}', lambda match: '{' + names[match[1]] + '}', path)
    return origin, path
