"""No-network request regressions for full-production surface additions."""
import unittest
from unittest.mock import patch
import httpx
from optiply import OptiplyClient, OptiplyError
from optiply.spec import load_spec, default_spec_path

UPLOAD='Frontend_integrations_v1_uploadFile_post'
SHOP='00000000-0000-4000-8000-000000000001'
IMPORT='00000000-0000-4000-8000-000000000002'
RETIRED_IMPORT_RESOURCES=('imports.v1.upload','imports.v1.uploadSuppliers','importsGRPC.v1.findAll','importsGRPC.v1.findOne','importsGRPC.v1.retry')
PATH={'webshopUuid':SHOP,'flowId':'fixture-flow','tenant':'1','taps':'file'}

class ConfiguredAdditionTests(unittest.TestCase):
    def client(self, handler, **kwargs):
        c=OptiplyClient(bearer_token='offline-api-fixture',default_webshop_uuid=SHOP,**kwargs)
        c._http.close()
        c._http=httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(c.close)
        return c

    def test_hotglue_upload_uses_app_host_and_real_multipart_data(self):
        seen=[]
        def handle(r):
            seen.append(r)
            self.assertEqual(r.method,'POST')
            self.assertEqual(r.url.host,'app.optiply.com')
            self.assertEqual(r.url.path,f'/api/hotglue/v1/hotglue/{SHOP}/files/fixture-flow/1/upload/file')
            self.assertEqual(r.headers['authorization'],'Bearer offline-app-fixture')
            self.assertTrue(r.headers['content-type'].startswith('multipart/form-data; boundary='))
            body=r.read()
            self.assertIn(b'name="data"',body)
            self.assertIn(b'fixture.csv',body)
            self.assertIn(b'sku,quantity\nexample,1\n',body)
            return httpx.Response(200,json={'accepted':True})
        c=self.client(handle,app_bearer_token='offline-app-fixture')
        result=c.call(UPLOAD,path_params=PATH,files={'data':('fixture.csv',b'sku,quantity\nexample,1\n','text/csv')})
        self.assertTrue(result.data['accepted'])
        self.assertEqual(len(seen),1)

    def test_upload_refuses_api_credentials_and_missing_file(self):
        c=self.client(lambda r: self.fail('must not send'))
        with self.assertRaisesRegex(OptiplyError,'Missing multipart'):
            c.call(UPLOAD,path_params=PATH)
        with self.assertRaisesRegex(OptiplyError,'app_bearer_token'):
            c.call(UPLOAD,path_params=PATH,files={'data':('fixture.csv',b'fixture')})

    def test_upload_keeps_write_gate_and_does_not_echo_file_bytes_in_preview(self):
        c=self.client(lambda r:self.fail('must not send'),allow_writes=False,app_bearer_token='offline-app-fixture')
        result=c.call(UPLOAD,path_params=PATH,files={'data':('fixture.csv',b'private-content')},dry_run=True)
        self.assertEqual(result.data['file_fields'],['data'])
        self.assertNotIn('private-content',str(result.data))
        with self.assertRaises(OptiplyError):
            c.call(UPLOAD,path_params=PATH,files={'data':('fixture.csv',b'fixture')})

    def test_retired_import_service_is_excluded_and_never_sent(self):
        c=self.client(lambda r:self.fail('retired import service must not send'),app_bearer_token='offline-app-fixture')
        for resource in RETIRED_IMPORT_RESOURCES:
            self.assertTrue(c.spec.resource(resource)['excluded'])
            self.assertFalse(c.spec.resource(resource)['operations'])
            with self.assertRaises(OptiplyError): c.call_resource(resource,dry_run=True)
        self.assertFalse([op for op in c.spec.document['paths'] if op.startswith('/api/import/v1/')])

    def test_supplier_v1_does_not_overwrite_existing_v2(self):
        s=load_spec(default_spec_path())
        self.assertEqual(s.get('SupplierService_create').path,'/api/supply/v2/{webshopUuid}/supplier')
        self.assertEqual(s.get('Frontend_supplyGRPC_v1_createSupplier_post').path,'/api/supply/v1/{webshopUuid}/supplier')

    def test_export_rename_uses_source_field_and_query_listing_is_get(self):
        c=self.client(lambda r:httpx.Response(200,json={}))
        r=c.call('Frontend_exportsGRPC_v1_renameExport_patch',path_params={'file_uuid':IMPORT},body={'name':'fixture'},dry_run=True)
        self.assertEqual(r.data['method'],'PATCH')
        self.assertEqual(r.data['body'],{'name':'fixture'})
        self.assertEqual(c.spec.get('Frontend_exportsGRPC_v1_findAll_get').method,'get')

    def test_agent_headers_match_requested_tenant_and_require_user(self):
        seen=[]
        def handle(r):
            seen.append(r)
            self.assertEqual(r.headers['x-webshop-uuid'],SHOP)
            self.assertEqual(r.headers['x-user-uuid'],IMPORT)
            return httpx.Response(200,json={})
        c=self.client(handle,app_bearer_token='offline-app-fixture',user_uuid=IMPORT)
        c.call_resource('agents.v1.addStep',path_params={'planId':'fixture'},body={})
        self.assertEqual(len(seen),1)
        c.user_uuid=None
        with self.assertRaisesRegex(OptiplyError,'user_uuid'):
            c.call_resource('agents.v1.addStep',path_params={'planId':'fixture'},body={})

    def test_text_only_multipart(self):
        def handle(r):
            self.assertTrue(r.headers['content-type'].startswith('multipart/form-data; boundary='))
            self.assertIn(b'name="ingested_invoice_id"',r.read())
            self.assertIn(b'fixture-invoice',r.read())
            return httpx.Response(200,json={})
        c=self.client(handle,app_bearer_token='offline-app-fixture')
        c.call_resource('invoiceMatching.v1.match',body={'webshop_uuid':SHOP,'bo_ids':'1','mode':'two_way','ingested_invoice_id':'fixture-invoice'})

    def test_configured_query_literal_is_sent_and_cannot_be_overridden(self):
        def handle(r):
            self.assertEqual(r.url.params['config'],'true')
            return httpx.Response(200,json={})
        c=self.client(handle,app_bearer_token='offline-app-fixture')
        path={'flowID':'fixture-flow','webshopID':'1'}
        c.call_resource('integrations.v1.retrieveLinkedSources',path_params=path)
        with self.assertRaisesRegex(OptiplyError,'cannot be overridden'):
            c.call_resource('integrations.v1.retrieveLinkedSources',path_params=path,query={'config':'false'})

    def test_binary_response_is_not_lossily_decoded(self):
        data=b'\x00\xff\xfe\x01'
        c=self.client(lambda r:httpx.Response(200,content=data,headers={'content-type':'application/pdf'}),app_bearer_token='offline-app-fixture')
        result=c.call_resource('invoiceMatching.v1.invoicePdf',path_params={'match_id':'fixture'})
        self.assertEqual(result.data,data)
        import base64
        self.assertEqual(base64.b64decode(result.to_dict()['data']['content_base64']),data)

    def test_sse_stream_uses_events_without_buffered_call_or_retry(self):
        seen=[]
        def handle(r):
            seen.append(r)
            return httpx.Response(200,headers={'content-type':'text/event-stream'},content=b'event: progress\ndata: {"state":"ok"}\n\n')
        c=self.client(handle,app_bearer_token='offline-app-fixture')
        op='Frontend_agents_v1_chatStream_post'
        with self.assertRaisesRegex(OptiplyError,'stream'):
            c.call(op,body={})
        self.assertEqual(list(c.stream(op,body={})),[{'event':'progress','data':{'state':'ok'}}])
        self.assertEqual(len(seen),1)

    def test_unsafe_legacy_auth_does_not_send_or_preview_credentials(self):
        c=self.client(lambda r:self.fail('must not send'),app_bearer_token='offline-app-fixture')
        for dry in (False,True):
            with self.assertRaises(OptiplyError) as caught:
                c.call_resource('auth.v2.token',query={'password':'synthetic-secret-input'},dry_run=dry)
            self.assertNotIn('synthetic-secret-input',str(caught.exception))

    def test_every_configured_resource_is_accounted_for_and_gaps_stay_visible(self):
        c=self.client(lambda r:self.fail('must not send'))
        self.assertEqual(len(c.spec.configured_resources),251)
        for resource in c.spec.configured_resources:
            self.assertEqual(c.spec.resource(resource)['resource'],resource)
        for name in ('account.v2.getHubspotIdToken','webshop.v1.fetchAll','webshop.v1.fetchOne'):
            self.assertTrue(c.spec.resource(name)['contract_resolved'])
        self.assertTrue(c.spec.resource('auth.v2.token')['excluded'])
        self.assertFalse(c.spec.resource('auth.v2.token')['operations'])
        with self.assertRaisesRegex(OptiplyError,'not in the production configuration'):
            c.call_resource('unconfigured.v1.extra',dry_run=True)

    def test_mcp_upload_decodes_bytes_without_reading_a_local_path(self):
        from optiply import mcp_server
        import base64
        def handle(r):
            self.assertIn(b'mcp-fixture-content',r.read())
            self.assertIn(b'name="data"',r.read())
            self.assertEqual(str(r.url),f'https://app.optiply.com/api/hotglue/v1/hotglue/{SHOP}/files/fixture-flow/1/upload/file')
            return httpx.Response(200,json={'accepted':True})
        c=self.client(handle,app_bearer_token='offline-app-fixture')
        with patch.object(mcp_server,'_client',c):
            result=mcp_server.optiply_call(UPLOAD,path_params=PATH,files=[{
                'field':'data','filename':'fixture.csv','content_base64':base64.b64encode(b'mcp-fixture-content').decode()}])
        self.assertTrue(result['data']['accepted'])

    def test_all_reviewed_operations_construct_only_their_declared_origin_and_path(self):
        c=self.client(lambda r:self.fail('must not send'),app_bearer_token='offline-app-fixture',user_uuid=IMPORT)
        count=0
        for op in c.spec:
            if op.transport_blocker: continue
            from optiply import params
            values={name:(SHOP if params.resolve(op.path,name)=='webshop' else 'fixture') for name in op.path_params}
            query={p.name:(SHOP if params.resolve(op.path,p.name)=='webshop' else 'fixture') for p in op.params if p.location=='query' and p.required}
            query.update(dict(op.fixed_query))
            result=c.call(op.operation_id,path_params=values,query=query,body={},dry_run=True)
            expected=op.origin+op.path
            for name,value in values.items(): expected=expected.replace('{'+name+'}',value)
            self.assertEqual(result.data['url'],expected,op.operation_id)
            self.assertEqual(result.data['method'],op.method.upper(),op.operation_id)
            count+=1
        self.assertEqual(count,len(c.spec)-sum(bool(op.transport_blocker) for op in c.spec))

    def test_conflicting_tenant_aliases_are_rejected(self):
        c=self.client(lambda r:self.fail('must not send'))
        with self.assertRaisesRegex(OptiplyError,'Conflicting aliases'):
            c.call(UPLOAD,path_params={**PATH,'webshop_uuid':IMPORT},dry_run=True)

if __name__=='__main__': unittest.main()
