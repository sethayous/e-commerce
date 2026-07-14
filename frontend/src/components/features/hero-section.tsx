import Link from "next/link";
export function HeroSection() {
  return (
    <section className="relative overflow-hidden bg-linear-to-br from-brand-600 via-brand-500 to-orange-400">
      <div
        className="absolute inset-0 opacity-10"
        style={{
          backgroundImage:
            "url(\"data:image/svg+xml,%3Csvg width='60' height='60' viewBox='0 0 60 60' xmlns='http://www.w3.org/2000/svg'%3E%3Cg fill='none' fill-rule='evenodd'%3E%3Cg fill='%23ffffff' fill-opacity='1'%3E%3Cpath d='M36 34v-4h-2v4h-4v2h4v4h2v-4h4v-2h-4zm0-30V0h-2v4h-4v2h4v4h2V6h4V4h-4zM6 34v-4H4v4H0v2h4v4h2v-4h4v-2H6zM6 4V0H4v4H0v2h4v4h2V6h4V4H6z'/%3E%3C/g%3E%3C/g%3E%3C/svg%3E\")",
        }}
      />
      <div className="relative max-w-7xl mx-auto px-4 py-20 md:py-28 flex flex-col items-center text-center gap-6">
        <span className="bg-white/20 text-white text-xs font-semibold uppercase tracking-widest px-3 py-1 rounded-full backdrop-blur-sm">
          AI-Powered Shopping
        </span>
        <h1 className="font-display text-4xl md:text-6xl font-bold text-white leading-tight max-w-3xl">
          Discover Products{" "}
          <em className="not-italic text-yellow-300">Made for You</em>
        </h1>
        <p className="text-white/80 text-lg max-w-xl">
          Smart recommendations, curated collections, and exclusive deals —
          personalized to your taste.
        </p>
        <div className="flex flex-col sm:flex-row gap-3 mt-2">
          <Link
            href="/products"
            className="bg-white text-brand-600 font-bold px-8 py-3.5 rounded-xl hover:bg-brand-50 transition-colors text-sm shadow-lg"
          >
            Shop Now →
          </Link>
          <Link
            href="/products?is_featured=true"
            className="bg-white/15 backdrop-blur-sm text-white font-semibold px-8 py-3.5 rounded-xl hover:bg-white/25 transition-colors text-sm border border-white/30"
          >
            View Featured
          </Link>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-6 mt-4 text-white/70 text-sm">
          <span>✓ Live variant stock</span>
          <span>✓ Cash on delivery</span>
          <span>✓ Behavior-aware recommendations</span>
        </div>
      </div>
    </section>
  );
}
