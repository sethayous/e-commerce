import { useForm } from "react-hook-form";

import { zodResolver } from "@hookform/resolvers/zod";
import { vendorSchema, VendorForm } from "@/src/types/admin";
import { useState } from "react";
import useVendor from "@/src/hooks/useVendor";

export function CreateVendorForm() {
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<VendorForm>({ resolver: zodResolver(vendorSchema) });

  const { create, creating } = useVendor();

  const onSubmit = (data: VendorForm) =>
    create(data, () => {
      reset();
      onCreated();
    });

  {
    /* Create Vendor */
  }
  {
    tab === "create-vendor" && (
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
    );
  }
}
