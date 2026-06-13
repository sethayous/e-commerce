"use client";
import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import toast from "react-hot-toast";
import { useAuthStore } from "@/src/store/auth-store";
import { ArrowLeft, Plus } from "lucide-react";

export default function NewProductPage() {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const isAuth = useAuthStore((s) => s.user !== null);

  const [categories, setCategories] = useState<any[]>([]);
  const [saving, setSaving] = useState(false);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [productId, setProductId] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: "",
    description: "",
    short_description: "",
    base_price: "",
    sale_price: "",
    sku: "",
    category_id: "",
    is_featured: false,
  });

  const BASE =
    process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
  const hdr = useCallback(
    () => ({
      Authorization: `Bearer ${localStorage.getItem("access_token") ?? ""}`,
      "Content-Type": "application/json",
    }),
    [],
  );

  useEffect(() => {
    if (!isAuth) {
      router.push("/auth/login");
      return;
    }
    if (user && !["vendor", "admin", "super_admin"].includes(user.role)) {
      router.push("/");
      return;
    }
    // Load categories for dropdown
    fetch(`${BASE}/categories`, { headers: hdr() })
      .then((r) => r.json())
      .then(setCategories)
      .catch(() => {});
  }, [isAuth, user]);

  function update(field: string, value: any) {
    setForm((prev) => ({ ...prev, [field]: value }));
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!form.category_id) {
      toast.error("Please select a category");
      return;
    }
    setSaving(true);
    try {
      const body = {
        category_id: form.category_id,
        name: form.name,
        description: form.description || null,
        short_description: form.short_description || null,
        base_price: form.base_price,
        sale_price: form.sale_price || null,
        sku: form.sku,
        is_featured: form.is_featured,
      };
      const r = await fetch(`${BASE}/products`, {
        method: "POST",
        headers: hdr(),
        body: JSON.stringify(body),
      });
      if (!r.ok) {
        const e = await r.json();
        throw new Error(e.error?.message ?? "Failed to create product");
      }
      const data = await r.json();
      const newProductId = data.id ?? data.product_id;
      // Upload image if provided
      if (imageFile && newProductId) {
        const formData = new FormData();
        formData.append("file", imageFile);
        formData.append("is_primary", "true");
        await fetch(`${BASE}/products/${newProductId}/images/upload`, {
          method: "POST",
          headers: {
            Authorization: `Bearer ${localStorage.getItem("access_token") ?? ""}`,
          },
          body: formData,
        });
      }
      toast.success("Product created successfully!");
      router.push("/vendor?tab=products");
    } catch (err: any) {
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  }

  const cls =
    "w-full px-3 py-2.5 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-sm text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-orange-500";

  return (
    <div className="max-w-2xl mx-auto px-4 py-8">
      <div className="mb-6">
        <Link
          href="/vendor?tab=products"
          className="inline-flex items-center gap-1.5 text-sm text-gray-500 hover:text-orange-600 mb-4"
        >
          <ArrowLeft className="w-4 h-4" /> Back to Products
        </Link>
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
          Add New Product
        </h1>
        <p className="text-sm text-gray-500 mt-0.5">
          Fill in the details to list your product
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5">
        {/* Basic Info */}
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6 space-y-4">
          <h2 className="font-semibold text-gray-900 dark:text-white text-sm uppercase tracking-wide">
            Basic Info
          </h2>
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              Product Name *
            </label>
            <input
              value={form.name}
              onChange={(e) => update("name", e.target.value)}
              required
              placeholder="e.g. Premium Wireless Headphones"
              className={cls}
            />
          </div>
          <div>
            <label
              htmlFor="category"
              className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
            >
              Category *
            </label>
            <select
              id="category"
              value={form.category_id}
              onChange={(e) => update("category_id", e.target.value)}
              required
              className={cls}
            >
              <option value="">Select a category…</option>
              {categories.map((c: any) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              SKU *
            </label>
            <input
              value={form.sku}
              onChange={(e) => update("sku", e.target.value)}
              required
              placeholder="e.g. WH-1000XM5-BLK"
              className={cls}
            />
            <p className="text-xs text-gray-400 mt-1">
              Unique product identifier / stock code
            </p>
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              Short Description
            </label>
            <input
              value={form.short_description}
              onChange={(e) => update("short_description", e.target.value)}
              placeholder="One-line summary shown in product cards"
              className={cls}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              Full Description
            </label>
            <textarea
              value={form.description}
              onChange={(e) => update("description", e.target.value)}
              rows={4}
              placeholder="Detailed product description, features, specifications…"
              className={cls + " resize-none"}
            />
          </div>
        </div>

        {/* Pricing */}
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6 space-y-4">
          <h2 className="font-semibold text-gray-900 dark:text-white text-sm uppercase tracking-wide">
            Pricing
          </h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                Base Price ($) *
              </label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                required
                value={form.base_price}
                onChange={(e) => update("base_price", e.target.value)}
                placeholder="0.00"
                className={cls}
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                Sale Price ($){" "}
                <span className="text-gray-400 font-normal">optional</span>
              </label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                value={form.sale_price}
                onChange={(e) => update("sale_price", e.target.value)}
                placeholder="Leave blank for no sale"
                className={cls}
              />
            </div>
          </div>
          <p className="text-xs text-gray-400">
            Products with a sale price will show the discount badge
            automatically.
          </p>
        </div>

        {/* Product Image */}
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
          <h2 className="font-semibold text-gray-900 dark:text-white text-sm uppercase tracking-wide mb-4">
            Product Image
          </h2>
          <div className="space-y-3">
            {imagePreview && (
              <div className="relative w-32 h-32 rounded-xl overflow-hidden border border-gray-200 dark:border-gray-700">
                <img
                  src={imagePreview}
                  alt="Preview"
                  className="w-full h-full object-cover"
                />
                <button
                  type="button"
                  onClick={() => {
                    setImageFile(null);
                    setImagePreview(null);
                  }}
                  className="absolute top-1 right-1 w-6 h-6 rounded-full bg-red-500 text-white text-xs flex items-center justify-center hover:bg-red-600"
                >
                  ✕
                </button>
              </div>
            )}
            <input
              aria-label="Product Picture"
              type="file"
              accept="image/*"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) {
                  setImageFile(file);
                  const reader = new FileReader();
                  reader.onload = (ev) =>
                    setImagePreview(ev.target?.result as string);
                  reader.readAsDataURL(file);
                }
              }}
              className="block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-orange-50 file:text-orange-600 hover:file:bg-orange-100"
            />
            <p className="text-xs text-gray-400">
              JPG, PNG, WEBP up to 5 MB. Image will be set as primary.
            </p>
          </div>
        </div>

        {/* Visibility */}
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
          <h2 className="font-semibold text-gray-900 dark:text-white text-sm uppercase tracking-wide mb-3">
            Visibility
          </h2>
          <label className="flex items-center justify-between cursor-pointer py-2">
            <div>
              <p className="text-sm font-medium text-gray-700 dark:text-gray-300">
                Featured Product
              </p>
              <p className="text-xs text-gray-400">
                Display in the featured section on the homepage
              </p>
            </div>
            <input
              type="checkbox"
              checked={form.is_featured}
              onChange={(e) => update("is_featured", e.target.checked)}
              className="w-4 h-4 rounded border-gray-300 text-orange-500 focus:ring-orange-400"
            />
          </label>
          <p className="text-xs text-gray-500 mt-3 p-3 bg-gray-50 dark:bg-gray-800 rounded-lg">
            ✓ Product will be <strong>active and visible</strong> immediately
            after creation.
          </p>
        </div>

        {/* Actions */}
        <div className="flex gap-3">
          <Link
            href="/vendor?tab=products"
            className="flex-1 text-center py-2.5 rounded-xl border border-gray-200 dark:border-gray-700 text-sm font-medium text-gray-700 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={saving}
            className="flex-1 flex items-center justify-center gap-2 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 disabled:opacity-60 text-white text-sm font-semibold transition-colors"
          >
            <Plus className="w-4 h-4" />
            {saving ? "Creating…" : "Create Product"}
          </button>
        </div>
      </form>
    </div>
  );
}
