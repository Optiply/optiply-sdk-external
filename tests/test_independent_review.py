"""Offline reproductions for independent review; never use live credentials."""
import unittest,copy,json,sys
from pathlib import Path
import httpx
from optiply import OptiplyClient,OptiplyError
from optiply.client import TenantMismatch
from optiply.auth import Credentials,TokenManager,AuthError,DEFAULT_TOKEN_URL
from optiply.spec import Spec
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.check_production_parity import audit,contract_fingerprints

class IndependentReviewRegression(unittest.TestCase):
    def client(self,**kw):
        c=OptiplyClient(bearer_token='offline-api',app_bearer_token='offline-app',default_webshop_uuid='shop-a',**kw)
        self.addCleanup(c.close)
        return c

    def test_api_origin_is_restricted_at_construction_and_send(self):
        for origin in ('http://api-accept.optiply.com','http://api.optiply.com','https://untrusted.example','https://api.optiply.com?x=1','https://user@api.optiply.com'):
            with self.subTest(origin=origin), self.assertRaises(OptiplyError): self.client(base_url=origin)
        self.client(base_url='https://api.optiply.com')
        self.client(base_url='https://api-accept.optiply.com')
        c=self.client(); c.base_url='https://untrusted.example'
        c._http.close(); c._http=httpx.Client(transport=httpx.MockTransport(lambda r:self.fail('unapproved request escaped')))
        with self.assertRaises(OptiplyError): c.call('WebshopService_findAll')
        c.base_url='https://api.optiply.com'; seen=[]
        c._http.close(); c._http=httpx.Client(follow_redirects=True,transport=httpx.MockTransport(lambda r:(seen.append(r) or httpx.Response(307,headers={'location':'https://untrusted.example'}))))
        with self.assertRaises(OptiplyError): c.call('WebshopService_findAll')
        self.assertEqual(len(seen),1)
        with self.assertRaises(OptiplyError):
            c.call('Frontend_integrations_v1_retrieveLinkedSources_get',path_params={'flowId':'..','webshopId':1},dry_run=True)

    def test_token_destination_and_redirects(self):
        for url in ('http://login.optiply.com/oauth/token','https://untrusted.example/oauth/token',DEFAULT_TOKEN_URL+'?x=1'):
            with self.subTest(url=url),self.assertRaises(AuthError): Credentials('offline-id','offline-fixture',token_url=url)
        requests=[]
        def response(r):
            requests.append(r)
            return httpx.Response(307,headers={'location':'https://untrusted.example/oauth/token'},text='opaque error')
        with httpx.Client(transport=httpx.MockTransport(response),follow_redirects=True) as http:
            credentials=Credentials('offline-id','offline-fixture')
            manager=TokenManager(credentials,http)
            with self.assertRaises(AuthError): manager.token()
            self.assertEqual(len(requests),1)
            credentials.token_url='https://untrusted.example/oauth/token'
            with self.assertRaises(AuthError): manager.token()
            self.assertEqual(len(requests),1)

    def test_bound_settings_uses_uuid_not_a_global_numeric_id_guess(self):
        c=self.client(); op='Frontend_webshop_v1_updateSettings_post'
        with self.assertRaises(TenantMismatch): c.call(op,path_params={'webshop_id':'shop-b'},body={},dry_run=True)
        preview=c.call(op,body={},dry_run=True)
        self.assertIn('/shop-a/settings',preview.data['url'])
        with self.assertRaises(OptiplyError): c.call(op,path_params={'webshop_uuid':'shop-a','webshopId':'shop-b'},dry_run=True)
        permissive=self.client(strict_tenant=False)
        self.assertIsNotNone(permissive.call(op,path_params={'webshopId':'shop-b'},dry_run=True).warning)
        self.assertIsNone(permissive.call(op,path_params={'webshopId':'shop-a'},dry_run=True).warning)

    def test_path_query_body_tenants_cannot_disagree(self):
        c=self.client(strict_tenant=False)
        for args in ({'query':{'webshopUuid':'shop-b'}},{'body':{'webshop_uuid':'shop-b'}},{'query':{'webshop_uuid':'shop-a','webshopUuid':'shop-b'}}):
            with self.subTest(args=args),self.assertRaises(OptiplyError):
                c.call('Frontend_webshop_v1_updateSettings_post',path_params={'webshopId':'shop-a'},dry_run=True,query=args.get('query'),body=args.get('body'))

    def test_required_invoice_fields_and_actual_fe_branches(self):
        c=self.client(); seen=[]
        c._http.close(); c._http=httpx.Client(transport=httpx.MockTransport(lambda r:(seen.append(r) or httpx.Response(200,json={}))))
        pdf={'invoice_pdf':('fixture.pdf',b'fixture','application/pdf')}
        for action in ('matchAsync','auditDiscrepancies','parseInvoiceHeader'):
            op='Frontend_invoiceMatching_v1_'+action+'_post'
            with self.subTest(action=action),self.assertRaises(OptiplyError): c.call(op,body={})
        with self.assertRaises(OptiplyError): c.call('Frontend_invoiceMatching_v1_matchAsync_post',body={},files=pdf)
        body={'webshop_uuid':'shop-a','bo_ids':'fixture-bo','mode':'two_way'}
        with self.assertRaises(TenantMismatch):
            c.call('Frontend_invoiceMatching_v1_matchAsync_post',body={'bo_ids':'fixture-bo','mode':'two_way'},files={**pdf,'webshop_uuid':('id',b'shop-b')})
        c.call('Frontend_invoiceMatching_v1_matchAsync_post',body={**body,'invoice_json':'{}'},files=pdf)
        c.call('Frontend_invoiceMatching_v1_matchAsync_post',body={**body,'ingested_invoice_id':'fixture-id'})
        with self.assertRaises(OptiplyError): c.call('Frontend_invoiceMatching_v1_matchAsync_post',body={**body,'ingested_invoice_id':'fixture-id'},files=pdf)
        c.call('Frontend_invoiceMatching_v1_auditDiscrepancies_post',body={'webshop_uuid':'shop-a','discrepancies_json':'[]'},files=pdf)
        self.assertEqual(len(seen),3)
        required={p['name'] for p in c.effect('Frontend_invoiceMatching_v1_matchAsync_post')['form_fields'] if p['required']}
        self.assertEqual(required,{'webshop_uuid','bo_ids','mode'})

    def test_linked_configuration_query_and_secret_boundary(self):
        c=self.client()
        for action in ('retrieveLinkedSources','retrieveLinkedTargets'):
            op='Frontend_integrations_v1_'+action+'_get'
            args={'flowId':'fixture-flow','webshopId':1}
            preview=c.call(op,path_params=args,dry_run=True)
            self.assertEqual(preview.data['query']['config'],'true')
            with self.assertRaises(OptiplyError): c.call(op,path_params=args,query={'config':False},dry_run=True)
        c._http.close(); c._http=httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'config':{'opaque':'offline-value'}})))
        result=c.call('Frontend_integrations_v1_retrieveLinkedSources_get',path_params=args)
        self.assertEqual(result.data['config']['opaque'],'offline-value')
        self.assertNotIn('offline-value',json.dumps(result.to_dict()))
        self.assertNotIn('offline-value',repr(result))
        from dataclasses import replace
        op=c.spec.get('Frontend_integrations_v1_retrieveLinkedSources_get')
        assert op is not None
        binary=c._shape(replace(op,response_mode='binary'),httpx.Response(200,content=b'offline-value'))
        self.assertTrue(binary.sensitive)
        self.assertNotIn('base64',json.dumps(binary.to_dict()))
        self.assertNotIn('offline-value',repr(binary))
        preview=c.call('Frontend_integrations_v1_createLinkedSource_post',path_params=args,body={'opaque':'offline-value'},dry_run=True)
        self.assertNotIn('offline-value',json.dumps(preview.to_dict()))

    def test_contract_and_resource_mutations_do_not_pass_url_only_gate(self):
        c=self.client(); spec=c.spec
        expected=json.loads((Path(__file__).resolve().parents[1]/'optiply/production_surface.json').read_text())
        baseline={'source':'offline regression fixture, not a production approval','operations':contract_fingerprints(spec)}
        self.assertFalse(audit(expected,spec)['candidate_surface_ready'])
        self.assertTrue(audit(expected,spec,baseline)['request_contracts_match'])
        op=spec.get('Frontend_integrations_v1_retrieveLinkedSources_get')
        assert op is not None
        for mutation in ('verb','query','alias','schema'):
            doc=copy.deepcopy(spec.document)
            if mutation=='verb': doc['paths'][op.path]['delete']=doc['paths'][op.path].pop('get')
            elif mutation=='query': doc['paths'][op.path]['get']['x-optiply-fixed-query']={}
            elif mutation=='alias': doc['paths'][op.path]['get']['x-fe-resources']=[]
            else:
                row=next(o for o in spec if o.body_ref)
                doc['definitions'][row.body_ref]['type']='string'
            changed=Spec(doc)
            report=audit(expected,changed,baseline)
            self.assertFalse(report['request_contracts_match'],mutation)
            self.assertFalse(report['candidate_surface_ready'],mutation)
        report=audit(expected,spec,baseline)
        self.assertEqual(report['unbound_configured_resources'],[])
        self.assertEqual(sorted(r['resource'] for r in report['excluded_configured_resources']),
                         ['account.v2.fetchIntercomData',
                          'account.v2.generateIntercomToken',
                          'account.v2.getHubspotIdToken',
                          'accountWebshop.v1.findAll',
                          'agents.v1.addStep',
                          'agents.v1.deleteStep',
                          'agents.v1.insightSnooze',
                          'agents.v1.insightSubCardSnooze',
                          'agents.v1.reorderSteps',
                          'auth.v2.token',
                          'deliveriesGRPC.v2.findAllIssues',
                          'emails.v1.updateDefaultTemplate',
                          'imports.v1.upload',
                          'imports.v1.uploadSuppliers',
                          'importsGRPC.v1.findAll',
                          'importsGRPC.v1.findOne',
                          'importsGRPC.v1.retry',
                          'integrations.v1.updateLinkedSource',
                          'invoiceMatching.v1.match',
                          'invoiceMatching.v1.parseInvoice',
                          'metrics.v1.timeSeries',
                          'productImport.v1.fetchErrorLines',
                          'proposedBuyOrdersGRPC.v2.findAllIssues',
                          'supplyGRPC.v1.createSupplier',
                          'supplyGRPC.v1.disconnectedWebshopProducts',
                          'supplyGRPC.v1.fetchSuppliers',
                          'supplyGRPC.v1.links',
                          'supplyGRPC.v1.updateMultiple',
                          'supplyGRPC.v2.batchCreateSupplierProducts',
                          'supplyImport.v1.fetchErrorLines',
                          'webshop.v1.fetchAll',
                          'webshop.v1.fetchOne',
                          'webshopGRPC.v1.associate',
                          'webshopLegacy.v1.dashboardCache',
                          'webshopLegacy.v1.fetchEmailTemplates',
                          'webshopLegacy.v1.parameters',
                          'webshopLegacy.v1.saveEmailTemplates',
                          'webshopLegacy.v1.updateEmailTemplates'])
        self.assertEqual(report['known_runtime_blockers'],[])
        self.assertFalse(report['publication_authorized'])

class CredentialBearingPreviewTests(unittest.TestCase):
    """The spec's mcp_blocker marks credential-bearing operations: a dry run
    never echoes their request body (client.call, dry_run=True)."""

    def test_every_credential_bearing_body_is_redacted_in_previews(self):
        c=OptiplyClient(bearer_token='offline-api',app_bearer_token='offline-app',default_webshop_uuid='shop-a')
        self.addCleanup(c.close)
        values={'flowID':'fixture-flow','webshopID':1,'tenant':1}
        checked=[]
        for op in c.spec:
            if not op.mcp_blocker or not op.body_ref and not any(p.location=='body' for p in op.params): continue
            args={p.name:values[p.name] for p in op.params if p.location=='path' and p.name in values}
            preview=c.call(op.operation_id,path_params=args,body={'opaque':'secret-fixture-value'},dry_run=True)
            self.assertEqual(preview.data['body'],{'redacted':True},op.operation_id)
            self.assertNotIn('secret-fixture-value',json.dumps(preview.to_dict()),op.operation_id)
            checked.append(op.operation_id)
        # The two that take a body; the others (two reads, one body-less create) have nothing to echo.
        self.assertEqual(sorted(checked),['Frontend_integrations_v1_createLinkedSource_post','Frontend_integrations_v1_createOptiplyAPIAccess_post'])

if __name__=='__main__': unittest.main()
