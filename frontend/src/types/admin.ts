import { z } from "zod";

export type AdminTab =
  | "overview"
  | "vendors"
  | "create-vendor"
  | "store-reports";

export const vendorSchema = z.object({
  full_name: z.string().min(2, "Required"),
  username: z
    .string()
    .min(3)
    .max(30)
    .regex(/^[a-zA-Z0-9_]+$/, "Letters, numbers, _ only"),
  email: z.string().email("Valid email required"),
  password: z
    .string()
    .min(8)
    .regex(/[A-Z]/, "Needs uppercase")
    .regex(/[0-9]/, "Needs number"),
  phone: z.string().optional(),
});

export type VendorForm = z.infer<typeof vendorSchema>;

export const ADMIN_TABS = [
  {
    key: "overview",
    label: "Overview",
  },
  {
    key: "vendors",
    label: "Vendors",
  },
  {
    key: "create-vendor",
    label: "+ Create Vendor",
  },
  {
    key: "store-reports",
    label: "Store Reports",
  },
] as const;
