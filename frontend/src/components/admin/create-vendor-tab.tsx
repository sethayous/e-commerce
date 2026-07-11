"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { vendorSchema, type VendorForm } from "@/src/lib/validations/vendor";
import { useCreateVendor } from "@/src/hooks/use-vendors";

interface CreateVendorTabProps {
  /** Called after a successful create so the parent can switch to the Vendors tab. */
  onCreated: () => void;
}

const FIELDS: {
  name: keyof VendorForm;
  label: string;
  type: "text" | "email" | "password" | "tel";
}[] = [
  { name: "full_name", label: "Full Name / Store Name", type: "text" },
  { name: "username", label: "Username", type: "text" },
  { name: "email", label: "Email Address", type: "email" },
  { name: "password", label: "Password", type: "password" },
  { name: "phone", label: "Phone (optional)", type: "tel" },
];

/** Form for creating a new vendor account. Validation lives in lib/validations/vendor.ts. */
export function CreateVendorTab({ onCreated }: CreateVendorTabProps) {
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<VendorForm>({ resolver: zodResolver(vendorSchema) });

  const { mutateAsync: createVendor, isPending: creating } = useCreateVendor();

  async function onSubmit(data: VendorForm) {
    try {
      await createVendor(data);
      reset();
      onCreated();
    } catch {
      // Error toast is already handled inside useCreateVendor — nothing more to do here.
    }
  }

  return (
    <div className="max-w-lg">
      <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
        <h2 className="font-semibold text-gray-900 dark:text-white mb-1">
          Create Vendor Account
        </h2>
        <p className="text-sm text-gray-500 mb-6">
          Vendor gets immediate access to their portal.
        </p>
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          {FIELDS.map((f) => (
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
