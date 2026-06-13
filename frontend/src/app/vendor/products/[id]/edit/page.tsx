"use client";
import { useEffect, useState, useCallback } from "react";
import { useParams, useRouter } from "next/navigation";
import { useAuthStore } from "@/src/store/auth-store";
import Link from "next/link";
import toast from "react-hot-toast";
import { ArrowLeft, Save, Upload } from "lucide-react";

export default function EditProductPage() {
  const params = useParams();
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const hasHydrated = useAuthStore((s) => s._hasHydrated);
  const isAuth = useAuthStore((s) => s.user !== null);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [product, setProduct] = useState<any>(null);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: "",
    description: "",
    short_description: "",
    base_price: "",
    sale_price: "",
    is_active: true,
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
    if (!hasHydrated) return;
    if (!isAuth) {
      router.push("/auth/login");
      return;
    }
    if (user && !["vendor", "admin", "super_admin"].includes(user.role)) {
      router.push("/");
      return;
    }

    fetch(`${BASE}/vendor/products/${params.id}`, {
      headers: {
        Authorization: `Bearer ${localStorage.getItem("access_token") ?? ""}`,
      },
    })
      .then((r) => {
        if (!r.ok) throw new Error("Product not found or not yours");
        return r.json();
      })
      .then((data) => {
        setProduct(data);
        setForm({
          name: data.name ?? "",
          description: data.description ?? "",
          short_description: data.short_description ?? "",
          base_price: data.base_price?.toString() ?? "",
          sale_price: data.sale_price?.toString() ?? "",
          is_active: data.is_active ?? true,
          is_featured: data.is_featured ?? false,
        });
      })
      .catch((e) => toast.error(e.message))
      .finally(() => setLoading(false));
  }, [hasHydrated, isAuth, user, params.id]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const body: any = {
        name: form.name || undefined,
        description: form.description || null,
        short_description: form.short_description || null,
        base_price: form.base_price ? String(form.base_price) : undefined,
        sale_price: form.sale_price ? String(form.sale_price) : null,
        is_active: form.is_active,
        is_featured: form.is_featured,
      };

      const r = await fetch(`${BASE}/products/${params.id}`, {
        method: "PATCH",
        headers: hdr(),
        body: JSON.stringify(body),
      });
      if (!r.ok) {
        const e = await r.json();
        throw new Error(e.error?.message ?? `Update failed (${r.status})`);
      }

      // Upload image if provided
      if (imageFile) {
        const fd = new FormData();
        fd.append("file", imageFile);
        fd.append("is_primary", "true");
        await fetch(`${BASE}/products/${params.id}/images/upload`, {
          method: "POST",
          headers: {
            Authorization: `Bearer ${localStorage.getItem("access_token") ?? ""}`,
          },
          body: fd,
        });
      }

      toast.success("Product updated!");
      router.push("/vendor?tab=products");
    } catch (err: any) {
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  }

  const cls =
    "w-full px-3 py-2.5 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-sm text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-orange-500";

  if (!hasHydrated || loading)
    return (
      <div className="max-w-2xl mx-auto px-4 py-8 space-y-4 animate-pulse">
        <div className="h-6 bg-gray-200 dark:bg-gray-800 rounded w-32" />
        {Array.from({ length: 6 }).map((_, i) => (
          <div
            key={i}
            className="h-12 bg-gray-100 dark:bg-gray-800 rounded-xl"
          />
        ))}
      </div>
    );

  if (!product)
    return (
      <div className="max-w-2xl mx-auto px-4 py-16 text-center">
        <p className="text-gray-500 mb-4">Product not found.</p>
        <Link
          href="/vendor?tab=products"
          className="text-orange-500 font-medium"
        >
          ← Back to products
        </Link>
      </div>
    );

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
          Edit Product
        </h1>
        <p className="text-sm text-gray-500 mt-0.5">SKU: {product.sku}</p>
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
              aria-label="name"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              required
              className={cls}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              Short Description
            </label>
            <input
              aria-label="short description"
              value={form.short_description}
              onChange={(e) =>
                setForm({ ...form, short_description: e.target.value })
              }
              className={cls}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              Full Description
            </label>
            <textarea
              aria-label="description"
              value={form.description}
              onChange={(e) =>
                setForm({ ...form, description: e.target.value })
              }
              rows={4}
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
                placeholder="0.00"
                type="number"
                step="0.01"
                min="0.01"
                required
                value={form.base_price}
                onChange={(e) =>
                  setForm({ ...form, base_price: e.target.value })
                }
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
                onChange={(e) =>
                  setForm({ ...form, sale_price: e.target.value })
                }
                placeholder="Leave blank for no sale"
                className={cls}
              />
            </div>
          </div>
          <p className="text-xs text-gray-400">
            Current: Base ${product.base_price?.toFixed(2)}
            {product.sale_price
              ? ` · Sale $${product.sale_price?.toFixed(2)}`
              : ""}
          </p>
        </div>

        {/* Image Upload */}
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
          <h2 className="font-semibold text-gray-900 dark:text-white text-sm uppercase tracking-wide mb-4">
            Product Image
          </h2>
          <div className="space-y-3">
            {imagePreview ? (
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
                  className="absolute top-1 right-1 w-6 h-6 rounded-full bg-red-500 text-white text-xs flex items-center justify-center"
                >
                  ✕
                </button>
              </div>
            ) : null}
            <input
              type="file"
              aria-label="file"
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
              Upload new image to replace current. JPG, PNG, WEBP up to 5 MB.
            </p>
          </div>
        </div>

        {/* Visibility */}
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6 space-y-3">
          <h2 className="font-semibold text-gray-900 dark:text-white text-sm uppercase tracking-wide">
            Visibility
          </h2>
          {[
            {
              key: "is_active" as const,
              label: "Active",
              desc: "Visible to customers in store",
            },
            {
              key: "is_featured" as const,
              label: "Featured",
              desc: "Show in featured products section",
            },
          ].map(({ key, label, desc }) => (
            <label
              key={key}
              className="flex items-center justify-between cursor-pointer py-2"
            >
              <div>
                <p className="text-sm font-medium text-gray-700 dark:text-gray-300">
                  {label}
                </p>
                <p className="text-xs text-gray-400">{desc}</p>
              </div>
              <input
                type="checkbox"
                checked={form[key] as boolean}
                onChange={(e) => setForm({ ...form, [key]: e.target.checked })}
                className="w-4 h-4 rounded border-gray-300 text-orange-500 focus:ring-orange-400"
              />
            </label>
          ))}
        </div>

        <div className="flex gap-3">
          <Link
            href="/vendor?tab=products"
            className="flex-1 text-center py-2.5 rounded-xl border border-gray-200 dark:border-gray-700 text-sm font-medium text-gray-700 dark:text-gray-300 hover:bg-gray-50"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={saving}
            className="flex-1 flex items-center justify-center gap-2 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 disabled:opacity-60 text-white text-sm font-semibold"
          >
            <Save className="w-4 h-4" />
            {saving ? "Saving…" : "Save Changes"}
          </button>
        </div>
      </form>
    </div>
  );
}
