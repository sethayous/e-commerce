"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import toast from "react-hot-toast";
import { useAuthStore } from "@/src/store/auth-store";

const schema = z.object({
  full_name: z.string().min(2, "Name required"),
  username: z
    .string()
    .min(3, "Min 3 chars")
    .max(30)
    .regex(/^[a-zA-Z0-9_]+$/, "Letters, numbers, _ only"),
  email: z.string().email("Valid email required"),
  password: z
    .string()
    .min(8, "Min 8 chars")
    .regex(/[A-Z]/, "Must contain uppercase")
    .regex(/[0-9]/, "Must contain a number"),
});
type FormData = z.infer<typeof schema>;

const FIELDS = [
  {
    name: "full_name" as const,
    label: "Full Name",
    type: "text",
    auto: "name",
  },
  {
    name: "username" as const,
    label: "Username",
    type: "text",
    auto: "username",
  },
  { name: "email" as const, label: "Email", type: "email", auto: "email" },
  {
    name: "password" as const,
    label: "Password",
    type: "password",
    auto: "new-password",
  },
];

export default function RegisterPage() {
  const router = useRouter();
  const { register: authRegister, isLoading } = useAuthStore();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<FormData>({ resolver: zodResolver(schema) });

  async function onSubmit(data: FormData) {
    try {
      await authRegister(data);
      toast.success("Account created! Welcome to PhsarKhmer.");
      router.push("/");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Registration failed");
    }
  }

  return (
    <div className="flex items-center justify-center py-16 px-4 bg-gray-50 dark:bg-gray-950 min-h-[calc(100vh-4rem)]">
      <div className="w-full max-w-sm">
        <div className="text-center mb-8">
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
            Create account
          </h1>
          <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
            Start your shopping journey
          </p>
        </div>
        <div className="bg-white dark:bg-gray-900 rounded-2xl shadow-sm border border-gray-100 dark:border-gray-800 p-8">
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            {FIELDS.map((field) => (
              <div key={field.name}>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                  {field.label}
                </label>
                <input
                  {...register(field.name)}
                  type={field.type}
                  autoComplete={field.auto}
                  className="w-full px-3 py-2.5 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-gray-900 dark:text-white text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
                />
                {errors[field.name] && (
                  <p className="text-xs text-red-500 mt-1">
                    {errors[field.name]?.message}
                  </p>
                )}
              </div>
            ))}
            <button
              type="submit"
              disabled={isLoading}
              className="w-full bg-orange-500 hover:bg-orange-600 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl transition-colors"
            >
              {isLoading ? "Creating account…" : "Create Account"}
            </button>
          </form>
          <p className="text-center text-sm text-gray-500 dark:text-gray-400 mt-6">
            Already have an account?{" "}
            <Link
              href="/auth/login"
              className="font-semibold text-orange-600 hover:text-orange-700"
            >
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
