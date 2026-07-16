"use client";

import { useState } from "react";
import { CalendarDays, LoaderCircle, Percent, Tag } from "lucide-react";
import {
  useAdminCoupons,
  useCreateCoupon,
  useUpdateCoupon,
} from "@/src/hooks/use-admin-coupons";
import type { CouponCreateRequest } from "@/src/types/api";

const initialForm: CouponCreateRequest = {
  code: "",
  description: "",
  discount_type: "percentage",
  discount_value: 10,
  minimum_order_amount: 0,
  max_uses: null,
  usage_limit_per_user: 1,
  is_active: true,
  starts_at: null,
  expires_at: null,
};

export function CouponsTab({ enabled }: { enabled: boolean }) {
  const { data: coupons = [], isLoading } = useAdminCoupons(enabled);
  const createCoupon = useCreateCoupon();
  const updateCoupon = useUpdateCoupon();
  const [form, setForm] = useState<CouponCreateRequest>(initialForm);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await createCoupon.mutateAsync({
      ...form,
      code: form.code.trim().toUpperCase(),
      description: form.description?.trim() || null,
      starts_at: form.starts_at || null,
      expires_at: form.expires_at || null,
    });
    setForm(initialForm);
  }

  return (
    <div className="grid gap-6 xl:grid-cols-[24rem_1fr]">
      <form
        onSubmit={submit}
        className="h-fit space-y-4 rounded-xl border border-gray-100 bg-white p-6 dark:border-gray-800 dark:bg-gray-900"
      >
        <div>
          <h2 className="font-semibold text-gray-900 dark:text-white">
            Create Deal or Coupon
          </h2>
          <p className="mt-1 text-xs text-gray-500">
            Coupons become available at checkout during their active period.
          </p>
        </div>

        <CouponInput label="Code">
          <input
            required
            value={form.code}
            onChange={(event) =>
              setForm((current) => ({ ...current, code: event.target.value }))
            }
            placeholder="WELCOME10"
            className={inputClass}
          />
        </CouponInput>
        <CouponInput label="Description">
          <input
            value={form.description ?? ""}
            onChange={(event) =>
              setForm((current) => ({
                ...current,
                description: event.target.value,
              }))
            }
            placeholder="New customer offer"
            className={inputClass}
          />
        </CouponInput>
        <div className="grid grid-cols-2 gap-3">
          <CouponInput label="Discount type">
            <select
              value={form.discount_type}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  discount_type: event.target.value as "percentage" | "fixed",
                }))
              }
              className={inputClass}
            >
              <option value="percentage">Percentage</option>
              <option value="fixed">Fixed amount</option>
            </select>
          </CouponInput>
          <CouponInput label="Value">
            <input
              required
              min="0.01"
              max={form.discount_type === "percentage" ? "100" : undefined}
              step="0.01"
              type="number"
              value={Number(form.discount_value)}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  discount_value: Number(event.target.value),
                }))
              }
              className={inputClass}
            />
          </CouponInput>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <CouponInput label="Minimum order">
            <input
              min="0"
              step="0.01"
              type="number"
              value={Number(form.minimum_order_amount ?? 0)}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  minimum_order_amount: Number(event.target.value),
                }))
              }
              className={inputClass}
            />
          </CouponInput>
          <CouponInput label="Maximum uses">
            <input
              min="1"
              type="number"
              value={form.max_uses ?? ""}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  max_uses: event.target.value
                    ? Number(event.target.value)
                    : null,
                }))
              }
              placeholder="Unlimited"
              className={inputClass}
            />
          </CouponInput>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <CouponInput label="Starts at">
            <input
              type="datetime-local"
              value={toLocalInput(form.starts_at)}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  starts_at: toIso(event.target.value),
                }))
              }
              className={inputClass}
            />
          </CouponInput>
          <CouponInput label="Expires at">
            <input
              type="datetime-local"
              value={toLocalInput(form.expires_at)}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  expires_at: toIso(event.target.value),
                }))
              }
              className={inputClass}
            />
          </CouponInput>
        </div>
        <button
          disabled={createCoupon.isPending}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-orange-500 py-2.5 font-semibold text-white hover:bg-orange-600 disabled:opacity-60"
        >
          {createCoupon.isPending && (
            <LoaderCircle className="h-4 w-4 animate-spin" />
          )}
          Create Coupon
        </button>
      </form>

      <div className="overflow-hidden rounded-xl border border-gray-100 bg-white dark:border-gray-800 dark:bg-gray-900">
        <div className="border-b border-gray-100 p-5 dark:border-gray-800">
          <h2 className="font-semibold text-gray-900 dark:text-white">
            Deals & Coupons ({coupons.length})
          </h2>
          <p className="mt-0.5 text-xs text-gray-400">
            Usage and status update automatically.
          </p>
        </div>
        {isLoading ? (
          <div className="flex justify-center py-14">
            <LoaderCircle className="h-6 w-6 animate-spin text-orange-500" />
          </div>
        ) : coupons.length === 0 ? (
          <div className="py-14 text-center text-gray-400">No coupons yet</div>
        ) : (
          <div className="divide-y divide-gray-50 dark:divide-gray-800">
            {coupons.map((coupon) => (
              <article
                key={coupon.id}
                className="flex flex-col gap-4 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm font-bold text-gray-900 dark:text-white">
                      {coupon.code}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                        coupon.is_active
                          ? "bg-green-100 text-green-700"
                          : "bg-gray-100 text-gray-500"
                      }`}
                    >
                      {coupon.is_active ? "Active" : "Inactive"}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-gray-500">
                    {coupon.description || "No description"}
                  </p>
                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-400">
                    <span className="inline-flex items-center gap-1">
                      {coupon.discount_type === "percentage" ? (
                        <Percent className="h-3.5 w-3.5" />
                      ) : (
                        <Tag className="h-3.5 w-3.5" />
                      )}
                      {coupon.discount_type === "percentage"
                        ? `${Number(coupon.discount_value)}% off`
                        : `$${Number(coupon.discount_value).toFixed(2)} off`}
                    </span>
                    <span>
                      Used {coupon.current_uses}
                      {coupon.max_uses ? ` / ${coupon.max_uses}` : ""}
                    </span>
                    {coupon.expires_at && (
                      <span className="inline-flex items-center gap-1">
                        <CalendarDays className="h-3.5 w-3.5" />
                        Ends {new Date(coupon.expires_at).toLocaleString()}
                      </span>
                    )}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={updateCoupon.isPending}
                  onClick={() =>
                    updateCoupon.mutate({
                      couponId: coupon.id,
                      payload: { is_active: !coupon.is_active },
                    })
                  }
                  className="rounded-lg border border-gray-200 px-3 py-2 text-xs font-semibold text-gray-600 hover:border-orange-300 hover:text-orange-600 disabled:opacity-50 dark:border-gray-700 dark:text-gray-300"
                >
                  {coupon.is_active ? "Deactivate" : "Activate"}
                </button>
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function CouponInput({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block text-xs font-semibold text-gray-700 dark:text-gray-300">
      {label}
      <div className="mt-1.5">{children}</div>
    </label>
  );
}

function toIso(value: string): string | null {
  return value ? new Date(value).toISOString() : null;
}

function toLocalInput(value: string | null | undefined): string {
  if (!value) return "";
  const date = new Date(value);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

const inputClass =
  "w-full rounded-lg border border-gray-200 bg-white px-3 py-2.5 text-sm outline-none focus:ring-2 focus:ring-orange-500 dark:border-gray-700 dark:bg-gray-800";
