"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { useAuthStore } from "@/src/store/auth-store";

import { useAdminDashboard } from "@/src/hooks/useAdminDashboard";
import { useVendor } from "@/src/hooks/useVendor";

import DashboardHeader from "@/src/components/admin/DashboardHeader";
import DashboardTabs from "@/src/components/admin/DashboardTabs";
import KPICards from "@/src/components/admin/KPICards";
import VendorList from "@/src/components/admin/VendorList";
import CreateVendorForm from "@/src/components/admin/CreateVendorForm";
import StoreReports from "@/src/components/admin/StoreReports";

import type { AdminTab } from "@/src/types/admin";
import AdminDashboardSkeleton from "@/src/components/admin/AdminDashboardSkeleton";
import RevenueChart from "@/src/components/admin/RevenueChart";

type Props = {
  initialTab: AdminTab;
};

export default function AdminDashboardClient({ initialTab }: Props) {
  const router = useRouter();
  const [tab, setTab] = useState<AdminTab>(initialTab);

  const user = useAuthStore((s) => s.user);
  const isAuth = useAuthStore((s) => s.user !== null);
  const hasHydrated = useAuthStore((s) => s._hasHydrated);

  const { platform } = useAdminDashboard();
  const { stores } = useAdminDashboard();
  const { loading } = useAdminDashboard();

  const { vendors } = useVendor();

  const [selectedStore, setSelectedStore] = useState<string | null>(null);
  const { storeDetail, loadStoreDetail } = useAdminDashboard();
  const { refresh } = useAdminDashboard();

  useEffect(() => {
    if (!hasHydrated) return;

    if (!isAuth) {
      router.push("/auth/login");
      return;
    }

    if (user && !["admin", "super_admin"].includes(user.role)) {
      router.push("/");
      return;
    }

    refresh();
  }, [hasHydrated, isAuth, user]);

  const changeTab = useCallback(
    (tab: AdminTab) => {
      setTab(tab);

      router.replace(`/admin?tab=${tab}`, { scroll: false });
    },
    [router],
  );

  if (loading) {
    return <AdminDashboardSkeleton />;
  }

  return (
    <div className="max-w-7xl mx-auto px-4 py-8 space-y-6">
      <>
        <DashboardHeader />

        <DashboardTabs
          currentTab={tab}
          vendorCount={vendors.length}
          onChange={changeTab}
        />

        {tab === "overview" && (
          <>
            <KPICards platform={platform} />
            <RevenueChart stores={stores} />
          </>
        )}

        {tab === "vendors" && (
          <VendorList vendors={vendors} onToggle={toggleStatus} />
        )}

        {tab === "create-vendor" && (
          <CreateVendorForm
            onCreated={() => {
              refreshVendors();
              changeTab("vendors");
            }}
          />
        )}

        {tab === "store-reports" && (
          <StoreReports
            stores={stores}
            selectedStore={selectedStore}
            storeDetail={storeDetail}
            onSelectStore={setSelectedStore}
            onLoadDetail={loadStoreDetail}
          />
        )}
      </>
    </div>
  );
}
