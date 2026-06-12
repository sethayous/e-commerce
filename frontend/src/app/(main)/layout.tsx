// Route group layout — Navbar/Footer now handled by root layout.tsx
// This file keeps the (main) route group working without double-wrapping.
export default function MainLayout({ children }: { children: React.ReactNode }) {
  return <>{children}</>
}
