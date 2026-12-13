import type { Metadata } from "next";
import "./globals.css";
import Navbar from "@/components/Navbar";
import { getCurrentSession } from "@/lib/auth";

export const metadata: Metadata = {
  title: "MerchantOp - Private WooCommerce MCP Connector",
  description: "Read-only merchant operations through a secure MCP connector.",
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const session = await getCurrentSession();

  return (
    <html lang="en">
      <body className="bg-gray-50 text-gray-900 font-sans min-h-screen flex flex-col">
        <Navbar isAuthenticated={Boolean(session)} />

        <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
          {children}
        </main>

        <footer className="bg-white border-t border-gray-200 mt-auto">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
            <p className="text-center text-sm text-gray-500">
              MerchantOp - Private WooCommerce MCP Connector
            </p>
          </div>
        </footer>
      </body>
    </html>
  );
}
