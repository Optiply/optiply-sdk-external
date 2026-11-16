"""Environment selection and credential-destination regressions, entirely offline."""
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
from optiply import OptiplyClient, OptiplyError
from optiply.auth import Credentials
from optiply.client import TenantMismatch
from optiply.environments import API_BASE_URLS, APP_BASE_URLS, ACCEPTANCE_TOKEN_URL
from optiply.production_surface import EXCLUDED_RESOURCES


class EnvironmentRoutingTests(unittest.TestCase):
    def client(self, env='acceptance', **kwargs):
        args = dict(base_url=API_BASE_URLS[env], bearer_token='offline-api',
                    app_bearer_token='offline-app', default_webshop_uuid='shop-a', user_uuid='user-a')
        args.update(kwargs)
        client = OptiplyClient(**args)
        self.addCleanup(client.close)
        return client

    def test_both_environments_all_routes_match_config_and_transport(self):
        import optiply
        root = Path(optiply.__file__).parent
        for env in API_BASE_URLS:
            catalog = {r['resource']: r for r in json.loads((root/(env+'_surface.json')).read_text())['routes']}
            client = self.client(env)
            seen = []
            client._http.close()
            client._http = httpx.Client(transport=httpx.MockTransport(lambda r: (seen.append(r) or httpx.Response(200, json={}))))
            resources = set()
            for op in client.spec:
                with self.subTest(env=env, operation=op.operation_id):
                    args = {p['spec_name']: ('shop-a' if p['identifies']=='webshop' else ('42' if p['id_kind']=='numeric' else 'fixture')) for p in op.path_param_hints()}
                    url = client._build_url(op, args)
                    self.assertTrue(op.resources)
                    for resource in op.resources:
                        resources.add(resource)
                        expected = urlsplit(catalog[resource]['url'])
                        substitutions = {k.lower(): v for k,v in args.items()}
                        path = re.sub(r'\{([^}]+)\}', lambda m: substitutions[m[1].lower()], expected.path)
                        self.assertEqual(url, expected.scheme+'://'+expected.netloc+path)
                    files = {'fixture':('fixture.csv', b'offline')} if op.consumes==('multipart/form-data',) else None
                    client._send(op, url, None, None, files)
                    request = seen[-1]
                    expected_token = 'offline-api' if op.origin==API_BASE_URLS['production'] else 'offline-app'
                    self.assertEqual(request.headers['Authorization'], 'Bearer '+expected_token)
                    self.assertEqual(str(request.url),url)
            self.assertEqual(len(seen),239)  # 244 before FE-exact: -21 not sent by the FE, +16 the FE sends
            self.assertEqual(resources, set(catalog)-set(EXCLUDED_RESOURCES))

    def test_public_api_app_and_environment_variable_selection(self):
        with patch.dict('os.environ', {'OPTIPLY_BASE_URL':API_BASE_URLS['acceptance']}, clear=True):
            with OptiplyClient(bearer_token='offline-api') as client:
                self.assertEqual(client.base_url, API_BASE_URLS['acceptance'])
        client=self.client(); seen=[]
        client._http.close(); client._http=httpx.Client(transport=httpx.MockTransport(lambda r:(seen.append(r) or httpx.Response(200,json={}))))
        client.call('WebshopService_findAll')
        # App-host GET moved from the removed app-host webshop list to the insights list.
        client.call('Frontend_agents_v1_insights_get')
        self.assertEqual(str(seen[0].url),'https://api-accept.optiply.com/api/webshop/v1/webshops')
        self.assertEqual(str(seen[1].url),'https://dashboard.acceptance.optiply.com/api/agents/edge/shop-a/insights')
        effect=client.effect('Frontend_agents_v1_insights_get')
        self.assertEqual(effect['origin'],APP_BASE_URLS['acceptance'])
        self.assertEqual(effect['path'],'/api/agents/edge/{webshopUuid}/insights')
        self.assertEqual(effect['environment'],'acceptance')

    def test_mutation_cross_environment_and_bad_origins_fail_before_tokens(self):
        for env in API_BASE_URLS:
            client=self.client(env)
            op=client.spec.get('WebshopService_findAll')
            for origin in ('http://api.optiply.com','https://untrusted.example',API_BASE_URLS[env]+'?x=1','https://user@api.optiply.com',API_BASE_URLS[env]+':444'):
                with self.subTest(origin=origin),self.assertRaises(OptiplyError): self.client(env,base_url=origin)
            with patch.object(client._tokens,'token',side_effect=AssertionError('token access before route check')):
                other='production' if env=='acceptance' else 'acceptance'
                with self.assertRaises(OptiplyError): client._request_kwargs(op,API_BASE_URLS[other]+op.path,None,None)
                with self.assertRaises(OptiplyError): client._request_kwargs(op,APP_BASE_URLS[env]+op.path,None,None)
                client.base_url=API_BASE_URLS[other]
                with self.assertRaises(OptiplyError): client.call('WebshopService_findAll')

    def test_m2m_environment_mismatch_and_mutation_rejected(self):
        for env, endpoint in [('acceptance','https://login.optiply.com/oauth/token'),('production',ACCEPTANCE_TOKEN_URL)]:
            with self.subTest(env=env), self.assertRaises(OptiplyError):
                self.client(env,bearer_token=None,credentials=Credentials('offline-id','offline-secret',token_url=endpoint))
        credentials=Credentials('offline-id','offline-secret',token_url=ACCEPTANCE_TOKEN_URL)
        client=self.client(bearer_token=None,credentials=credentials)
        seen=[]
        def respond(request):
            seen.append(request)
            if request.url.host=='optiply-staging.eu.auth0.com': return httpx.Response(200,json={'access_token':'offline-minted'})
            self.assertEqual(request.url.host,'api-accept.optiply.com')
            self.assertEqual(request.headers['Authorization'],'Bearer offline-minted')
            return httpx.Response(200,json={})
        client._http.close(); client._http=httpx.Client(transport=httpx.MockTransport(respond))
        client._tokens._http=client._http
        client.call('WebshopService_findAll')
        self.assertEqual(len(seen),2)
        credentials.token_url='https://login.optiply.com/oauth/token'
        with self.assertRaises(OptiplyError): client.call('WebshopService_findAll')
        self.assertEqual(len(seen),2)

    def test_acceptance_app_tenant_headers_and_token_separation(self):
        client=self.client(); op=client.spec.get('Frontend_webshop_v1_updateSettings_post')
        url=client._build_url(op,{'webshopId':'shop-a'})
        self.assertIn('/api/webshop/edge/',url)
        with self.assertRaises(TenantMismatch): client._request_kwargs(op,url,None,{'webshop_uuid':'shop-b'})
        header_op=next(op for op in client.spec if op.origin=='https://app.optiply.com' and any(p.name=='X-Webshop-UUID' for p in op.params))
        args={p['spec_name']:('shop-a' if p['identifies']=='webshop' else 'fixture') for p in header_op.path_param_hints()}
        kwargs=client._request_kwargs(header_op,client._build_url(header_op,args),None,{})
        self.assertEqual(kwargs['headers']['X-Webshop-UUID'],'shop-a')
        no_app=self.client(app_bearer_token=None)
        with self.assertRaises(OptiplyError): no_app.call('Frontend_agents_v1_insights_get')

    def test_acceptance_redirects_upload_stream_and_wrong_path(self):
        client=self.client(); seen=[]
        def redirect(request):
            seen.append(request)
            return httpx.Response(307,headers={'Location':'https://app.optiply.com','content-type':'text/event-stream'},text='data: {}\n\n')
        client._http.close();client._http=httpx.Client(transport=httpx.MockTransport(redirect),follow_redirects=True)
        with self.assertRaises(OptiplyError): client.call('WebshopService_findAll')
        with self.assertRaises(OptiplyError): list(client.stream('Frontend_agents_v1_chatStream_post',body={}))
        self.assertEqual(len(seen),2)
        self.assertTrue(str(seen[-1].url).startswith(APP_BASE_URLS['acceptance']+'/api/agents/edge/'))
        with self.assertRaises(OptiplyError):
            client._request_kwargs(client.spec.get('WebshopService_findAll'),API_BASE_URLS['acceptance']+'/wrong',None,None)
        client._http.close();client._http=httpx.Client(transport=httpx.MockTransport(lambda r:(seen.append(r) or httpx.Response(200,json={}))))
        client.call('Frontend_integrations_v1_uploadFile_post',path_params={'flowId':'fixture','tenant':42,'taps':'file'},files={'data':('fixture.csv',b'csv','text/csv')})
        self.assertIn('/api/hotglue/edge/',str(seen[-1].url))
        self.assertEqual(seen[-1].headers['Authorization'],'Bearer offline-app')
