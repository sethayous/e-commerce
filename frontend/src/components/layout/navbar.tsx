"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ShoppingCart,
  User,
  Search,
  Menu,
  X,
  Package,
  LogOut,
  ChevronDown,
  Store,
  Shield,
  Heart,
  CreditCard,
  MapPin,
} from "lucide-react";
import {
  useAuthStore,
  useUser,
  useIsAuthenticated,
} from "@/src/store/auth-store";
import { useCartStore } from "@/src/store/cart-store";
import { api } from "@/src/lib/api-client";
import { ThemeToggle } from "@/src/components/ui/theme-toggle";

export function Navbar() {
  const router = useRouter();
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [isUserMenuOpen, setIsUserMenuOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [isScrolled, setIsScrolled] = useState(false);

  const user = useUser();
  const isAuthenticated = useIsAuthenticated();
  const logout = useAuthStore((s) => s.logout);
  const cartItemCount = useCartStore(
    (s) => s.cart?.items.reduce((a, i) => a + i.quantity, 0) ?? 0,
  );
  const openCart = useCartStore((s) => s.openCart);
  const fetchCart = useCartStore((s) => s.fetchCart);

  const isVendor = user?.role === "vendor";
  const isAdmin = user?.role === "admin" || user?.role === "super_admin";

  useEffect(() => {
    const onScroll = () => setIsScrolled(window.scrollY > 10);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    if (isAuthenticated && !isAdmin && !isVendor) {
      void fetchCart().catch(() => undefined);
    }
  }, [fetchCart, isAdmin, isAuthenticated, isVendor]);

  function handleSearch(event: React.FormEvent) {
    event.preventDefault();
    const query = searchQuery.trim();
    if (!query) return;
    void api.analytics
      .track("search", undefined, { query }, isAuthenticated)
      .catch(() => undefined);
    setIsMenuOpen(false);
    router.push(`/products?q=${encodeURIComponent(query)}`);
  }

  // Role-based navigation links
  const NAV_LINKS = isAdmin
    ? [
        { href: "/admin", label: "Admin Panel", icon: Shield },
        { href: "/admin?tab=vendors", label: "Vendors", icon: Store },
      ]
    : isVendor
      ? [
          { href: "/vendor", label: "Dashboard", icon: Store },
          { href: "/products", label: "Browse Store", icon: Package },
        ]
      : [
          { href: "/products", label: "Shop", icon: null },
          { href: "/deals", label: "Deals 🔥", icon: null },
        ];

  const USER_MENU_ITEMS = isAdmin
    ? [
        { href: "/admin", label: "Admin Panel", icon: Shield },
        {
          href: "/admin?tab=create-vendor",
          label: "Create Vendor",
          icon: Store,
        },
        {
          href: "/admin?tab=store-reports",
          label: "Store Reports",
          icon: Package,
        },
      ]
    : isVendor
      ? [
          { href: "/vendor", label: "My Dashboard", icon: Store },
          { href: "/vendor?tab=products", label: "My Products", icon: Package },
          { href: "/vendor?tab=orders", label: "My Orders", icon: Package },
        ]
      : [
          { href: "/dashboard", label: "My Orders", icon: Package },
          { href: "/dashboard/wishlist", label: "Wishlist", icon: Heart },
          { href: "/dashboard/profile", label: "Profile", icon: User },
          { href: "/dashboard/addresses", label: "Addresses", icon: MapPin },
          {
            href: "/dashboard/payment-methods",
            label: "Payment Methods",
            icon: CreditCard,
          },
        ];

  return (
    <header
      className={`sticky top-0 z-50 w-full transition-all duration-200 ${isScrolled ? "bg-white/95 dark:bg-gray-950/95 backdrop-blur-md shadow-sm" : "bg-white dark:bg-gray-950"} border-b border-gray-100 dark:border-gray-800`}
    >
      <div className="max-w-7xl mx-auto px-4 h-16 flex items-center gap-4">
        {/* Logo */}
        <Link href="/" className="shrink-0 flex items-center gap-2">
          <div
            className={`w-8 h-8 rounded-lg flex items-center justify-center ${isAdmin ? "bg-purple-500" : isVendor ? "bg-blue-500" : "bg-orange-500"}`}
          >
            <Package className="w-5 h-5 text-white" />
          </div>
          <span className="font-bold text-lg text-gray-900 dark:text-white hidden sm:block">
            PhsarKhmer
          </span>
          {isAdmin && (
            <span className="text-xs bg-purple-100 text-purple-700 dark:bg-purple-900/30 dark:text-purple-400 px-1.5 py-0.5 rounded font-semibold">
              ADMIN
            </span>
          )}
          {isVendor && (
            <span className="text-xs bg-blue-100   text-blue-700   dark:bg-blue-900/30   dark:text-blue-400   px-1.5 py-0.5 rounded font-semibold">
              VENDOR
            </span>
          )}
        </Link>

        {/* Nav links */}
        <nav className="hidden md:flex items-center gap-6 ml-4">
          {NAV_LINKS.map(({ href, label }) => (
            <Link
              key={href}
              href={href}
              className="text-sm font-medium text-gray-600 dark:text-gray-400 hover:text-orange-600 dark:hover:text-orange-400 transition-colors"
            >
              {label}
            </Link>
          ))}
        </nav>

        {/* Search — only for customers */}
        {!isAdmin && (
          <form
            onSubmit={handleSearch}
            className="flex-1 max-w-md mx-auto hidden sm:flex"
          >
            <div className="relative w-full">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search products…"
                className="w-full pl-10 pr-4 py-2 text-sm rounded-full border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900 focus:outline-none focus:ring-2 focus:ring-orange-500 focus:border-transparent"
              />
            </div>
          </form>
        )}

        <div className="flex items-center gap-2 ml-auto">
          <ThemeToggle />

          {/* Cart — customers only */}
          {!isAdmin && !isVendor && (
            <button
              onClick={openCart}
              className="relative p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
              aria-label="Cart"
            >
              <ShoppingCart className="w-5 h-5 text-gray-700 dark:text-gray-300" />
              {cartItemCount > 0 && (
                <span className="absolute -top-0.5 -right-0.5 min-w-4.5 h-4.5 bg-orange-500 text-white text-[10px] font-bold rounded-full flex items-center justify-center px-1">
                  {cartItemCount > 99 ? "99+" : cartItemCount}
                </span>
              )}
            </button>
          )}

          {/* User menu */}
          {isAuthenticated && user ? (
            <div className="relative">
              <button
                onClick={() => setIsUserMenuOpen(!isUserMenuOpen)}
                className="flex items-center gap-2 pl-2 pr-3 py-1.5 rounded-full hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
              >
                <div
                  className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold ${isAdmin ? "bg-purple-100 text-purple-700 dark:bg-purple-900 dark:text-purple-300" : isVendor ? "bg-blue-100 text-blue-700 dark:bg-blue-900 dark:text-blue-300" : "bg-orange-100 text-orange-700 dark:bg-orange-900 dark:text-orange-300"}`}
                >
                  {user.full_name.charAt(0).toUpperCase()}
                </div>
                <span className="text-sm font-medium text-gray-700 dark:text-gray-300 hidden sm:block max-w-25 truncate">
                  {user.full_name.split(" ")[0]}
                </span>
                <ChevronDown className="w-3 h-3 text-gray-400" />
              </button>

              {isUserMenuOpen && (
                <>
                  <div
                    className="fixed inset-0 z-10"
                    onClick={() => setIsUserMenuOpen(false)}
                  />
                  <div className="absolute right-0 top-full mt-1 w-52 bg-white dark:bg-gray-900 rounded-xl shadow-lg border border-gray-100 dark:border-gray-800 z-20 overflow-hidden">
                    <div className="px-4 py-3 border-b border-gray-100 dark:border-gray-800">
                      <p className="text-sm font-semibold text-gray-900 dark:text-white">
                        {user.full_name}
                      </p>
                      <p className="text-xs text-gray-500 truncate">
                        {user.email}
                      </p>
                      <span
                        className={`text-xs font-medium capitalize ${isAdmin ? "text-purple-600" : isVendor ? "text-blue-600" : "text-orange-600"}`}
                      >
                        {user.role}
                      </span>
                    </div>
                    <div className="py-1">
                      {USER_MENU_ITEMS.map(({ href, label, icon: Icon }) => (
                        <Link
                          key={href}
                          href={href}
                          onClick={() => setIsUserMenuOpen(false)}
                          className="flex items-center gap-3 px-4 py-2.5 text-sm text-gray-700 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800"
                        >
                          <Icon className="w-4 h-4 text-gray-400" />
                          {label}
                        </Link>
                      ))}
                    </div>
                    <div className="border-t border-gray-100 dark:border-gray-800 py-1">
                      <button
                        onClick={() => {
                          logout();
                          setIsUserMenuOpen(false);
                        }}
                        className="flex items-center gap-3 w-full px-4 py-2.5 text-sm text-red-600 hover:bg-red-50 dark:hover:bg-red-950/20"
                      >
                        <LogOut className="w-4 h-4" />
                        Sign Out
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <Link
                href="/auth/login"
                className="text-sm font-medium text-gray-700 dark:text-gray-300 hover:text-orange-600 px-3 py-1.5 hidden sm:block"
              >
                Sign In
              </Link>
              <Link
                href="/auth/register"
                className="text-sm font-semibold bg-orange-500 hover:bg-orange-600 text-white px-4 py-1.5 rounded-full transition-colors"
              >
                Sign Up
              </Link>
            </div>
          )}

          {/* Mobile menu toggle */}
          <button
            onClick={() => setIsMenuOpen(!isMenuOpen)}
            className="md:hidden p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-800"
          >
            {isMenuOpen ? (
              <X className="w-5 h-5" />
            ) : (
              <Menu className="w-5 h-5" />
            )}
          </button>
        </div>
      </div>

      {/* Mobile menu */}
      {isMenuOpen && (
        <div className="md:hidden border-t border-gray-100 dark:border-gray-800 bg-white dark:bg-gray-950 px-4 pb-4">
          {!isAdmin && (
            <form onSubmit={handleSearch} className="py-3">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search products…"
                  className="w-full pl-10 pr-4 py-2 text-sm rounded-full border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900 focus:outline-none focus:ring-2 focus:ring-orange-500"
                />
              </div>
            </form>
          )}
          <nav className="flex flex-col gap-1">
            {NAV_LINKS.map(({ href, label }) => (
              <Link
                key={href}
                href={href}
                onClick={() => setIsMenuOpen(false)}
                className="text-sm font-medium text-gray-700 dark:text-gray-300 hover:text-orange-600 py-2.5 border-b border-gray-50 dark:border-gray-900 last:border-0"
              >
                {label}
              </Link>
            ))}
          </nav>
        </div>
      )}
    </header>
  );
}
