"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, PackagePlus } from "lucide-react";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";
import { useRoleGuard } from "@/src/hooks/use-role-guard";
import type { Category } from "@/src/types/api";

const ALLOWED_ROLES = ["vendor", "admin", "super_admin"];

interface ProductFormState {
  name: string;
  category_id: string;
  sku: string;
  description: string;
  short_description: string;
  base_price: string;
  sale_price: string;
  weight_kg: string;
  is_featured: boolean;
  variant_name: string;
  variant_sku: string;
  price_modifier: string;
  initial_quantity: string;
  reorder_point: string;
  reorder_quantity: string;
  warehouse_location: string;
}

const INITIAL_FORM: ProductFormState = {
  name: "",
  category_id: "",
  sku: "",
  description: "",
  short_description: "",
  base_price: "",
  sale_price: "",
  weight_kg: "",
  is_featured: false,
  variant_name: "Default",
  variant_sku: "",
  price_modifier: "0.00",
  initial_quantity: "0",
  reorder_point: "10",
  reorder_quantity: "50",
  warehouse_location: "",
};

export default function NewProductPage() {
  const router = useRouter();
  const { isAuthorized } = useRoleGuard(ALLOWED_ROLES);
  const [categories, setCategories] = useState<Category[]>([]);
  const [form, setForm] = useState<ProductFormState>(INITIAL_FORM);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!isAuthorized) return;
    api.categories
      .list()
      .then((items) => setCategories(items.filter((item) => item.is_active)))
      .catch((error: Error) => toast.error(error.message));
  }, [isAuthorized]);

  function update<K extends keyof ProductFormState>(
    key: K,
    value: ProductFormState[K],
  ) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);

    try {
      const basePrice = Number(form.base_price);
      const salePrice = form.sale_price ? Number(form.sale_price) : null;
      if (salePrice !== null && salePrice >= basePrice) {
        throw new Error("Sale price must be lower than the base price");
      }

      const product = await api.products.create({
        category_id: form.category_id,
        name: form.name.trim(),
        sku: form.sku.trim(),
        description: form.description.trim() || null,
        short_description: form.short_description.trim() || null,
        base_price: form.base_price,
        sale_price: form.sale_price || null,
        weight_kg: form.weight_kg || null,
        is_featured: form.is_featured,
      });

      await api.products.createVariant(product.id, {
        name: form.variant_name.trim(),
        sku: (form.variant_sku || `${form.sku}-DEFAULT`).trim(),
        price_modifier: form.price_modifier || "0.00",
        initial_quantity: Number(form.initial_quantity),
        reorder_point: Number(form.reorder_point),
        reorder_quantity: Number(form.reorder_quantity),
        warehouse_location: form.warehouse_location.trim() || null,
        is_active: true,
      });

      if (imageFile) {
        await api.products.uploadImage(product.id, imageFile, {
          altText: product.name,
          isPrimary: true,
        });
      }

      toast.success("Product, default variant, and inventory created");
      router.push("/vendor?tab=products");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Creation failed");
    } finally {
      setSaving(false);
    }
  }

  if (!isAuthorized) return null;

  const inputClass =
    "w-full rounded-lg border border-gray-200 bg-white px-3 py-2.5 text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-orange-500 dark:border-gray-700 dark:bg-gray-800 dark:text-white";

  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <Link
        href="/vendor?tab=products"
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-gray-500 hover:text-orange-600"
      >
        <ArrowLeft className="h-4 w-4" /> Back to products
      </Link>
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
          Add Product
        </h1>
        <p className="mt-1 text-sm text-gray-500">
          Every product needs at least one purchasable variant and inventory record.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5">
        <Section title="Product information">
          <Field label="Product name" required>
            <input required minLength={3} value={form.name} onChange={(event) => update("name", event.target.value)} className={inputClass} />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Category" required>
              <select required value={form.category_id} onChange={(event) => update("category_id", event.target.value)} className={inputClass}>
                <option value="">Select a category</option>
                {categories.map((category) => (
                  <option key={category.id} value={category.id}>{category.name}</option>
                ))}
              </select>
            </Field>
            <Field label="Product SKU" required>
              <input required minLength={3} value={form.sku} onChange={(event) => update("sku", event.target.value)} className={inputClass} />
            </Field>
          </div>
          <Field label="Short description">
            <input maxLength={500} value={form.short_description} onChange={(event) => update("short_description", event.target.value)} className={inputClass} />
          </Field>
          <Field label="Description">
            <textarea rows={5} value={form.description} onChange={(event) => update("description", event.target.value)} className={inputClass} />
          </Field>
        </Section>

        <Section title="Pricing">
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Base price" required>
              <input required type="number" min="0.01" step="0.01" value={form.base_price} onChange={(event) => update("base_price", event.target.value)} className={inputClass} />
            </Field>
            <Field label="Sale price">
              <input type="number" min="0.01" step="0.01" value={form.sale_price} onChange={(event) => update("sale_price", event.target.value)} className={inputClass} />
            </Field>
            <Field label="Weight (kg)">
              <input type="number" min="0.001" step="0.001" value={form.weight_kg} onChange={(event) => update("weight_kg", event.target.value)} className={inputClass} />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm text-gray-700 dark:text-gray-300">
            <input type="checkbox" checked={form.is_featured} onChange={(event) => update("is_featured", event.target.checked)} />
            Feature this product
          </label>
        </Section>

        <Section title="Default variant and inventory">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Variant name" required>
              <input required value={form.variant_name} onChange={(event) => update("variant_name", event.target.value)} className={inputClass} />
            </Field>
            <Field label="Variant SKU">
              <input value={form.variant_sku} onChange={(event) => update("variant_sku", event.target.value)} placeholder={`${form.sku || "SKU"}-DEFAULT`} className={inputClass} />
            </Field>
            <Field label="Price modifier">
              <input type="number" step="0.01" value={form.price_modifier} onChange={(event) => update("price_modifier", event.target.value)} className={inputClass} />
            </Field>
            <Field label="Initial quantity">
              <input type="number" min="0" value={form.initial_quantity} onChange={(event) => update("initial_quantity", event.target.value)} className={inputClass} />
            </Field>
            <Field label="Reorder point">
              <input type="number" min="0" value={form.reorder_point} onChange={(event) => update("reorder_point", event.target.value)} className={inputClass} />
            </Field>
            <Field label="Reorder quantity">
              <input type="number" min="0" value={form.reorder_quantity} onChange={(event) => update("reorder_quantity", event.target.value)} className={inputClass} />
            </Field>
          </div>
          <Field label="Warehouse location">
            <input maxLength={100} value={form.warehouse_location} onChange={(event) => update("warehouse_location", event.target.value)} className={inputClass} />
          </Field>
        </Section>

        <Section title="Primary image">
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={(event) => setImageFile(event.target.files?.[0] ?? null)}
            className="block w-full text-sm text-gray-500 file:mr-4 file:rounded-lg file:border-0 file:bg-orange-50 file:px-4 file:py-2 file:font-semibold file:text-orange-600"
          />
          {imageFile && <p className="text-xs text-gray-500">Selected: {imageFile.name}</p>}
        </Section>

        <button disabled={saving} className="flex w-full items-center justify-center gap-2 rounded-xl bg-orange-500 px-6 py-3 font-semibold text-white hover:bg-orange-600 disabled:opacity-50">
          <PackagePlus className="h-5 w-5" />
          {saving ? "Creating…" : "Create product"}
        </button>
      </form>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-4 rounded-xl border border-gray-100 bg-white p-6 dark:border-gray-800 dark:bg-gray-900">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-gray-900 dark:text-white">{title}</h2>
      {children}
    </section>
  );
}

function Field({ label, required = false, children }: { label: string; required?: boolean; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium text-gray-700 dark:text-gray-300">
        {label}{required ? " *" : ""}
      </span>
      {children}
    </label>
  );
}
