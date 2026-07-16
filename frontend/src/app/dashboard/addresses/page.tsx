"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Check, MapPin, Plus, Trash2 } from "lucide-react";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";
import { useHasHydrated, useIsAuthenticated } from "@/src/store/auth-store";
import type { Address, AddressCreateRequest } from "@/src/types/api";

const EMPTY_FORM: AddressCreateRequest = {
  label: "Home",
  full_name: "",
  phone: "",
  address_line1: "",
  address_line2: null,
  city: "",
  state: "",
  country: "Cambodia",
  postal_code: "",
  is_default: false,
};

export default function AddressesPage() {
  const router = useRouter();
  const isAuthenticated = useIsAuthenticated();
  const hasHydrated = useHasHydrated();
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [form, setForm] = useState<AddressCreateRequest>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);

  async function loadAddresses() {
    const data = await api.users.addresses();
    setAddresses(data);
  }

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.replace("/auth/login?next=/dashboard/addresses");
      return;
    }
    void loadAddresses().catch((error: Error) => toast.error(error.message));
  }, [hasHydrated, isAuthenticated, router]);

  function update<K extends keyof AddressCreateRequest>(
    key: K,
    value: AddressCreateRequest[K],
  ) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    try {
      const created = await api.users.createAddress({
        ...form,
        address_line2: form.address_line2 || null,
      });
      setAddresses((current) => [created, ...current].map((address) =>
        created.is_default && address.id !== created.id
          ? { ...address, is_default: false }
          : address,
      ));
      setForm(EMPTY_FORM);
      toast.success("Address saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save address");
    } finally {
      setSaving(false);
    }
  }

  async function setDefault(addressId: string) {
    try {
      const updated = await api.users.setDefaultAddress(addressId);
      setAddresses((current) =>
        current.map((address) => ({
          ...address,
          is_default: address.id === updated.id,
        })),
      );
      toast.success("Default address updated");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not update address");
    }
  }

  async function remove(addressId: string) {
    if (!window.confirm("Delete this address?")) return;
    try {
      await api.users.removeAddress(addressId);
      setAddresses((current) => current.filter((address) => address.id !== addressId));
      toast.success("Address removed");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not remove address");
    }
  }

  if (!hasHydrated || !isAuthenticated) return null;

  const inputClass =
    "w-full rounded-lg border border-gray-200 bg-transparent px-3 py-2.5 text-sm outline-none focus:ring-2 focus:ring-orange-500 dark:border-gray-700";

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <div className="mb-7">
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Saved Addresses</h1>
        <p className="mt-1 text-sm text-gray-500">Manage delivery addresses used during checkout.</p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1fr_24rem]">
        <div className="space-y-4">
          {addresses.map((address) => (
            <article key={address.id} className="rounded-xl border border-gray-100 bg-white p-5 dark:border-gray-800 dark:bg-gray-900">
              <div className="flex items-start justify-between gap-4">
                <div className="flex gap-3">
                  <span className="flex h-10 w-10 items-center justify-center rounded-full bg-orange-50 text-orange-600 dark:bg-orange-900/20"><MapPin className="h-5 w-5" /></span>
                  <div>
                    <div className="flex items-center gap-2"><h2 className="font-semibold">{address.label}</h2>{address.is_default && <span className="rounded-full bg-green-50 px-2 py-0.5 text-xs font-semibold text-green-600">Default</span>}</div>
                    <p className="mt-1 text-sm font-medium">{address.full_name} · {address.phone}</p>
                    <p className="mt-1 text-sm text-gray-500">{address.address_line1}{address.address_line2 ? `, ${address.address_line2}` : ""}</p>
                    <p className="text-sm text-gray-500">{address.city}, {address.state} {address.postal_code}, {address.country}</p>
                  </div>
                </div>
                <div className="flex gap-2">
                  {!address.is_default && <button type="button" onClick={() => void setDefault(address.id)} className="rounded-lg border border-gray-200 px-3 py-1.5 text-xs font-semibold hover:text-green-600 dark:border-gray-700"><Check className="mr-1 inline h-3 w-3" />Default</button>}
                  <button type="button" onClick={() => void remove(address.id)} className="rounded-lg border border-gray-200 p-2 text-gray-400 hover:text-red-500 dark:border-gray-700" aria-label="Delete address"><Trash2 className="h-4 w-4" /></button>
                </div>
              </div>
            </article>
          ))}
          {addresses.length === 0 && <div className="rounded-xl border border-dashed border-gray-200 p-10 text-center text-sm text-gray-500 dark:border-gray-700">No saved addresses yet.</div>}
        </div>

        <form onSubmit={submit} className="h-fit space-y-3 rounded-xl border border-gray-100 bg-white p-5 dark:border-gray-800 dark:bg-gray-900">
          <h2 className="flex items-center gap-2 font-semibold"><Plus className="h-4 w-4 text-orange-500" /> Add address</h2>
          <input required maxLength={50} placeholder="Label (Home, Office)" value={form.label} onChange={(event) => update("label", event.target.value)} className={inputClass} />
          <input required placeholder="Full name" value={form.full_name} onChange={(event) => update("full_name", event.target.value)} className={inputClass} />
          <input required maxLength={30} placeholder="Phone" value={form.phone} onChange={(event) => update("phone", event.target.value)} className={inputClass} />
          <input required placeholder="Address line 1" value={form.address_line1} onChange={(event) => update("address_line1", event.target.value)} className={inputClass} />
          <input placeholder="Address line 2" value={form.address_line2 ?? ""} onChange={(event) => update("address_line2", event.target.value || null)} className={inputClass} />
          <div className="grid grid-cols-2 gap-3"><input required placeholder="City" value={form.city} onChange={(event) => update("city", event.target.value)} className={inputClass} /><input required placeholder="State / Province" value={form.state} onChange={(event) => update("state", event.target.value)} className={inputClass} /></div>
          <div className="grid grid-cols-2 gap-3"><input required placeholder="Country" value={form.country} onChange={(event) => update("country", event.target.value)} className={inputClass} /><input required placeholder="Postal code" value={form.postal_code} onChange={(event) => update("postal_code", event.target.value)} className={inputClass} /></div>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_default} onChange={(event) => update("is_default", event.target.checked)} /> Make default</label>
          <button disabled={saving} className="w-full rounded-lg bg-orange-500 px-4 py-2.5 font-semibold text-white disabled:opacity-50">{saving ? "Saving…" : "Save address"}</button>
        </form>
      </div>
    </div>
  );
}
