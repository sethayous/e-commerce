"use client";
// The one 'use client' boundary for the vendor portal feature. Children
// don't need their own directive since they're already inside a Client
// Component tree — except ProductsTab, which calls hooks directly and
// redeclares it for clarity (see admin-dashboard.tsx for the same note).
import { useVendorGuard } from "@/src/hooks/use-vendor-guard";
import { useVendorTab } from "@/src/hooks/use-vendor-tab";
import { useVendorDashboard } from "@/src/hooks/use-vendor-dashboard";
import {
  useDailyRevenue,
  useMonthlyRevenue,
} from "@/src/hooks/use-vendor-revenue";
import {
  useOrderSummary,
  useVendorOrders,
} from "@/src/hooks/use-vendor-orders";
import { useExportReport } from "@/src/hooks/use-export-report";
import { useVendorOrderNotifications } from "@/src/hooks/use-vendor-order-notifications";
import { VendorDashboardSkeleton } from "./vendor-dashboard-skeleton";
import { VendorHeader } from "./vendor-header";
import { KpiGrid } from "./kpi-grid";
import { OrderStatusBreakdown } from "./order-status-breakdown";
import { VendorTabs } from "./vendor-tabs";
import { OverviewTab } from "./overview-tab";
import { OrdersTab } from "./orders-tab";
import { ProductsTab } from "./products-tab";
import { StoreSettingsTab } from "./store-settings-tab";

export function VendorDashboard() {
  const { user, isAuthorized } = useVendorGuard();
  const { tab, changeTab } = useVendorTab();

  const { data: dashboard, isLoading: dashboardLoading } =
    useVendorDashboard(isAuthorized);
  const { data: dailyData = [], isLoading: dailyLoading } = useDailyRevenue(
    30,
    isAuthorized,
  );
  const { data: monthlyData = [], isLoading: monthlyLoading } =
    useMonthlyRevenue(isAuthorized);
  const { data: orders = [], isLoading: ordersLoading } =
    useVendorOrders(isAuthorized);
  const { data: orderSummary, isLoading: summaryLoading } =
    useOrderSummary(isAuthorized);
  const { mutate: exportReport, isPending: exporting } = useExportReport();
  const {
    unreadCount,
    permission,
    enableNotifications,
    clearUnread,
  } = useVendorOrderNotifications(orders, isAuthorized);

  // Mirrors the original page's single `loading` flag, which covered the
  // guard check plus every eagerly-loaded query. Products is deliberately
  // excluded — it loads lazily inside ProductsTab, same as the original.
  const loading =
    !isAuthorized ||
    dashboardLoading ||
    dailyLoading ||
    monthlyLoading ||
    ordersLoading ||
    summaryLoading;

  if (loading) return <VendorDashboardSkeleton />;

  return (
    <div className="max-w-7xl mx-auto px-4 py-8 space-y-6">
      <VendorHeader
        fullName={user?.full_name}
        email={user?.email}
        onExport={() => exportReport(30)}
        exporting={exporting}
        unreadOrders={unreadCount}
        notificationsEnabled={permission === "granted"}
        onNotificationsClick={() => {
          if (permission === "granted") clearUnread();
          else void enableNotifications();
        }}
      />

      {dashboard && <KpiGrid dashboard={dashboard} />}

      {orderSummary && <OrderStatusBreakdown summary={orderSummary} />}

      <VendorTabs activeTab={tab} onChange={changeTab} />

      {tab === "overview" && (
        <OverviewTab dailyData={dailyData} monthlyData={monthlyData} />
      )}
      {tab === "orders" && <OrdersTab orders={orders} />}
      {tab === "products" && <ProductsTab />}
      {tab === "store" && <StoreSettingsTab />}
    </div>
  );
}
