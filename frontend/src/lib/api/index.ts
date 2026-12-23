export {
  ApiError,
  clearAuthTokens,
  clearLegacyAuthStorage,
  getAccessToken,
  refreshAccessToken,
  resolveMediaUrl,
  setAccessToken,
} from "./client";

import { adminApi } from "./admin";
import { analyticsApi } from "./analytics";
import { authApi } from "./auth";
import { cartApi } from "./cart";
import { categoriesApi } from "./categories";
import { chatbotApi } from "./chatbot";
import { couponsApi } from "./coupons";
import { ordersApi } from "./orders";
import { inventoryApi } from "./inventory";
import { paymentsApi } from "./payments";
import { productsApi } from "./products";
import { recommendationsApi } from "./recommendations";
import { reviewsApi } from "./reviews";
import { shipmentsApi } from "./shipments";
import { usersApi } from "./users";
import { vendorApi } from "./vendor";
import { wishlistApi } from "./wishlist";

export const api = {
  auth: authApi,
  users: usersApi,
  products: productsApi,
  categories: categoriesApi,
  cart: cartApi,
  orders: ordersApi,
  inventory: inventoryApi,
  payments: paymentsApi,
  shipments: shipmentsApi,
  coupons: couponsApi,
  reviews: reviewsApi,
  recommendations: recommendationsApi,
  analytics: analyticsApi,
  chatbot: chatbotApi,
  admin: adminApi,
  vendor: vendorApi,
  wishlist: wishlistApi,
};
