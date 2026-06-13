"use client";
import { useEffect, useState, useCallback } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuthStore } from "@/src/store/auth-store";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import toast from "react-hot-toast";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import {
  Users,
  Store,
  TrendingUp,
  Package,
  UserCheck,
  UserX,
  Search,
  ChevronDown,
  ChevronUp,
} from "lucide-react";

type AdminTab = "overview" | "vendors" | "create-vendor" | "store-reports";

const vendorSchema = z.object({
  full_name: z.string().min(2, "Required"),
  username: z
    .string()
    .min(3)
    .max(30)
    .regex(/^[a-zA-Z0-9_]+$/, "Letters, numbers, _ only"),
  email: z.string().email("Valid email required"),
  password: z
    .string()
    .min(8)
    .regex(/[A-Z]/, "Needs uppercase")
    .regex(/[0-9]/, "Needs number"),
  phone: z.string().optional(),
});
type VendorForm = z.infer<typeof vendorSchema>;

export default function AdminDashboardPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const user = useAuthStore((s) => s.user);
  const isAuth = useAuthStore((s) => s.user !== null);
  const hasHydrated = useAuthStore((s) => s._hasHydrated);

  const urlTab = (searchParams.get("tab") as AdminTab) || "overview";
  const [tab, setTab] = useState<AdminTab>(urlTab);
  const [platform, setPlatform] = useState<any>(null);
  const [stores, setStores] = useState<any[]>([]);
  const [vendors, setVendors] = useState<any[]>([]);
  const [selectedStore, setSelectedStore] = useState<string | null>(null);
  const [storeDetail, setStoreDetail] = useState<any>(null);
  const [vendorSearch, setVendorSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);

  const BASE =
    process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
  const hdr = useCallback(
    () => ({
      Authorization: `Bearer ${localStorage.getItem("access_token") ?? ""}`,
      "Content-Type": "application/json",
    }),
    [],
  );

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<VendorForm>({ resolver: zodResolver(vendorSchema) });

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
    loadAll();
  }, [hasHydrated, isAuth, user]);

  useEffect(() => {
    setTab(urlTab);
  }, [urlTab]);

  function changeTab(t: AdminTab) {
    setTab(t);
    router.push(`/admin?tab=${t}`, { scroll: false });
  }

  async function loadAll() {
    setLoading(true);
    try {
      const [plat, storeData, vendorData] = await Promise.all([
        fetch(`${BASE}/admin/dashboard`, { headers: hdr() }).then((r) =>
          r.json(),
        ),
        fetch(`${BASE}/admin/reports/stores?days=30`, { headers: hdr() }).then(
          (r) => r.json(),
        ),
        fetch(`${BASE}/admin/vendors?page=1&page_size=100`, {
          headers: hdr(),
        }).then((r) => r.json()),
      ]);
      setPlatform(plat);
      setStores(Array.isArray(storeData) ? storeData : []);
      setVendors(vendorData.items ?? []);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }

  async function loadStoreDetail(vendorId: string) {
    const r = await fetch(`${BASE}/admin/reports/stores/${vendorId}?days=30`, {
      headers: hdr(),
    });
    setStoreDetail(await r.json());
  }

  async function onCreateVendor(data: VendorForm) {
    setCreating(true);
    try {
      const res = await fetch(`${BASE}/admin/vendors`, {
        method: "POST",
        headers: hdr(),
        body: JSON.stringify(data),
      });
      if (res.ok) {
        toast.success(`Vendor "${data.full_name}" created!`);
        reset();
        changeTab("vendors");
        loadAll();
      } else {
        const e = await res.json();
        toast.error(e.error?.message ?? "Failed");
      }
    } finally {
      setCreating(false);
    }
  }

  async function toggleVendorStatus(id: string, isActive: boolean) {
    await fetch(`${BASE}/admin/vendors/${id}/status?is_active=${!isActive}`, {
      method: "PATCH",
      headers: hdr(),
    });
    toast.success(isActive ? "Vendor deactivated" : "Vendor activated");
    loadAll();
  }

  if (loading)
    return (
      <div className="max-w-7xl mx-auto px-4 py-8 animate-pulse space-y-4">
        {Array.from({ length: 5 }).map((_, i) => (
          <div
            key={i}
            className="h-20 bg-gray-100 dark:bg-gray-800 rounded-xl"
          />
        ))}
      </div>
    );

  const filteredVendors = vendors.filter(
    (v) =>
      v.full_name.toLowerCase().includes(vendorSearch.toLowerCase()) ||
      v.email.toLowerCase().includes(vendorSearch.toLowerCase()),
  );

  const TABS: { key: AdminTab; label: string }[] = [
    { key: "overview", label: "Overview" },
    { key: "vendors", label: `Vendors (${vendors.length})` },
    { key: "create-vendor", label: "+ Create Vendor" },
    { key: "store-reports", label: "Store Reports" },
  ];

  return (
    <div className="max-w-7xl mx-auto px-4 py-8 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
          Admin Panel
        </h1>
        <p className="text-sm text-gray-500 mt-0.5">{user?.email}</p>
      </div>

      {/* KPIs */}
      {platform && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
          {[
            { label: "Vendors", value: platform.vendors },
            { label: "Customers", value: platform.customers },
            { label: "Products", value: platform.products },
            {
              label: "Revenue (30d)",
              value: `$${platform.revenue_30d.toFixed(2)}`,
            },
            { label: "Orders (30d)", value: platform.orders_30d },
          ].map(({ label, value }) => (
            <div
              key={label}
              className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-4"
            >
              <p className="text-xs text-gray-500 mb-1">{label}</p>
              <p className="text-xl font-bold text-gray-900 dark:text-white">
                {value}
              </p>
            </div>
          ))}
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 bg-gray-100 dark:bg-gray-800 p-1 rounded-xl w-fit flex-wrap">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => changeTab(t.key)}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${tab === t.key ? "bg-white dark:bg-gray-700 text-gray-900 dark:text-white shadow-sm" : "text-gray-500 hover:text-gray-700"}`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Overview */}
      {tab === "overview" && stores.length > 0 && (
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
          <h2 className="font-semibold text-gray-900 dark:text-white mb-5">
            Top Stores by Revenue (30d)
          </h2>
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={stores.slice(0, 10)}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
              <XAxis dataKey="vendor_name" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
              <Tooltip
                formatter={(v: any) => [`$${Number(v).toFixed(2)}`, "Revenue"]}
              />
              <Bar dataKey="revenue" fill="#ed7620" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
      {tab === "overview" && stores.length === 0 && (
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-12 text-center">
          <Store className="w-12 h-12 mx-auto mb-3 text-gray-200 dark:text-gray-700" />
          <p className="text-gray-500">
            No vendor stores yet. Create a vendor to get started.
          </p>
          <button
            onClick={() => changeTab("create-vendor")}
            className="mt-4 text-sm text-orange-500 font-medium hover:text-orange-600"
          >
            Create first vendor →
          </button>
        </div>
      )}

      {/* Vendors */}
      {tab === "vendors" && (
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
          <div className="p-5 border-b border-gray-100 dark:border-gray-800 flex gap-3 items-center justify-between flex-wrap">
            <h2 className="font-semibold text-gray-900 dark:text-white">
              Vendor Accounts
            </h2>
            <div className="relative w-full sm:w-64">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
              <input
                type="search"
                placeholder="Search vendors…"
                value={vendorSearch}
                onChange={(e) => setVendorSearch(e.target.value)}
                className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 focus:outline-none focus:ring-2 focus:ring-orange-500"
              />
            </div>
          </div>
          {filteredVendors.length === 0 ? (
            <div className="py-12 text-center text-gray-400">
              No vendors found
            </div>
          ) : (
            filteredVendors.map((v: any) => (
              <div
                key={v.id}
                className="flex items-center justify-between px-5 py-4 border-b border-gray-50 dark:border-gray-800 last:border-0 hover:bg-gray-50 dark:hover:bg-gray-800/30"
              >
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-full bg-orange-100 flex items-center justify-center text-orange-600 font-bold text-sm">
                    {v.full_name.charAt(0)}
                  </div>
                  <div>
                    <p className="font-medium text-sm text-gray-900 dark:text-white">
                      {v.full_name}
                    </p>
                    <p className="text-xs text-gray-400">{v.email}</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`text-xs px-2 py-1 rounded-full font-medium ${v.is_active ? "bg-green-100 text-green-700" : "bg-gray-100 text-gray-500"}`}
                  >
                    {v.is_active ? "Active" : "Inactive"}
                  </span>
                  <button
                    onClick={() => toggleVendorStatus(v.id, v.is_active)}
                    className={`p-1.5 rounded-lg ${v.is_active ? "text-gray-400 hover:text-red-500" : "text-gray-400 hover:text-green-500"}`}
                  >
                    {v.is_active ? (
                      <UserX className="w-4 h-4" />
                    ) : (
                      <UserCheck className="w-4 h-4" />
                    )}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {/* Create Vendor */}
      {tab === "create-vendor" && (
        <div className="max-w-lg">
          <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
            <h2 className="font-semibold text-gray-900 dark:text-white mb-1">
              Create Vendor Account
            </h2>
            <p className="text-sm text-gray-500 mb-6">
              Vendor gets immediate access to their portal.
            </p>
            <form onSubmit={handleSubmit(onCreateVendor)} className="space-y-4">
              {[
                {
                  name: "full_name" as const,
                  label: "Full Name / Store Name",
                  type: "text",
                },
                { name: "username" as const, label: "Username", type: "text" },
                {
                  name: "email" as const,
                  label: "Email Address",
                  type: "email",
                },
                {
                  name: "password" as const,
                  label: "Password",
                  type: "password",
                },
                {
                  name: "phone" as const,
                  label: "Phone (optional)",
                  type: "tel",
                },
              ].map((f) => (
                <div key={f.name}>
                  <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                    {f.label}
                  </label>
                  <input
                    {...register(f.name)}
                    type={f.type}
                    className="w-full px-3 py-2.5 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
                  />
                  {errors[f.name] && (
                    <p className="text-xs text-red-500 mt-1">
                      {errors[f.name]?.message}
                    </p>
                  )}
                </div>
              ))}
              <button
                type="submit"
                disabled={creating}
                className="w-full bg-orange-500 hover:bg-orange-600 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl"
              >
                {creating ? "Creating…" : "Create Vendor Account"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Store Reports */}
      {tab === "store-reports" && (
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
          <div className="p-5 border-b border-gray-100 dark:border-gray-800">
            <h2 className="font-semibold text-gray-900 dark:text-white">
              All Stores · Last 30 Days
            </h2>
          </div>
          {stores.length === 0 ? (
            <div className="py-12 text-center text-gray-400">No stores yet</div>
          ) : (
            stores.map((store: any) => (
              <div
                key={store.vendor_id}
                className="border-b border-gray-50 dark:border-gray-800 last:border-0"
              >
                <button
                  onClick={() => {
                    if (selectedStore === store.vendor_id) {
                      setSelectedStore(null);
                      setStoreDetail(null);
                    } else {
                      setSelectedStore(store.vendor_id);
                      loadStoreDetail(store.vendor_id);
                    }
                  }}
                  className="w-full flex items-center justify-between px-5 py-4 hover:bg-gray-50 dark:hover:bg-gray-800/30 text-left"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-full bg-purple-100 flex items-center justify-center text-purple-600 font-bold text-xs">
                      {store.vendor_name.charAt(0)}
                    </div>
                    <div>
                      <p className="font-medium text-sm text-gray-900 dark:text-white">
                        {store.vendor_name}
                      </p>
                      <p className="text-xs text-gray-400">
                        {store.product_count} products · {store.order_count}{" "}
                        orders
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-bold text-gray-900 dark:text-white">
                      ${store.revenue.toFixed(2)}
                    </span>
                    {selectedStore === store.vendor_id ? (
                      <ChevronUp className="w-4 h-4 text-gray-400" />
                    ) : (
                      <ChevronDown className="w-4 h-4 text-gray-400" />
                    )}
                  </div>
                </button>
                {selectedStore === store.vendor_id && storeDetail && (
                  <div className="px-5 pb-5 bg-gray-50 dark:bg-gray-800/30 border-t border-gray-100 dark:border-gray-800">
                    <div className="pt-4 grid grid-cols-1 lg:grid-cols-2 gap-4">
                      <div>
                        <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">
                          Daily Revenue
                        </h3>
                        {storeDetail.daily_revenue?.length > 0 ? (
                          <ResponsiveContainer width="100%" height={140}>
                            <BarChart data={storeDetail.daily_revenue}>
                              <XAxis
                                dataKey="date"
                                tickFormatter={(d) => d.slice(5)}
                                tick={{ fontSize: 10 }}
                              />
                              <YAxis
                                tick={{ fontSize: 10 }}
                                tickFormatter={(v) => `$${v}`}
                              />
                              <Tooltip
                                formatter={(v: any) => [
                                  `$${Number(v).toFixed(2)}`,
                                ]}
                              />
                              <Bar
                                dataKey="revenue"
                                fill="#ed7620"
                                radius={[2, 2, 0, 0]}
                              />
                            </BarChart>
                          </ResponsiveContainer>
                        ) : (
                          <p className="text-sm text-gray-400 py-4 text-center">
                            No sales this period
                          </p>
                        )}
                      </div>
                      <div>
                        <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">
                          Top Products
                        </h3>
                        <div className="space-y-2">
                          {(storeDetail.top_products ?? [])
                            .slice(0, 5)
                            .map((p: any, i: number) => (
                              <div
                                key={i}
                                className="flex justify-between text-sm"
                              >
                                <span className="truncate text-gray-700 dark:text-gray-300">
                                  {i + 1}. {p.name}
                                </span>
                                <span className="font-semibold ml-2 text-gray-900 dark:text-white">
                                  ${p.revenue.toFixed(2)}
                                </span>
                              </div>
                            ))}
                          {!storeDetail.top_products?.length && (
                            <p className="text-sm text-gray-400">
                              No sales yet
                            </p>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
