"use client";

import Image from "next/image";
import { useRef } from "react";
import toast from "react-hot-toast";
import { Camera, QrCode, Upload } from "lucide-react";
import { resolveMediaUrl } from "@/src/lib/api/client";
import {
  useUploadVendorAbaQr,
  useUploadVendorAvatar,
  useVendorProfile,
} from "@/src/hooks/use-vendor-profile";

function validateFile(file: File): string | null {
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
    return "Choose a JPEG, PNG, or WebP image.";
  }
  if (file.size > 5 * 1024 * 1024) return "The image must be 5 MB or smaller.";
  return null;
}

export function StoreSettingsTab() {
  const { data: profile, isLoading } = useVendorProfile();
  const avatarInput = useRef<HTMLInputElement>(null);
  const qrInput = useRef<HTMLInputElement>(null);
  const uploadAvatar = useUploadVendorAvatar();
  const uploadQr = useUploadVendorAbaQr();

  async function handleUpload(
    file: File | undefined,
    kind: "avatar" | "qr",
  ) {
    if (!file) return;
    const validation = validateFile(file);
    if (validation) {
      toast.error(validation);
      return;
    }
    try {
      if (kind === "avatar") await uploadAvatar.mutateAsync(file);
      else await uploadQr.mutateAsync(file);
      toast.success(
        kind === "avatar"
          ? "Store profile picture updated."
          : "ABA KHQR image updated.",
      );
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Upload failed.");
    }
  }

  if (isLoading || !profile) {
    return <div className="h-80 animate-pulse rounded-xl bg-gray-100 dark:bg-gray-800" />;
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="rounded-xl border border-gray-100 bg-white p-6 dark:border-gray-800 dark:bg-gray-900">
        <div className="mb-5 flex items-center gap-3">
          <Camera className="h-5 w-5 text-brand-500" />
          <div>
            <h2 className="font-semibold text-gray-900 dark:text-white">
              Store profile picture
            </h2>
            <p className="text-sm text-gray-500">
              Shown on your storefront and product pages.
            </p>
          </div>
        </div>
        <div className="flex flex-col items-center gap-4 text-center">
          <div className="relative h-36 w-36 overflow-hidden rounded-full bg-gray-100 dark:bg-gray-800">
            <Image
              src={resolveMediaUrl(profile.avatar_url)}
              alt={profile.full_name}
              fill
              sizes="144px"
              className="object-cover"
            />
          </div>
          <input
            ref={avatarInput}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="hidden"
            onChange={(event) =>
              void handleUpload(event.target.files?.[0], "avatar")
            }
          />
          <button
            type="button"
            onClick={() => avatarInput.current?.click()}
            disabled={uploadAvatar.isPending}
            className="inline-flex items-center gap-2 rounded-lg bg-brand-500 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-60"
          >
            <Upload className="h-4 w-4" />
            {uploadAvatar.isPending ? "Uploading…" : "Upload picture"}
          </button>
        </div>
      </section>

      <section className="rounded-xl border border-gray-100 bg-white p-6 dark:border-gray-800 dark:bg-gray-900">
        <div className="mb-5 flex items-center gap-3">
          <QrCode className="h-5 w-5 text-brand-500" />
          <div>
            <h2 className="font-semibold text-gray-900 dark:text-white">
              ABA KHQR
            </h2>
            <p className="text-sm text-gray-500">
              Customers choosing ABA will see this QR with your store amount.
            </p>
          </div>
        </div>
        <div className="flex flex-col items-center gap-4 text-center">
          <div className="relative h-56 w-56 overflow-hidden rounded-xl border border-gray-200 bg-white p-2 dark:border-gray-700">
            {profile.aba_qr_url ? (
              <Image
                src={resolveMediaUrl(profile.aba_qr_url)}
                alt={`${profile.full_name} ABA KHQR`}
                fill
                sizes="224px"
                className="object-contain p-2"
              />
            ) : (
              <div className="flex h-full flex-col items-center justify-center text-gray-400">
                <QrCode className="mb-2 h-12 w-12" />
                <p className="text-sm">No KHQR uploaded</p>
              </div>
            )}
          </div>
          <input
            ref={qrInput}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="hidden"
            onChange={(event) => void handleUpload(event.target.files?.[0], "qr")}
          />
          <button
            type="button"
            onClick={() => qrInput.current?.click()}
            disabled={uploadQr.isPending}
            className="inline-flex items-center gap-2 rounded-lg bg-brand-500 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-60"
          >
            <Upload className="h-4 w-4" />
            {uploadQr.isPending ? "Uploading…" : "Upload ABA KHQR"}
          </button>
          <p className="max-w-sm text-xs text-amber-600 dark:text-amber-400">
            Upload the official QR image from your ABA merchant account. Verify
            incoming payments in ABA before confirming them in the vendor portal.
          </p>
        </div>
      </section>
    </div>
  );
}
