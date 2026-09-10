# Identifier reference

Which identifier every operation needs, in call order. Generated from the spec
plus `optiply/params.py`; regenerate with `python -m optiply.identifiers`.

The client accepts the canonical name, or either spelling the spec uses.

## Entities

| Canonical name | Kind | Means |
|---|---|---|
| `webshop_uuid` | uuid | The webshop (tenant) UUID |
| `account_uuid` | uuid | A user account UUID |
| `webshop_product_uuid` | uuid | A product as it exists in a webshop |
| `supplier_uuid` | uuid | A supplier UUID |
| `supplier_product_uuid` | uuid | A supplier-product link UUID |
| `supplier_product_id` | numeric-id | Legacy numeric supplier-product ID (not a UUID) |
| `buy_order_uuid` | uuid | A placed buy order UUID |
| `buy_order_concept_uuid` | uuid | A draft/concept buy order UUID |
| `promotion_uuid` | uuid | A promotion UUID |
| `order_moment_uuid` | uuid | An order moment UUID |
| `assembly_product_uuid` | uuid | An assembly product UUID |
| `session_uuid` | uuid | An order editor session UUID |
| `simulation_uuid` | uuid | A simulator run UUID |
| `embeddable_id` | id | An embeddable ID |
| `key` | name | A persistence element key |
| `simulator_type` | name | A simulator type discriminator |

## Traps

These routes name the parameter in a way that does not match what it wants:

| Route | Actually wants | Why it misleads |
|---|---|---|
| `/api/account/v2/settings/{uuid}` | `account_uuid` | path says `settings` |
| `/api/account/v2/settings/{uuid}/admin` | `account_uuid` | path says `settings` |
| `/api/products/v3/{webshopUuid}/product/{uuid}` | `webshop_product_uuid` | path says `product` |
| `/api/stock/v1/{webshopUuid}/webshop-product/{productUuid}/timeseries/history` | `webshop_product_uuid` | param is named `productUuid` |
| `/api/supply/v1/supplier/product/{supplierProductId}` | `supplier_product_id` | legacy handler taking a numeric int64 ID — prefer `SupplierProductService_updateUsingUUID`, which takes `supplier_product_uuid` and is what the frontend sends |
| `/api/promotion/v1/promotions/webshop-product/{uuid}` | `webshop_product_uuid` | sibling routes use `{uuid}` for a promotion |

## Operations by service

### AccountPersistenceSettingsService

| Operation | Method | Identifiers required |
|---|---|---|
| `AccountPersistenceSettingsService_FindAccountPersistenceSettings` | GET | `webshop_uuid` |
| `AccountPersistenceSettingsService_ReplaceAccountPersistenceSettings` | PUT | `webshop_uuid` |

### AccountService

| Operation | Method | Identifiers required |
|---|---|---|
| `AccountService_assignAccountRoles` | POST | `webshop_uuid`, `account_uuid` |
| `AccountService_fetchAccountAccess` | GET | `webshop_uuid`, `account_uuid` |
| `AccountService_findAllWebshopAccounts` | POST | `webshop_uuid` |
| `AccountService_findOneByEmail` | POST | — |
| `AccountService_findWebshopOwner` | GET | `webshop_uuid` |
| `AccountService_revokeAccountRoles` | PATCH | `webshop_uuid`, `account_uuid` |
| `AccountService_update` | PATCH | `account_uuid` |

### AccountSettingsService

| Operation | Method | Identifiers required |
|---|---|---|
| `AccountSettingsService_find` | GET | `uuid` |
| `AccountSettingsService_update` | PATCH | `uuid` |

### AccountWebshopService

| Operation | Method | Identifiers required |
|---|---|---|
| `AccountWebshopService_associate` | POST | `webshop_uuid` |
| `AccountWebshopService_delete` | DELETE | `webshop_uuid`, `account_uuid` |
| `AccountWebshopService_deleteInvite` | POST | `webshop_uuid` |
| `AccountWebshopService_deleteRequestWebshopAccess` | DELETE | `webshop_uuid`, `account_uuid` |
| `AccountWebshopService_findAllInvitesAndRequests` | POST | `webshop_uuid` |
| `AccountWebshopService_invite` | POST | `webshop_uuid` |
| `AccountWebshopService_requestWebshopAccess` | POST | — |
| `AccountWebshopService_update` | PATCH | `webshop_uuid`, `account_uuid` |

### AssemblyOrderFilteringService

| Operation | Method | Identifiers required |
|---|---|---|
| `AssemblyOrderFilteringService_findAssemblyProductUnits` | POST | `webshop_uuid`, `assembly_product_uuid` |

### BillingService

| Operation | Method | Identifiers required |
|---|---|---|
| `BillingService_FindOneTenant` | GET | `webshop_uuid` |
| `BillingService_GeneratePortalAccessToken` | POST | `webshop_uuid` |

### BuyOrderConceptServiceV2

| Operation | Method | Identifiers required |
|---|---|---|
| `BuyOrderConceptServiceV2_create` | POST | `webshop_uuid` |
| `BuyOrderConceptServiceV2_delete` | DELETE | `webshop_uuid`, `buy_order_concept_uuid` |
| `BuyOrderConceptServiceV2_findAllBuyOrderConceptOverviews` | POST | `webshop_uuid` |
| `BuyOrderConceptServiceV2_findAllCompactBuyOrderConceptOverviews` | POST | `webshop_uuid` |
| `BuyOrderConceptServiceV2_findBuyOrderConceptOverview` | GET | `webshop_uuid`, `buy_order_concept_uuid` |
| `BuyOrderConceptServiceV2_findConceptOrderAvailableProducts` | POST | `webshop_uuid`, `buy_order_concept_uuid` |
| `BuyOrderConceptServiceV2_findConceptOrderLines` | POST | `webshop_uuid`, `buy_order_concept_uuid` |
| `BuyOrderConceptServiceV2_update` | PATCH | `webshop_uuid`, `buy_order_concept_uuid` |

### BuyOrderService

| Operation | Method | Identifiers required |
|---|---|---|
| `BuyOrderService_createBuyOrderLine` | POST | `webshop_uuid`, `buy_order_uuid` |
| `BuyOrderService_deleteBuyOrderLines` | POST | `webshop_uuid`, `buy_order_uuid` |
| `BuyOrderService_fetchExportSettings` | GET | `webshop_uuid` |
| `BuyOrderService_findProductsNotInOrder` | POST | `webshop_uuid`, `buy_order_uuid` |
| `BuyOrderService_multipleBuyOrderLinesUpdate` | PATCH | `webshop_uuid`, `buy_order_uuid` |
| `BuyOrderService_replaceBuyOrderInvoiceMatch` | PUT | `webshop_uuid`, `buy_order_uuid` |
| `BuyOrderService_saveExportSettings` | PUT | `webshop_uuid` |
| `BuyOrderService_sendBuyOrderEmail` | POST | `webshop_uuid`, `buy_order_uuid` |
| `BuyOrderService_update` | PATCH | `webshop_uuid`, `buy_order_uuid` |

### ComposedAssemblyOrderService

| Operation | Method | Identifiers required |
|---|---|---|
| `ComposedAssemblyOrderService_findConceptAssemblyAvailableProducts` | POST | `webshop_uuid`, `buy_order_concept_uuid` |
| `ComposedAssemblyOrderService_findConceptAssemblyOrderLines` | POST | `webshop_uuid`, `buy_order_concept_uuid` |
| `ComposedAssemblyOrderService_findDeliveryAssemblyOrderLines` | POST | `webshop_uuid`, `buy_order_uuid` |
| `ComposedAssemblyOrderService_findManualAssemblyAvailableProducts` | POST | `webshop_uuid`, `supplier_uuid` |
| `ComposedAssemblyOrderService_findManualAssemblyOrderSessionProducts` | POST | `webshop_uuid`, `supplier_uuid`, `session_uuid` |
| `ComposedAssemblyOrderService_findProposedAssemblyAvailableProducts` | POST | `webshop_uuid`, `supplier_uuid` |
| `ComposedAssemblyOrderService_findProposedAssemblyOrderLines` | POST | `webshop_uuid`, `supplier_uuid` |
| `ComposedAssemblyOrderService_findUndeliveredAssemblyOrderLines` | POST | `webshop_uuid`, `buy_order_uuid` |

### DashboardService

| Operation | Method | Identifiers required |
|---|---|---|
| `DashboardService_getLatestWebshopMetrics` | GET | `webshop_uuid` |
| `DashboardService_getWebshopCategoriesTimeseries` | GET | `webshop_uuid` |

### DeliveryServiceV2

| Operation | Method | Identifiers required |
|---|---|---|
| `DeliveryServiceV2_findCompactDeliveryOverviews` | POST | `webshop_uuid` |
| `DeliveryServiceV2_findDeliveredBuyOrderLines` | POST | `webshop_uuid`, `buy_order_uuid` |
| `DeliveryServiceV2_findDeliveriesOverviewSummary` | GET | `webshop_uuid` |
| `DeliveryServiceV2_findDeliveryOverviews` | POST | `webshop_uuid` |
| `DeliveryServiceV2_findIssues` | GET | `webshop_uuid` |
| `DeliveryServiceV2_findProductDeliveryOverviews` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `DeliveryServiceV2_findUndeliveredBuyOrderLines` | POST | `webshop_uuid`, `buy_order_uuid` |
| `DeliveryServiceV2_getOrderDeliveryDetails` | GET | `webshop_uuid`, `buy_order_uuid` |
| `DeliveryServiceV2_saveAndCompleteOrder` | POST | `webshop_uuid`, `buy_order_uuid` |
| `DeliveryServiceV2_saveDeliveries` | POST | `webshop_uuid`, `buy_order_uuid` |

### EmbeddableService

| Operation | Method | Identifiers required |
|---|---|---|
| `EmbeddableService_findAll` | GET | `webshop_uuid` |
| `EmbeddableService_generateSecurityContext` | POST | `webshop_uuid`, `embeddable_id` |

### HubspotService

| Operation | Method | Identifiers required |
|---|---|---|
| `HubspotService_GenerateVisitorToken` | POST | — |

### ManualOrderServiceV2

| Operation | Method | Identifiers required |
|---|---|---|
| `ManualOrderServiceV2_findAvailableProducts` | POST | `webshop_uuid`, `supplier_uuid` |
| `ManualOrderServiceV2_findManualOrderOverview` | GET | `webshop_uuid`, `supplier_uuid`, `session_uuid` |
| `ManualOrderServiceV2_findManualOrderSessionProducts` | POST | `webshop_uuid`, `supplier_uuid`, `session_uuid` |

### OrderEditorSessionServiceV2

| Operation | Method | Identifiers required |
|---|---|---|
| `OrderEditorSessionServiceV2_generateSession` | POST | `webshop_uuid` |
| `OrderEditorSessionServiceV2_update` | PATCH | `webshop_uuid`, `session_uuid` |

### OrderMomentService

| Operation | Method | Identifiers required |
|---|---|---|
| `OrderMomentService_findAgendaReplanDetails` | GET | `webshop_uuid`, `supplier_uuid` |
| `OrderMomentService_update` | PATCH | `webshop_uuid`, `order_moment_uuid` |
| `OrderMomentService_userManualReplanAgenda` | POST | `webshop_uuid`, `supplier_uuid` |

### PromotionService

| Operation | Method | Identifiers required |
|---|---|---|
| `PromotionService_createPromotionWebshopProducts` | POST | `webshop_uuid` |
| `PromotionService_delete` | DELETE | `promotion_uuid` |
| `PromotionService_deletePromotionWebshopProduct` | DELETE | `webshop_uuid`, `promotion_uuid`, `webshop_product_uuid` |
| `PromotionService_deletePromotions` | POST | — |
| `PromotionService_exportProductPromotions` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `PromotionService_exportPromotions` | POST | `webshop_uuid` |
| `PromotionService_updatePromotionWebshopProducts` | PATCH | `webshop_uuid` |
| `PromotionService_updateWebshopProducts` | POST | `uuid` |

### PromotionServiceV2

| Operation | Method | Identifiers required |
|---|---|---|
| `PromotionServiceV2_create` | POST | — |
| `PromotionServiceV2_findAll` | POST | `webshop_uuid` |
| `PromotionServiceV2_findAllWebshopProductPromotions` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `PromotionServiceV2_findAllWebshopProductUnassociatedPromotions` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `PromotionServiceV2_findOne` | GET | `promotion_uuid` |
| `PromotionServiceV2_update` | PATCH | `promotion_uuid` |
| `PromotionServiceV2_updatePromotions` | PATCH | — |

### ProposedBuyOrderServiceV2

| Operation | Method | Identifiers required |
|---|---|---|
| `ProposedBuyOrderServiceV2_estimateFillMyContainerReplenishmentPeriod` | GET | `webshop_uuid`, `supplier_uuid` |
| `ProposedBuyOrderServiceV2_findAllCompactProposedOrdersOverviews` | POST | `webshop_uuid` |
| `ProposedBuyOrderServiceV2_findAllProposedBuyOrdersOverviews` | POST | `webshop_uuid` |
| `ProposedBuyOrderServiceV2_findOrdersLinesOverviewSummary` | GET | `webshop_uuid` |
| `ProposedBuyOrderServiceV2_findOrdersOverviewSummary` | GET | `webshop_uuid` |
| `ProposedBuyOrderServiceV2_findProposedBuyOrderAvailableProducts` | POST | `webshop_uuid`, `supplier_uuid` |
| `ProposedBuyOrderServiceV2_findProposedBuyOrderLines` | POST | `webshop_uuid`, `supplier_uuid` |
| `ProposedBuyOrderServiceV2_findProposedBuyOrderOverview` | GET | `webshop_uuid`, `supplier_uuid` |
| `ProposedBuyOrderServiceV2_findProposedOverviewsMetrics` | GET | `webshop_uuid` |
| `ProposedBuyOrderServiceV2_findPurchaseAdvice` | GET | `webshop_uuid`, `webshop_product_uuid` |
| `ProposedBuyOrderServiceV2_findTimeDependentIncomingStockDetails` | POST | `webshop_uuid`, `webshop_product_uuid` |

### PurchaseServiceV2

| Operation | Method | Identifiers required |
|---|---|---|
| `PurchaseServiceV2_buyAndPlan` | POST | `webshop_uuid`, `buy_order_concept_uuid` |
| `PurchaseServiceV2_buyManual` | POST | `webshop_uuid`, `buy_order_concept_uuid` |
| `PurchaseServiceV2_placeOrder` | POST | `webshop_uuid`, `buy_order_concept_uuid`, `order_moment_uuid` |

### RetoolService

| Operation | Method | Identifiers required |
|---|---|---|
| `RetoolService_findAllWorkflows` | GET | `webshop_uuid` |
| `RetoolService_findAvailableWorkflows` | GET | — |

### SalesGraphService

| Operation | Method | Identifiers required |
|---|---|---|
| `SalesGraphService_FetchGraph` | GET | `webshop_uuid`, `webshop_product_uuid` |
| `SalesGraphService_Overview` | GET | `webshop_uuid`, `webshop_product_uuid` |

### StockForecastService

| Operation | Method | Identifiers required |
|---|---|---|
| `StockForecastService_GetProductStockForecastTimeSeries` | GET | `webshop_uuid`, `webshop_product_uuid` |

### StockGraphService

| Operation | Method | Identifiers required |
|---|---|---|
| `StockGraphService_GetProductStockHistoryGraph` | GET | `webshop_uuid`, `webshop_product_uuid` |
| `StockGraphService_GetProductStockOutGraph` | GET | `webshop_uuid`, `webshop_product_uuid` |

### SupplierProductService

| Operation | Method | Identifiers required |
|---|---|---|
| `SupplierProductService_batchCreateSupplierProducts` | POST | `webshop_uuid` |
| `SupplierProductService_batchUpdateSupplierProducts` | PATCH | `webshop_uuid` |
| `SupplierProductService_create` | POST | — |
| `SupplierProductService_delete` | DELETE | `supplier_product_uuid` |
| `SupplierProductService_exportSupplierProducts` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `SupplierProductService_findAllSupplierProducts` | POST | `webshop_uuid` |
| `SupplierProductService_findLinkedSupplierProducts` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `SupplierProductService_findOneSupplierProduct` | GET | `webshop_uuid`, `supplier_product_uuid` |
| `SupplierProductService_multipleUpdate` | POST | — |
| `SupplierProductService_updateUsingUUID` | PATCH | `supplier_product_uuid` |

### SupplierService

| Operation | Method | Identifiers required |
|---|---|---|
| `SupplierService_associateAccounts` | PUT | `webshop_uuid`, `supplier_uuid` |
| `SupplierService_create` | POST | `webshop_uuid` |
| `SupplierService_exportSuppliers` | POST | `webshop_uuid` |
| `SupplierService_findAll` | POST | `webshop_uuid` |
| `SupplierService_findAllSupplierNames` | POST | `webshop_uuid` |
| `SupplierService_findAssociatedAccounts` | POST | `webshop_uuid`, `supplier_uuid` |
| `SupplierService_findDisconnectedWebshopProducts` | POST | `webshop_uuid`, `supplier_uuid` |
| `SupplierService_findOne` | GET | `webshop_uuid`, `supplier_uuid` |
| `SupplierService_findSupplierIssues` | GET | `webshop_uuid` |
| `SupplierService_findSupplierLinkedSupplierProducts` | POST | `webshop_uuid`, `supplier_uuid` |
| `SupplierService_getSupplierDetails` | GET | `webshop_uuid`, `webshop_product_uuid` |
| `SupplierService_update` | PATCH | `webshop_uuid`, `uuid` |
| `SupplierService_updateMultiple` | PATCH | `webshop_uuid` |

### WebshopMetricsService

| Operation | Method | Identifiers required |
|---|---|---|
| `WebshopMetricsService_GetWebshopMetricsBaseLine` | GET | `webshop_uuid` |

### WebshopProductService

| Operation | Method | Identifiers required |
|---|---|---|
| `WebshopProductService_findAll` | POST | `webshop_uuid` |
| `WebshopProductService_findAllComposedProducts` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `WebshopProductService_findAllPartProducts` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `WebshopProductService_findAllPromotionProducts` | POST | `webshop_uuid`, `promotion_uuid` |
| `WebshopProductService_findDisconnectedProductsInPromotion` | POST | `webshop_uuid`, `promotion_uuid` |
| `WebshopProductService_findOne` | GET | `webshop_uuid`, `webshop_product_uuid` |
| `WebshopProductService_findProductAvailablePredecessors` | POST | `webshop_uuid`, `webshop_product_uuid` |
| `WebshopProductService_findProductsCount` | POST | `webshop_uuid` |
| `WebshopProductService_findProductsIssues` | GET | `webshop_uuid` |
| `WebshopProductService_multipleUpdate` | PATCH | `webshop_uuid` |
| `WebshopProductService_update` | PATCH | `webshop_uuid`, `webshop_product_uuid` |

### WebshopService

| Operation | Method | Identifiers required |
|---|---|---|
| `WebshopService_create` | POST | — |
| `WebshopService_findAll` | GET | — |
| `WebshopService_findOne` | GET | `webshop_uuid` |
| `WebshopService_updateAdvancedCategorization` | PATCH | `webshop_uuid` |

### WebshopSimulatorService

| Operation | Method | Identifiers required |
|---|---|---|
| `WebshopSimulatorService_BootstrapSimulator` | POST | `webshop_uuid`, `simulator_type` |
| `WebshopSimulatorService_DeleteAllCategoryClassificationSimulations` | DELETE | `webshop_uuid` |
| `WebshopSimulatorService_DeleteAllDesiredServiceLevelSimulations` | DELETE | `webshop_uuid` |
| `WebshopSimulatorService_DeleteCategoryClassificationSimulation` | DELETE | `webshop_uuid`, `simulation_uuid` |
| `WebshopSimulatorService_DeleteDesiredServiceLevelSimulation` | DELETE | `webshop_uuid`, `simulation_uuid` |
| `WebshopSimulatorService_FindAllCategoryClassificationsActiveSimulations` | GET | `webshop_uuid` |
| `WebshopSimulatorService_FindAllDesiredServiceLevelActiveSimulations` | GET | `webshop_uuid` |
| `WebshopSimulatorService_SimulateCategoryClassification` | POST | `webshop_uuid` |
| `WebshopSimulatorService_SimulateDesiredServiceLevel` | POST | `webshop_uuid` |
