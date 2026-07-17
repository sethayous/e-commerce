import type { Metadata } from "next";
import { ThemeProvider } from "next-themes";
import { Toaster } from "react-hot-toast";
import { QueryProvider } from "@/src/components/providers/query-provider";
import { Navbar } from "@/src/components/layout/navbar";
import { Footer } from "@/src/components/layout/footer";
import { CartDrawer } from "@/src/components/features/cart-drawer";
import { ChatbotWidget } from "@/src/components/features/chatbot-widget";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    template: "%s | PhsarKhmer Smart E-Commerce",
    default: "PhsarKhmer Smart E-Commerce",
  },
  description: "Discover curated products with AI-powered recommendations.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" suppressHydrationWarning data-scroll-behavior="smooth">
      <body className="min-h-screen bg-white text-gray-900 antialiased dark:bg-gray-950 dark:text-gray-100">
        <ThemeProvider
          attribute="class"
          defaultTheme="system"
          enableSystem
          enableColorScheme
          disableTransitionOnChange
        >
          <QueryProvider>
            <div className="flex flex-col min-h-screen">
              <Navbar />
              <CartDrawer />
              <ChatbotWidget />
              <main className="flex-1">{children}</main>
              <Footer />
            </div>
            <Toaster
              position="top-right"
              toastOptions={{
                className: "!text-sm",
                success: {
                  iconTheme: { primary: "#ed7620", secondary: "#fff" },
                },
              }}
            />
          </QueryProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
