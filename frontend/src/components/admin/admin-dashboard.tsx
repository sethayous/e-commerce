"use client";
// This is the one 'use client' boundary for the whole admin feature.
// Everything imported below (KpiGrid, AdminTabs, OverviewTab, etc.) runs
// on the client too, even without their own 'use client' directive —
// once a Server Component (app/admin/page.tsx) renders a Client
// Component, that whole subtree is client-rendered. Only files that use
// hooks directly (vendors-tab, store-reports-tab, create-vendor-tab, and
// everything in hooks/) redeclare it, mostly for clarity.
import { useAdminGuard } from "@/src/hooks/use-admin-guard";
import { useAdminTab } from "@/src/hooks/use-admin-tab";
import { usePlatformStats } from "@/src/hooks/use-platform-stats";
import { useStoreReports } from "@/src/hooks/use-store-reports";
import { useToggleVendorStatus, useVendors } from "@/src/hooks/use-vendors";
import { AdminDashboardSkeleton } from "./admin-dashboard-skeleton";
import { KpiGrid } from "./kpi-grid";
import { AdminTabs } from "./admin-tabs";
import { OverviewTab } from "./overview-tab";
import { VendorsTab } from "./vendors-tab";
import { CreateVendorTab } from "./create-vendor-tab";
import { StoreReportsTab } from "./store-reports-tab";
import { RecommendationStatusCard } from "./recommendation-status-card";

export function AdminDashboard() {
  const { user, isAuthorized } = useAdminGuard();
  const { tab, changeTab } = useAdminTab();

  const { data: platform, isLoading: platformLoading } =
    usePlatformStats(isAuthorized);
  const { data: stores = [], isLoading: storesLoading } = useStoreReports(
    30,
    isAuthorized,
  );
  const { data: vendors = [], isLoading: vendorsLoading } =
    useVendors(isAuthorized);
  const { mutate: toggleVendorStatus } = useToggleVendorStatus();

  // Stay on the skeleton until the guard has authorized the user AND the
  // three initial queries have resolved — mirrors the original page's
  // single `loading` flag, which covered both cases.
  const loading =
    !isAuthorized || platformLoading || storesLoading || vendorsLoading;

  if (loading) return <AdminDashboardSkeleton />;

  return (
    <div className="max-w-7xl mx-auto px-4 py-8 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
          Admin Panel
        </h1>
        <p className="text-sm text-gray-500 mt-0.5">{user?.email}</p>
      </div>

      {platform && <KpiGrid platform={platform} />}

      <AdminTabs
        activeTab={tab}
        vendorCount={vendors.length}
        onChange={changeTab}
      />

      {tab === "overview" && (
        <div className="space-y-6">
          <RecommendationStatusCard enabled={isAuthorized} />
          <OverviewTab
            stores={stores}
            onCreateVendorClick={() => changeTab("create-vendor")}
          />
        </div>
      )}

      {tab === "vendors" && (
        <VendorsTab
          vendors={vendors}
          onToggleStatus={(id, isActive) =>
            toggleVendorStatus({ id, isActive })
          }
        />
      )}

      {tab === "create-vendor" && (
        <CreateVendorTab onCreated={() => changeTab("vendors")} />
      )}

      {tab === "store-reports" && <StoreReportsTab stores={stores} />}
    </div>
  );
}
