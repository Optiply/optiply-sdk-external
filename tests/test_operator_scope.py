"""Owner scope: FE-exact surface, explicit exclusions, exact hosts, no live claims."""
import copy,json,unittest
from unittest.mock import patch
import httpx
from optiply import OptiplyClient,OptiplyError
from optiply.client import KnownBroken
from optiply import params
from optiply.production_surface import EXCLUDED_RESOURCES,compare,operations,path_items,restrict_spec
from optiply.spec import Spec

# Configured entries the FE production build at 7237259e never calls (owner
# decision 2026-11-16, FE-exact). Legacy auth and the retired import service are
# excluded for their own reasons and covered elsewhere.
NOT_SENT_BY_FE=('account.v2.fetchIntercomData',
                'account.v2.generateIntercomToken',
                'account.v2.getHubspotIdToken',
                'accountWebshop.v1.findAll',
                'agents.v1.addStep',
                'agents.v1.deleteStep',
                'agents.v1.insightSnooze',
                'agents.v1.insightSubCardSnooze',
                'agents.v1.reorderSteps',
                'deliveriesGRPC.v2.findAllIssues',
                'emails.v1.updateDefaultTemplate',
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
                'webshopLegacy.v1.updateEmailTemplates')

class OperatorScopeTests(unittest.TestCase):
    def client(self, handler):
        c=OptiplyClient(bearer_token='fixture-api',app_bearer_token='fixture-app',default_webshop_uuid='fixture-uuid',user_uuid='fixture-user')
        c._http.close(); c._http=httpx.Client(transport=httpx.MockTransport(handler)); self.addCleanup(c.close)
        return c

    def test_entries_the_fe_does_not_send_are_excluded_and_never_sent(self):
        c=self.client(lambda r:self.fail('an excluded resource must not send'))
        self.assertEqual(set(NOT_SENT_BY_FE)-set(EXCLUDED_RESOURCES),set())
        for resource in NOT_SENT_BY_FE:
            with self.subTest(resource=resource):
                self.assertTrue(c.spec.resource(resource)['excluded'])
                self.assertFalse(c.spec.resource(resource)['operations'])
                with self.assertRaises(OptiplyError): c.call_resource(resource,dry_run=True)
        # The API-host collection GET the FE does send stays; only the app-host twin left.
        self.assertEqual({op.origin for op in c.spec if op.path=='/api/webshop/v1/webshops'},{'https://api.optiply.com'})
        self.assertFalse([p for p in c.spec.document['paths'] if p.endswith('/delivery/issues') or p.endswith('/proposed/issues')])

    def test_numeric_id_must_be_explicit_not_the_bound_uuid(self):
        # Moved from the removed app-host webshop single lookup to the HotGlue
        # linked-sources read, whose webshopID is also a numeric id.
        seen=[]; c=self.client(lambda r:(seen.append(r) or httpx.Response(200,json={})))
        with self.assertRaises(OptiplyError): c.call_resource('integrations.v1.retrieveLinkedSources',path_params={'flowID':'fixture'})
        c.call_resource('integrations.v1.retrieveLinkedSources',path_params={'flowID':'fixture','webshopID':42})
        self.assertEqual(seen[0].url.path,'/api/hotglue/v1/hotglue/fixture-uuid/sources/fixture/42/linkedSources')
        op=c.spec.get('Frontend_integrations_v1_retrieveLinkedSources_get')
        self.assertEqual(next(p for p in op.params if p.name=='webshopID').type,'integer')

    def test_operator_dispatch_override_sends_despite_live_broken_verdict(self):
        # Moved from the removed delivery-issues read: the override mechanism stays
        # even though no operation uses it now.
        op='SupplierService_findSupplierIssues'
        seen=[]; c=self.client(lambda r:(seen.append(r) or httpx.Response(501,json={'message':'fixture unimplemented'})))
        broken={'verdict':'live-broken','detail':'fixture historical 501'}
        with patch.dict(params.LIVE_READ_VERDICTS,{op:broken}):
            with self.assertRaises(KnownBroken): c.call(op)
            self.assertEqual(seen,[])
            with patch.dict(params.OPERATOR_DISPATCH_OVERRIDES,{op:'fixture owner override'}):
                with self.assertRaises(OptiplyError) as caught: c.call(op)
                self.assertNotIsInstance(caught.exception,KnownBroken)
                self.assertEqual(params.verification(op),'operator-enabled')
        self.assertEqual(len(seen),1)
        self.assertEqual(seen[0].method,'GET')
        self.assertEqual(params.OPERATOR_DISPATCH_OVERRIDES,{})

    def test_auth_exclusion_is_explicit_and_cannot_reenter_the_ceiling(self):
        c=self.client(lambda r:self.fail('legacy auth must not send'))
        self.assertTrue(c.spec.resource('auth.v2.token')['excluded'])
        self.assertIsNone(c.spec.get('Frontend_auth_v2_token_get'))
        with self.assertRaises(OptiplyError): c.call_resource('auth.v2.token',dry_run=True)
        rows=list(c.spec.configured_resources.values()); report=compare(rows,c.spec.document)
        self.assertEqual(report['raw_configured_entry_count'],265)  # FE 7237259e; 251 at the earlier a8ed3114 pin
        # 265 minus 38 exclusions: legacy auth, five retired import-service entries,
        # and 32 entries the FE production build does not send from reachable code
        # (FE-exact; the v1 email templates and 13 more from the 2026-11-16
        # reachability analysis).
        self.assertEqual(report['configured_entry_count'],227)
        self.assertEqual(report['operation_count'],227)
        self.assertTrue(report['matches_configured_urls'])
        bad=copy.deepcopy(c.spec.document)
        bad['paths']['/api/auth/oauth/token']={'get':{'operationId':'ExcludedAuth','x-optiply-origin':'https://app.optiply.com'}}
        self.assertFalse(compare(rows,bad)['conforms_to_url_ceiling'])
        bad=copy.deepcopy(c.spec.document)
        bad['paths']['/api/webshop/v1/webshop/{id}']={'get':{'operationId':'ExcludedLookup','x-optiply-origin':'https://app.optiply.com'}}
        self.assertFalse(compare(rows,bad)['conforms_to_url_ceiling'])

    def test_same_path_origin_variants_stay_distinct(self):
        # No reviewed operation uses x-optiply-origins since the app-host webshop
        # collection GET left (FE-exact); keep the mechanism covered with a
        # synthetic app-host twin of the API collection GET.
        c=self.client(lambda r:self.fail('no send'))
        doc=copy.deepcopy(c.spec.document)
        api=doc['paths']['/api/webshop/v1/webshops']['get']
        twin={**copy.deepcopy(api),'operationId':'Fixture_appWebshops_get','x-optiply-origin':'https://app.optiply.com',
              'x-fe-resources':['fixture.v1.appWebshops']}
        doc['paths']['/api/webshop/v1/webshops']['x-optiply-origins']={'https://app.optiply.com':{'get':twin}}
        spec=Spec(doc)
        self.assertEqual({spec.get(x).origin for x in ('WebshopService_findAll','Fixture_appWebshops_get')},
                         {'https://api.optiply.com','https://app.optiply.com'})
        rows=[{'resource':'fixture.v1.appWebshops','url':'https://app.optiply.com/api/webshop/v1/webshops'},
              {'resource':'webshopGRPC.v1.findAll','url':'https://api.optiply.com/api/webshop/v1/webshops'}]
        for row in rows:
            limited=restrict_spec([row],doc)
            self.assertTrue(compare([row],limited)['matches_configured_urls'])
            self.assertEqual({item['origin'] for item in operations(limited)},{row['url'].split('/api/')[0]})
        bad=copy.deepcopy(doc)
        bad['paths']['/api/webshop/v1/webshops']['x-optiply-origins']['https://app.optiply.com']['get']['x-optiply-origin']='https://untrusted.invalid'
        with self.assertRaises(ValueError): list(path_items(bad))

if __name__=='__main__': unittest.main()
