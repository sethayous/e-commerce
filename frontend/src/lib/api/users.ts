import type {
  Address,
  AddressCreateRequest,
  AddressUpdateRequest,
  ChangePasswordRequest,
  ProfileUpdateRequest,
  UserResponse,
} from "@/src/types/api";
import { apiFetch, jsonBody } from "./client";

export const usersApi = {
  me: () => apiFetch<UserResponse>("/users/me"),
  updateProfile: (payload: ProfileUpdateRequest) =>
    apiFetch<UserResponse>("/users/me", {
      method: "PATCH",
      body: jsonBody(payload),
    }),
  changePassword: (payload: ChangePasswordRequest) =>
    apiFetch<void>("/users/me/change-password", {
      method: "POST",
      body: jsonBody(payload),
    }),
  addresses: () => apiFetch<Address[]>("/users/me/addresses"),
  createAddress: (payload: AddressCreateRequest) =>
    apiFetch<Address>("/users/me/addresses", {
      method: "POST",
      body: jsonBody(payload),
    }),
  updateAddress: (addressId: string, payload: AddressUpdateRequest) =>
    apiFetch<Address>(`/users/me/addresses/${addressId}`, {
      method: "PATCH",
      body: jsonBody(payload),
    }),
  setDefaultAddress: (addressId: string) =>
    apiFetch<Address>(`/users/me/addresses/${addressId}/default`, {
      method: "PUT",
    }),
  removeAddress: (addressId: string) =>
    apiFetch<void>(`/users/me/addresses/${addressId}`, { method: "DELETE" }),
};
