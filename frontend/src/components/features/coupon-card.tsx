"use client";

import { useState } from "react";
import { CalendarDays, Check, Copy, ShoppingBag, Tag } from "lucide-react";
import toast from "react-hot-toast";
import type { CouponPublic } from "@/src/types/api";

export function CouponCard({ coupon }: { coupon: CouponPublic }) {
  const [copied, setCopied] = useState(false);
  const discount =
    coupon.discount_type === "percentage"
      ? `${Number(coupon.discount_value).toFixed(0)}% OFF`
      : `$${Number(coupon.discount_value).toFixed(2)} OFF`;
  const minimum = Number(coupon.minimum_order_amount);
  const remaining =
    coupon.max_uses == null
      ? null
      : Math.max(0, coupon.max_uses - coupon.current_uses);

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(coupon.code);
      setCopied(true);
      toast.success(`Coupon ${coupon.code} copied`);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error("Could not copy the coupon code");
    }
  }

  return (
    <article className="relative overflow-hidden rounded-2xl border border-orange-100 bg-white p-5 shadow-sm dark:border-orange-900/40 dark:bg-gray-900">
      <div className="absolute -right-8 -top-8 h-24 w-24 rounded-full bg-orange-100/70 dark:bg-orange-900/20" />
      <div className="relative">
        <div className="flex items-start justify-between gap-3">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-orange-100 px-3 py-1 text-xs font-bold text-orange-700 dark:bg-orange-900/30 dark:text-orange-300">
            <Tag className="h-3.5 w-3.5" />
            {discount}
          </span>
          {remaining !== null && (
            <span className="text-xs font-medium text-gray-400">
              {remaining} use{remaining === 1 ? "" : "s"} left
            </span>
          )}
        </div>

        <h3 className="mt-4 text-lg font-bold text-gray-900 dark:text-white">
          {coupon.description || "PhsarKhmer coupon"}
        </h3>

        <button
          type="button"
          onClick={() => void copyCode()}
          className="mt-4 flex w-full items-center justify-between rounded-xl border border-dashed border-orange-300 bg-orange-50 px-4 py-3 text-left transition-colors hover:bg-orange-100 dark:border-orange-800 dark:bg-orange-950/30 dark:hover:bg-orange-950/50"
          aria-label={`Copy coupon code ${coupon.code}`}
        >
          <span>
            <span className="block text-[10px] font-semibold uppercase tracking-widest text-gray-400">
              Coupon code
            </span>
            <span className="font-mono text-lg font-bold tracking-wider text-orange-700 dark:text-orange-300">
              {coupon.code}
            </span>
          </span>
          {copied ? <Check className="h-5 w-5 text-green-600" /> : <Copy className="h-5 w-5 text-orange-500" />}
        </button>

        <div className="mt-4 space-y-2 text-xs text-gray-500 dark:text-gray-400">
          {minimum > 0 && (
            <p className="flex items-center gap-2">
              <ShoppingBag className="h-3.5 w-3.5" />
              Minimum order ${minimum.toFixed(2)}
            </p>
          )}
          {coupon.expires_at && (
            <p className="flex items-center gap-2">
              <CalendarDays className="h-3.5 w-3.5" />
              Expires {new Intl.DateTimeFormat("en", { dateStyle: "medium" }).format(new Date(coupon.expires_at))}
            </p>
          )}
        </div>
      </div>
    </article>
  );
}
