"use client";

import Link from "next/link";
import { Package } from "lucide-react";
import { useHasHydrated, useUser } from "@/src/store/auth-store";

type FooterLink = {
  label: string;
  href: string;
};

type FooterSection = {
  title: string;
  links: FooterLink[];
};

type FooterContent = {
  description: string;
  badges: string[];
  accentClass: string;
  sections: FooterSection[];
};

const SHOP_LINKS: FooterLink[] = [
  { label: "All Products", href: "/products" },
  { label: "Featured Products", href: "/products?is_featured=true" },
  { label: "Deals & Coupons", href: "/deals" },
];

const DISCOVER_LINKS: FooterLink[] = [
  {
    label: "New Arrivals",
    href: "/products?sort_by=created_at&sort_dir=desc",
  },
  {
    label: "Popular Products",
    href: "/products?sort_by=view_count&sort_dir=desc",
  },
  {
    label: "Top Rated",
    href: "/products?sort_by=average_rating&sort_dir=desc",
  },
];

function getCustomerContent(isAuthenticated: boolean): FooterContent {
  return {
    description:
      "Discover products from Cambodian stores with secure payments and personalized shopping.",
    badges: ["Secure Checkout", "KHQR", "Cash on Delivery"],
    accentClass: "bg-orange-500",
    sections: [
      { title: "Shop", links: SHOP_LINKS },
      {
        title: "Account",
        links: isAuthenticated
          ? [
              { label: "My Orders", href: "/dashboard" },
              { label: "My Wishlist", href: "/dashboard/wishlist" },
              { label: "Saved Addresses", href: "/dashboard/addresses" },
              {
                label: "Payment Methods",
                href: "/dashboard/payment-methods",
              },
              { label: "Profile & Security", href: "/dashboard/profile" },
            ]
          : [
              { label: "Sign In", href: "/auth/login" },
              { label: "Create Account", href: "/auth/register" },
              { label: "Checkout", href: "/checkout" },
            ],
      },
      { title: "Discover", links: DISCOVER_LINKS },
    ],
  };
}

function getVendorContent(username?: string): FooterContent {
  const storefrontLink: FooterLink = username
    ? { label: "View My Store", href: `/stores/${username}` }
    : { label: "Browse Marketplace", href: "/products" };

  return {
    description:
      "Manage your storefront, catalog, orders, and customer fulfillment from one place.",
    badges: ["Store Management", "Order Tracking"],
    accentClass: "bg-blue-500",
    sections: [
      {
        title: "Store",
        links: [
          { label: "Vendor Overview", href: "/vendor" },
          { label: "My Products", href: "/vendor?tab=products" },
          { label: "Store Settings", href: "/vendor?tab=store" },
        ],
      },
      {
        title: "Fulfillment",
        links: [
          { label: "Customer Orders", href: "/vendor?tab=orders" },
          { label: "Add New Product", href: "/vendor/products/new" },
          storefrontLink,
        ],
      },
      {
        title: "Marketplace",
        links: [
          { label: "Browse Products", href: "/products" },
          { label: "Customer Deals", href: "/deals" },
          { label: "Vendor Dashboard", href: "/vendor" },
        ],
      },
    ],
  };
}

function getAdminContent(): FooterContent {
  return {
    description:
      "Manage marketplace operations, vendors, customers, promotions, and store performance.",
    badges: ["Marketplace Control", "Live Reporting"],
    accentClass: "bg-purple-500",
    sections: [
      {
        title: "Administration",
        links: [
          { label: "Admin Overview", href: "/admin" },
          { label: "Manage Vendors", href: "/admin?tab=vendors" },
          { label: "Manage Customers", href: "/admin?tab=customers" },
        ],
      },
      {
        title: "Operations",
        links: [
          { label: "Deals & Coupons", href: "/admin?tab=coupons" },
          { label: "Store Reports", href: "/admin?tab=store-reports" },
          { label: "Create Vendor", href: "/admin?tab=create-vendor" },
        ],
      },
      {
        title: "Marketplace",
        links: [
          { label: "Product Catalog", href: "/products" },
          { label: "Public Deals Page", href: "/deals" },
          { label: "Admin Dashboard", href: "/admin" },
        ],
      },
    ],
  };
}

export function Footer() {
  const user = useUser();
  const hasHydrated = useHasHydrated();

  const isAdmin =
    hasHydrated &&
    (user?.role === "admin" || user?.role === "super_admin");
  const isVendor = hasHydrated && user?.role === "vendor";

  const content = isAdmin
    ? getAdminContent()
    : isVendor
      ? getVendorContent(user?.username)
      : getCustomerContent(hasHydrated && user !== null);

  const homeHref = isAdmin ? "/admin" : isVendor ? "/vendor" : "/";

  return (
    <footer className="mt-20 border-t border-gray-200 bg-white text-gray-600 dark:border-gray-800 dark:bg-gray-950 dark:text-gray-400">
      <div className="mx-auto max-w-7xl px-4 py-12">
        <div className="mb-10 grid grid-cols-2 gap-8 md:grid-cols-4">
          <div className="col-span-2 md:col-span-1">
            <Link href={homeHref} className="mb-3 flex items-center gap-2">
              <div
                className={`flex h-8 w-8 items-center justify-center rounded-lg ${content.accentClass}`}
              >
                <Package className="h-5 w-5 text-white" />
              </div>
              <span className="font-bold text-gray-950 dark:text-white">PhsarKhmer</span>
            </Link>
            <p className="text-sm leading-relaxed text-gray-600 dark:text-gray-500">
              {content.description}
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              {content.badges.map((badge) => (
                <span
                  key={badge}
                  className="rounded bg-gray-100 px-2 py-1 text-xs text-gray-600 dark:bg-gray-800 dark:text-gray-400"
                >
                  {badge}
                </span>
              ))}
            </div>
          </div>

          {content.sections.map((section) => (
            <div key={section.title}>
              <h3 className="mb-3 text-sm font-semibold text-gray-950 dark:text-white">
                {section.title}
              </h3>
              <ul className="space-y-2">
                {section.links.map(({ label, href }) => (
                  <li key={`${section.title}-${href}-${label}`}>
                    <Link
                      href={href}
                      className="text-sm transition-colors hover:text-gray-950 dark:hover:text-white"
                    >
                      {label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <div className="flex flex-col items-center justify-between gap-3 border-t border-gray-200 pt-6 dark:border-gray-800 sm:flex-row">
          <p className="text-xs text-gray-500 dark:text-gray-600">
            © {new Date().getFullYear()} PhsarKhmer. All rights reserved.
          </p>
          <p className="text-xs text-gray-500 dark:text-gray-600">
            Built with FastAPI + Next.js
          </p>
        </div>
      </div>
    </footer>
  );
}
