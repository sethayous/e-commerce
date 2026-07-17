"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  getVendorProfile,
  uploadVendorAbaQr,
  uploadVendorAvatar,
} from "@/src/lib/api/vendor";

export function useVendorProfile(enabled = true) {
  return useQuery({
    queryKey: ["vendor", "profile"],
    queryFn: getVendorProfile,
    enabled,
    staleTime: 30_000,
  });
}

export function useUploadVendorAvatar() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: uploadVendorAvatar,
    onSuccess: (profile) => {
      queryClient.setQueryData(["vendor", "profile"], profile);
    },
  });
}

export function useUploadVendorAbaQr() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: uploadVendorAbaQr,
    onSuccess: (profile) => {
      queryClient.setQueryData(["vendor", "profile"], profile);
    },
  });
}
