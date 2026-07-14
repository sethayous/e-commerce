"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Plus, Save } from "lucide-react";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";
import { useRoleGuard } from "@/src/hooks/use-role-guard";
import type { ProductVariant } from "@/src/types/api";
import type { VendorProductDetail } from "@/src/types/vendor";

const ALLOWED_ROLES = ["vendor", "admin", "super_admin"];

export default function EditProductPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { isAuthorized } = useRoleGuard(ALLOWED_ROLES);
  const [product, setProduct] = useState<VendorProductDetail | null>(null);
  const [variants, setVariants] = useState<ProductVariant[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [form, setForm] = useState({
    name: "",
    description: "",
    short_description: "",
    base_price: "",
    sale_price: "",
    weight_kg: "",
    is_active: true,
    is_featured: false,
  });
  const [variantForm, setVariantForm] = useState({
    name: "",
    sku: "",
    initial_quantity: "0",
  });

  const load = useCallback(async () => {
    const [productData, variantData] = await Promise.all([
      api.vendor.product(id),
      api.products.variants(id),
    ]);
    setProduct(productData);
    setVariants(variantData);
    setForm({
      name: productData.name,
      description: productData.description ?? "",
      short_description: productData.short_description ?? "",
      base_price: String(productData.base_price),
      sale_price: productData.sale_price ? String(productData.sale_price) : "",
      weight_kg: productData.weight_kg ? String(productData.weight_kg) : "",
      is_active: productData.is_active,
      is_featured: productData.is_featured,
    });
  }, [id]);

  useEffect(() => {
    if (!isAuthorized) return;
    load()
      .catch((error: Error) => toast.error(error.message))
      .finally(() => setLoading(false));
  }, [isAuthorized, load]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    try {
      const basePrice = Number(form.base_price);
      const salePrice = form.sale_price ? Number(form.sale_price) : null;
      if (salePrice !== null && salePrice >= basePrice) {
        throw new Error("Sale price must be lower than base price");
      }

      await api.products.update(id, {
        name: form.name,
        description: form.description || null,
        short_description: form.short_description || null,
        base_price: form.base_price,
        sale_price: form.sale_price || null,
        weight_kg: form.weight_kg || null,
        is_active: form.is_active,
        is_featured: form.is_featured,
      });

      if (imageFile) {
        await api.products.uploadImage(id, imageFile, {
          altText: form.name,
          isPrimary: true,
        });
      }

      toast.success("Product updated");
      router.push("/vendor?tab=products");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Update failed");
    } finally {
      setSaving(false);
    }
  }

  async function adjustStock(variantId: string) {
    const raw = window.prompt(
      "Enter a signed stock adjustment (for example 10 or -3):",
      "0",
    );
    if (raw === null) return;
    const quantity = Number.parseInt(raw, 10);
    if (!Number.isInteger(quantity) || quantity === 0) {
      toast.error("Enter a non-zero whole number");
      return;
    }
    try {
      await api.inventory.adjust(variantId, {
        quantity,
        transaction_type: "manual_adjustment",
        notes: "Adjusted from vendor product editor",
      });
      await load();
      toast.success("Inventory adjusted");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Adjustment failed");
    }
  }

  async function addVariant(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      const variant = await api.products.createVariant(id, {
        name: variantForm.name,
        sku: variantForm.sku,
        price_modifier: "0.00",
        is_active: true,
        initial_quantity: Number(variantForm.initial_quantity),
        reorder_point: 10,
        reorder_quantity: 50,
      });
      setVariants((current) => [...current, variant]);
      setVariantForm({ name: "", sku: "", initial_quantity: "0" });
      toast.success("Variant created");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not create variant");
    }
  }

  if (!isAuthorized || loading) {
    return <div className="mx-auto max-w-3xl px-4 py-16 text-center text-gray-500">Loading product…</div>;
  }
  if (!product) return null;

  const inputClass =
    "w-full rounded-lg border border-gray-200 bg-white px-3 py-2.5 text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-orange-500 dark:border-gray-700 dark:bg-gray-800 dark:text-white";

  return (
    <div className="mx-auto max-w-3xl space-y-6 px-4 py-8">
      <div>
        <Link href="/vendor?tab=products" className="mb-4 inline-flex items-center gap-1.5 text-sm text-gray-500 hover:text-orange-600">
          <ArrowLeft className="h-4 w-4" /> Back to products
        </Link>
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Edit Product</h1>
        <p className="text-sm text-gray-500">SKU: {product.sku}</p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5">
        <section className="space-y-4 rounded-xl border border-gray-100 bg-white p-6 dark:border-gray-800 dark:bg-gray-900">
          <h2 className="text-sm font-semibold uppercase tracking-wide">Product details</h2>
          <label className="block text-sm font-medium">Name<input required minLength={3} className={`${inputClass} mt-1`} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
          <label className="block text-sm font-medium">Short description<input maxLength={500} className={`${inputClass} mt-1`} value={form.short_description} onChange={(event) => setForm({ ...form, short_description: event.target.value })} /></label>
          <label className="block text-sm font-medium">Description<textarea rows={5} className={`${inputClass} mt-1`} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label>
          <div className="grid gap-4 sm:grid-cols-3">
            <label className="text-sm font-medium">Base price<input required type="number" min="0.01" step="0.01" className={`${inputClass} mt-1`} value={form.base_price} onChange={(event) => setForm({ ...form, base_price: event.target.value })} /></label>
            <label className="text-sm font-medium">Sale price<input type="number" min="0.01" step="0.01" className={`${inputClass} mt-1`} value={form.sale_price} onChange={(event) => setForm({ ...form, sale_price: event.target.value })} /></label>
            <label className="text-sm font-medium">Weight (kg)<input type="number" min="0.001" step="0.001" className={`${inputClass} mt-1`} value={form.weight_kg} onChange={(event) => setForm({ ...form, weight_kg: event.target.value })} /></label>
          </div>
          <div className="flex gap-6 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.is_active} onChange={(event) => setForm({ ...form, is_active: event.target.checked })} /> Active</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.is_featured} onChange={(event) => setForm({ ...form, is_featured: event.target.checked })} /> Featured</label>
          </div>
          <label className="block text-sm font-medium">New primary image<input type="file" accept="image/jpeg,image/png,image/webp" className="mt-2 block w-full text-sm text-gray-500" onChange={(event) => setImageFile(event.target.files?.[0] ?? null)} /></label>
          <button disabled={saving} className="inline-flex items-center gap-2 rounded-xl bg-orange-500 px-6 py-3 font-semibold text-white disabled:opacity-50"><Save className="h-4 w-4" />{saving ? "Saving…" : "Save changes"}</button>
        </section>
      </form>

      <section className="space-y-4 rounded-xl border border-gray-100 bg-white p-6 dark:border-gray-800 dark:bg-gray-900">
        <div>
          <h2 className="font-semibold text-gray-900 dark:text-white">Variants and inventory</h2>
          <p className="text-xs text-gray-500">Available stock is quantity on hand minus reserved quantity.</p>
        </div>
        <div className="space-y-2">
          {variants.map((variant) => {
            const available = (variant.inventory?.quantity_on_hand ?? 0) - (variant.inventory?.quantity_reserved ?? 0);
            return (
              <div key={variant.id} className="flex items-center justify-between rounded-lg bg-gray-50 p-3 text-sm dark:bg-gray-800">
                <div><p className="font-medium">{variant.name}</p><p className="text-xs text-gray-500">{variant.sku}</p></div>
                <div className="flex items-center gap-4">
                  <div className="text-right"><p className="font-semibold">{available} available</p><p className="text-xs text-gray-500">{variant.inventory?.quantity_reserved ?? 0} reserved</p></div>
                  <button type="button" onClick={() => void adjustStock(variant.id)} className="rounded-lg border border-gray-200 px-3 py-1.5 text-xs font-semibold hover:border-orange-400 hover:text-orange-600 dark:border-gray-700">Adjust</button>
                </div>
              </div>
            );
          })}
          {variants.length === 0 && <p className="rounded-lg bg-yellow-50 p-3 text-sm text-yellow-700">This product cannot be purchased until a variant is created.</p>}
        </div>
        <form onSubmit={addVariant} className="grid gap-3 border-t border-gray-100 pt-4 sm:grid-cols-4 dark:border-gray-800">
          <input required placeholder="Variant name" value={variantForm.name} onChange={(event) => setVariantForm({ ...variantForm, name: event.target.value })} className={inputClass} />
          <input required placeholder="Variant SKU" value={variantForm.sku} onChange={(event) => setVariantForm({ ...variantForm, sku: event.target.value })} className={inputClass} />
          <input type="number" min="0" placeholder="Initial stock" value={variantForm.initial_quantity} onChange={(event) => setVariantForm({ ...variantForm, initial_quantity: event.target.value })} className={inputClass} />
          <button className="inline-flex items-center justify-center gap-2 rounded-lg bg-gray-900 px-4 py-2.5 text-sm font-semibold text-white dark:bg-white dark:text-gray-900"><Plus className="h-4 w-4" /> Add variant</button>
        </form>
      </section>
    </div>
  );
}
