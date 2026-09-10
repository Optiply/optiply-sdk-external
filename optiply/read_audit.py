"""Read-risk audit results, filtered to the external-safe operation subset.

GENERATED — derived from the internal SDK's source-reviewed audit
(internal source review, 2026-09-09), filtered to the 86
operations that are part of this external SDK's curated surface.

Definitions:
  read_supported       the mapped handler/query trace supports a normal-request
                       read. NOT proof of deployed routing, middleware,
                       authorization or safe customer exposure.
  infrastructure_write explicit auth/cache effects, not customer
                       business-record changes.
  unresolved           the executing implementation was not established. Means
                       neither safe nor proven mutating.

No row is production-verified and none is marked customer-safe.
"""

from __future__ import annotations

AUDIT_DATE = "2026-09-09"
AUDIT_EXPIRES = "2026-10-09"

UNRESOLVED: dict[str, str] = {   'AccountPersistenceSettingsService_FindAccountPersistenceSettings': 'Exact '
                                                                        'implementation/binding '
                                                                        'for '
                                                                        'AccountPersistenceSettingsService.FindAccountPersistenceSettings '
                                                                        'at the manifest '
                                                                        'route; account '
                                                                        'entry/config scan '
                                                                        'and immutable tree '
                                                                        'do…',
    'ComposedAssemblyOrderService_findConceptAssemblyAvailableProducts': 'ComposedAssemblyOrderService '
                                                                         'controller/service '
                                                                         'source is absent '
                                                                         'from the pinned '
                                                                         'backend source '
                                                                         'catalog/cache. '
                                                                         'Delegated client '
                                                                         'method and '
                                                                         'repository leaf '
                                                                         'are…',
    'ComposedAssemblyOrderService_findConceptAssemblyOrderLines': 'ComposedAssemblyOrderService '
                                                                  'controller/service source '
                                                                  'is absent from the pinned '
                                                                  'backend source '
                                                                  'catalog/cache. Delegated '
                                                                  'client method and '
                                                                  'repository leaf are…',
    'ComposedAssemblyOrderService_findDeliveryAssemblyOrderLines': 'ComposedAssemblyOrderService '
                                                                   'controller/service source '
                                                                   'is absent from the pinned '
                                                                   'backend source '
                                                                   'catalog/cache. Delivery '
                                                                   'repository/client leaf '
                                                                   'and delegation are…',
    'ComposedAssemblyOrderService_findManualAssemblyAvailableProducts': 'ComposedAssemblyOrderService '
                                                                        'controller/service '
                                                                        'source is absent '
                                                                        'from the pinned '
                                                                        'backend source '
                                                                        'catalog/cache. '
                                                                        'Manual assembly '
                                                                        'delegation and '
                                                                        'sessionUuid handling '
                                                                        'are…',
    'ComposedAssemblyOrderService_findManualAssemblyOrderSessionProducts': 'ComposedAssemblyOrderService '
                                                                           'controller/service '
                                                                           'source is absent '
                                                                           'from the pinned '
                                                                           'backend source '
                                                                           'catalog/cache. '
                                                                           'Manual '
                                                                           'session-product '
                                                                           'delegation and '
                                                                           'session '
                                                                           'repository…',
    'ComposedAssemblyOrderService_findProposedAssemblyAvailableProducts': 'ComposedAssemblyOrderService '
                                                                          'controller/service '
                                                                          'source is absent '
                                                                          'from the pinned '
                                                                          'backend source '
                                                                          'catalog/cache. '
                                                                          'Proposed assembly '
                                                                          'client/repository '
                                                                          'delegation is…',
    'ComposedAssemblyOrderService_findProposedAssemblyOrderLines': 'ComposedAssemblyOrderService '
                                                                   'controller/service source '
                                                                   'is absent from the pinned '
                                                                   'backend source '
                                                                   'catalog/cache. Proposed '
                                                                   'assembly line '
                                                                   'client/repository leaf '
                                                                   'is…',
    'ComposedAssemblyOrderService_findUndeliveredAssemblyOrderLines': 'ComposedAssemblyOrderService '
                                                                      'controller/service '
                                                                      'source is absent from '
                                                                      'the pinned backend '
                                                                      'source catalog/cache. '
                                                                      'Undelivered assembly '
                                                                      'client/repository leaf '
                                                                      'is unverified.',
    'DeliveryServiceV2_findIssues': 'No immutable source handler/service/repository/client '
                                    'was found for DeliveryServiceV2_findIssues or '
                                    '/delivery/issues; do not infer behavior from the '
                                    'GET/read label.',
    'EmbeddableService_findAll': 'No catalog-pinned EmbeddableService controller, service, '
                                 'client, or repository was found. Exact route binding and '
                                 'leaf effect remain unavailable.',
    'RetoolService_findAllWorkflows': 'No catalog-pinned RetoolService controller, service, '
                                      'client, or repository was found. Exact route binding '
                                      'and leaf effect remain unavailable.',
    'RetoolService_findAvailableWorkflows': 'No catalog-pinned RetoolService controller, '
                                            'service, client, or repository was found. Exact '
                                            'route binding and leaf effect remain '
                                            'unavailable.',
    'SalesGraphService_FetchGraph': 'Exact SalesGraphService handler/service/client is '
                                    'missing from the pinned source inventory. Do not infer '
                                    'safety from the ProductGraph service name or GET method.',
    'SalesGraphService_Overview': 'Exact SalesGraphService handler/service/client is missing '
                                  'from the pinned source inventory. Do not infer safety from '
                                  'the ProductGraph service name or GET method.',
    'StockForecastService_GetProductStockForecastTimeSeries': 'Missing executing '
                                                              'implementation/correspondence '
                                                              'for GET '
                                                              '/api/forecast/v1/{webshopUuid}/webshop-product/{uuid}/stock.',
    'WebshopMetricsService_GetWebshopMetricsBaseLine': 'Exact WebshopMetricsService '
                                                       'handler/route binding is not present '
                                                       'in the pinned source inventory. The '
                                                       'deprecated repository candidate '
                                                       'cannot certify the requested route.',
    'WebshopSimulatorService_FindAllCategoryClassificationsActiveSimulations': 'Exact '
                                                                               'WebshopSimulatorService '
                                                                               'GET handler, '
                                                                               'service, '
                                                                               'client, and '
                                                                               'persistence '
                                                                               'leaf are '
                                                                               'missing from '
                                                                               'the pinned '
                                                                               'source '
                                                                               'inventory. Do '
                                                                               'not infer '
                                                                               'safety from '
                                                                               'the GET verb '
                                                                               'or…',
    'WebshopSimulatorService_FindAllDesiredServiceLevelActiveSimulations': 'Exact '
                                                                           'WebshopSimulatorService '
                                                                           'GET handler, '
                                                                           'service, client, '
                                                                           'and persistence '
                                                                           'leaf are missing '
                                                                           'from the pinned '
                                                                           'source inventory. '
                                                                           'Do not infer '
                                                                           'safety from the '
                                                                           'GET verb or…'}

INFRASTRUCTURE_WRITE: dict[str, str] = {   'AccountService_fetchAccountAccess': 'conditional authentication-token/cache '
                                         'infrastructure mutation; business- role mutation '
                                         'not found',
    'AccountService_findWebshopOwner': 'conditional authentication-token/cache infrastructure '
                                       'mutation; business- role mutation not found',
    'BillingService_FindOneTenant': 'Conditional OAuth/token-cache infrastructure effect. No '
                                    'local tenant/account update; no Redis pubsub on this '
                                    'Bunny path.',
    'StockGraphService_GetProductStockHistoryGraph': 'Conditional groupcache infrastructure '
                                                     'write on a miss (StockHistory key/value '
                                                     'with expiration); account/product '
                                                     'checks and ClickHouse stock- '
                                                     'history/latest-point queries…',
    'StockGraphService_GetProductStockOutGraph': 'Conditional groupcache infrastructure write '
                                                 'on a miss (StockOut key/value with '
                                                 'expiration); account/product checks and '
                                                 'ClickHouse stock-out/latest- point queries '
                                                 'are…'}

CERTIFIED_READS: frozenset[str] = frozenset(['AccountService_findAllWebshopAccounts',
 'AccountService_findOneByEmail',
 'AccountSettingsService_find',
 'AccountWebshopService_findAllInvitesAndRequests',
 'AssemblyOrderFilteringService_findAssemblyProductUnits',
 'BuyOrderConceptServiceV2_findAllBuyOrderConceptOverviews',
 'BuyOrderConceptServiceV2_findAllCompactBuyOrderConceptOverviews',
 'BuyOrderConceptServiceV2_findBuyOrderConceptOverview',
 'BuyOrderConceptServiceV2_findConceptOrderAvailableProducts',
 'BuyOrderConceptServiceV2_findConceptOrderLines',
 'BuyOrderService_fetchExportSettings',
 'BuyOrderService_findProductsNotInOrder',
 'DashboardService_getLatestWebshopMetrics',
 'DashboardService_getWebshopCategoriesTimeseries',
 'DeliveryServiceV2_findCompactDeliveryOverviews',
 'DeliveryServiceV2_findDeliveredBuyOrderLines',
 'DeliveryServiceV2_findDeliveriesOverviewSummary',
 'DeliveryServiceV2_findDeliveryOverviews',
 'DeliveryServiceV2_findProductDeliveryOverviews',
 'DeliveryServiceV2_findUndeliveredBuyOrderLines',
 'DeliveryServiceV2_getOrderDeliveryDetails',
 'ManualOrderServiceV2_findAvailableProducts',
 'ManualOrderServiceV2_findManualOrderOverview',
 'ManualOrderServiceV2_findManualOrderSessionProducts',
 'OrderMomentService_findAgendaReplanDetails',
 'PromotionServiceV2_findAll',
 'PromotionServiceV2_findAllWebshopProductPromotions',
 'PromotionServiceV2_findAllWebshopProductUnassociatedPromotions',
 'PromotionServiceV2_findOne',
 'ProposedBuyOrderServiceV2_estimateFillMyContainerReplenishmentPeriod',
 'ProposedBuyOrderServiceV2_findAllCompactProposedOrdersOverviews',
 'ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews',
 'ProposedBuyOrderServiceV2_findOrdersLinesOverviewSummary',
 'ProposedBuyOrderServiceV2_findOrdersOverviewSummary',
 'ProposedBuyOrderServiceV2_findProposedBuyOrderAvailableProducts',
 'ProposedBuyOrderServiceV2_findProposedBuyOrderLines',
 'ProposedBuyOrderServiceV2_findProposedBuyOrderOverview',
 'ProposedBuyOrderServiceV2_findProposedOverviewsMetrics',
 'ProposedBuyOrderServiceV2_findPurchaseAdvice',
 'ProposedBuyOrderServiceV2_findTimeDependentIncomingStockDetails',
 'SupplierProductService_findAllSupplierProducts',
 'SupplierProductService_findLinkedSupplierProducts',
 'SupplierProductService_findOneSupplierProduct',
 'SupplierService_findAll',
 'SupplierService_findAllSupplierNames',
 'SupplierService_findAssociatedAccounts',
 'SupplierService_findDisconnectedWebshopProducts',
 'SupplierService_findOne',
 'SupplierService_findSupplierIssues',
 'SupplierService_findSupplierLinkedSupplierProducts',
 'SupplierService_getSupplierDetails',
 'WebshopProductService_findAll',
 'WebshopProductService_findAllComposedProducts',
 'WebshopProductService_findAllPartProducts',
 'WebshopProductService_findAllPromotionProducts',
 'WebshopProductService_findDisconnectedProductsInPromotion',
 'WebshopProductService_findOne',
 'WebshopProductService_findProductAvailablePredecessors',
 'WebshopProductService_findProductsCount',
 'WebshopProductService_findProductsIssues',
 'WebshopService_findAll',
 'WebshopService_findOne'])
