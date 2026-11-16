"""Owner scope corrections: exact hosts, explicit exclusion, no live claims."""
import copy,json,unittest
import httpx
from optiply import OptiplyClient,OptiplyError
from optiply.client import KnownBroken
from optiply import params
from optiply.production_surface import compare,path_items,restrict_spec

class OperatorScopeTests(unittest.TestCase):
    def client(self, handler):
        c=OptiplyClient(bearer_token='fixture-api',app_bearer_token='fixture-app',default_webshop_uuid='fixture-uuid')
        c._http.close(); c._http=httpx.Client(transport=httpx.MockTransport(handler)); self.addCleanup(c.close)
        return c

    def test_both_webshop_collection_origins_are_independently_callable(self):
        seen=[]
        def handle(request):
            seen.append(request)
            return httpx.Response(200,json={'webshops':[]})
        c=self.client(handle)
        c.call_resource('webshop.v1.fetchAll',method='GET')
        c.call('WebshopService_findAll')
        self.assertEqual([r.url.host for r in seen],['app.optiply.com','api.optiply.com'])
        self.assertEqual([r.url.path for r in seen],['/api/webshop/v1/webshops']*2)
        self.assertEqual([r.headers['authorization'] for r in seen],['Bearer fixture-app','Bearer fixture-api'])
        self.assertEqual(len({c.spec.operations[x].operation_id for x in ('WebshopService_findAll','Frontend_webshop_v1_fetchAll_get')}),2)

    def test_webshop_single_requires_explicit_numeric_id_not_bound_uuid(self):
        seen=[]; c=self.client(lambda r:(seen.append(r) or httpx.Response(200,json={'id':42})))
        with self.assertRaises(OptiplyError): c.call_resource('webshop.v1.fetchOne')
        c.call_resource('webshop.v1.fetchOne',path_params={'id':42})
        self.assertEqual(str(seen[0].url),'https://app.optiply.com/api/webshop/v1/webshop/42')
        self.assertEqual(c.spec.operations['Frontend_webshop_v1_fetchOne_get'].params[0].type,'integer')

    def test_hubspot_contract_and_sensitive_result(self):
        def handle(request):
            self.assertEqual(str(request.url),'https://api.optiply.com/api/account/v2/hubspot/identification-token')
            self.assertEqual(request.method,'POST')
            self.assertEqual(json.loads(request.content),{'email':'fixture@example.invalid','firstName':'Fixture'})
            self.assertEqual(request.headers['authorization'],'Bearer fixture-api')
            return httpx.Response(200,json={'token':'fixture-result-token'})
        c=self.client(handle)
        result=c.call_resource('account.v2.getHubspotIdToken',method='POST',body={'email':'fixture@example.invalid','firstName':'Fixture'})
        self.assertEqual(result.data['token'],'fixture-result-token')
        self.assertNotIn('fixture-result-token',str(result.to_dict()))

    def test_delivery_is_dispatched_without_erasing_historical_failure(self):
        seen=[]; c=self.client(lambda r:(seen.append(r) or httpx.Response(501,json={'message':'fixture unimplemented'})))
        with self.assertRaises(OptiplyError) as caught: c.call('DeliveryServiceV2_findIssues')
        self.assertNotIsInstance(caught.exception,KnownBroken)
        self.assertEqual(len(seen),1)
        self.assertEqual(seen[0].method,'GET')
        self.assertEqual(params.verification('DeliveryServiceV2_findIssues'),'operator-enabled')
        self.assertEqual(params.LIVE_READ_VERDICTS['DeliveryServiceV2_findIssues']['verdict'],'live-broken')

    def test_auth_exclusion_is_explicit_and_cannot_reenter_the_ceiling(self):
        c=self.client(lambda r:self.fail('legacy auth must not send'))
        self.assertTrue(c.spec.resource('auth.v2.token')['excluded'])
        self.assertIsNone(c.spec.get('Frontend_auth_v2_token_get'))
        with self.assertRaises(OptiplyError): c.call_resource('auth.v2.token',dry_run=True)
        rows=list(c.spec.configured_resources.values()); report=compare(rows,c.spec.document)
        self.assertEqual(report['raw_configured_entry_count'],251)
        # 251 minus legacy auth and the five retired import-service entries.
        self.assertEqual(report['configured_entry_count'],245)
        self.assertTrue(report['matches_configured_urls'])
        bad=copy.deepcopy(c.spec.document)
        bad['paths']['/api/auth/oauth/token']={'get':{'operationId':'ExcludedAuth','x-optiply-origin':'https://app.optiply.com'}}
        self.assertFalse(compare(rows,bad)['conforms_to_url_ceiling'])

    def test_deleting_app_variant_fails_even_when_api_get_remains(self):
        c=self.client(lambda r:self.fail('no send')); bad=copy.deepcopy(c.spec.document)
        del bad['paths']['/api/webshop/v1/webshops']['x-optiply-origins']
        report=compare(list(c.spec.configured_resources.values()),bad)
        self.assertFalse(report['matches_configured_urls'])
        self.assertEqual([x['resource'] for x in report['missing_configured_urls']],['webshop.v1.fetchAll'])
        bad=copy.deepcopy(c.spec.document)
        variant=bad['paths']['/api/webshop/v1/webshops']['x-optiply-origins']['https://app.optiply.com']['get']
        variant['x-optiply-origin']='https://untrusted.invalid'
        with self.assertRaises(ValueError): list(path_items(bad))
        for resource in ('webshop.v1.fetchAll','webshopGRPC.v1.findAll'):
            row=c.spec.configured_resources[resource]
            limited=restrict_spec([row],c.spec.document)
            self.assertTrue(compare([row],limited)['matches_configured_urls'])
            wanted_origin=row['url'].split('/api/')[0]
            self.assertEqual({item['origin'] for item in compare([row],limited).get('outside_url_ceiling',[])},set())
            from optiply.production_surface import operations
            self.assertEqual({item['origin'] for item in operations(limited)},{wanted_origin})

if __name__=='__main__': unittest.main()
