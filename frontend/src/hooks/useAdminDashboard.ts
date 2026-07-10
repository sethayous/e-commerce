import { useCallback, useState } from "react";
import {
  BASE,
  authHeaders,
  getStoreDetail,
  getStoreDetail,
} from "../lib/admin";
import toast from "react-hot-toast";

export default function AdminDashboard() {
  const [platform, setPlatform] = useState<any>(null);
  const [stores, setStores] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [vendors, setVendors] = useState<any[]>([]);

  const [storeDetail, setStoreDetail] = useState<StoreDetail | null>(null);

  async function loadAll() {
    setLoading(true);
    try {
      const [plat, storeData, vendorData] = await Promise.all([
        fetch(`${BASE}/admin/dashboard`, { headers: authHeaders() }).then((r) =>
          r.json(),
        ),
        fetch(`${BASE}/admin/reports/stores?days=30`, {
          headers: authHeaders(),
        }).then((r) => r.json()),
        fetch(`${BASE}/admin/vendors?page_size=100`, {
          headers: authHeaders(),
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

  const loadStoreDetail = useCallback(async (vendorId: string) => {
    try {
      const detail = await getStoreDetail(vendorId);
      setStoreDetail(detail);
    } catch (err) {
      console.error(err);
      toast.error("Unable to load store report");
    }
  }, []);
  return {
    storeDetail,
    loadStoreDetail,
  };
}
