import Link from "next/link";
import { Package } from "lucide-react";

const FOOTER_LINKS = {
  Shop: [
    { label: "All Products", href: "/products" },
    { label: "Featured", href: "/products?is_featured=true" },
    { label: "Deals 🔥", href: "/deals" },
  ],
  Support: [
    { label: "Help Center", href: "/help" },
    { label: "Track Order", href: "/dashboard" },
    { label: "Returns", href: "/returns" },
    { label: "Contact", href: "/contact" },
  ],
  Company: [
    { label: "About Us", href: "/about" },
    { label: "Blog", href: "/blog" },
    { label: "Careers", href: "/careers" },
  ],
  Legal: [
    { label: "Privacy Policy", href: "/privacy" },
    { label: "Terms", href: "/terms" },
  ],
};

export function Footer() {
  return (
    <footer className="bg-gray-950 text-gray-400 mt-20">
      <div className="max-w-7xl mx-auto px-4 py-12">
        <div className="grid grid-cols-2 gap-8 md:grid-cols-5 mb-10">
          <div className="col-span-2 md:col-span-1">
            <Link href="/" className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 bg-orange-500 rounded-lg flex items-center justify-center">
                <Package className="w-5 h-5 text-white" />
              </div>
              <span className="font-bold text-white">PhsarKhmer</span>
            </Link>
            <p className="text-sm leading-relaxed text-gray-500">
              AI-powered shopping. Curated products, smart recommendations.
            </p>
            <div className="flex flex-wrap gap-2 mt-4">
              {["Visa", "Mastercard", "PayPal", "ABA Pay", "KHQR"].map((p) => (
                <span
                  key={p}
                  className="text-xs bg-gray-800 text-gray-400 px-2 py-1 rounded font-mono"
                >
                  {p}
                </span>
              ))}
            </div>
          </div>
          {Object.entries(FOOTER_LINKS).map(([section, links]) => (
            <div key={section}>
              <h3 className="text-sm font-semibold text-white mb-3">
                {section}
              </h3>
              <ul className="space-y-2">
                {links.map(({ label, href }) => (
                  <li key={href}>
                    <Link
                      href={href}
                      className="text-sm hover:text-white transition-colors"
                    >
                      {label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="border-t border-gray-800 pt-6 flex flex-col sm:flex-row items-center justify-between gap-3">
          <p className="text-xs text-gray-600">
            © {new Date().getFullYear()} PhsarKhmer. All rights reserved.
          </p>
          <p className="text-xs text-gray-600">Built with FastAPI + Next.js</p>
        </div>
      </div>
    </footer>
  );
}
