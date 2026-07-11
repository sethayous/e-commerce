import { z } from 'zod'

// Validation rules for the "Create Vendor" form. Colocating the zod schema
// with its inferred type is the standard pattern — the type always stays
// in sync with the rules below because it's derived, not hand-written.
export const vendorSchema = z.object({
  full_name: z.string().min(2, 'Required'),
  username: z
    .string()
    .min(3)
    .max(30)
    .regex(/^[a-zA-Z0-9_]+$/, 'Letters, numbers, _ only'),
  email: z.string().email('Valid email required'),
  password: z
    .string()
    .min(8)
    .regex(/[A-Z]/, 'Needs uppercase')
    .regex(/[0-9]/, 'Needs number'),
  phone: z.string().optional(),
})

export type VendorForm = z.infer<typeof vendorSchema>
