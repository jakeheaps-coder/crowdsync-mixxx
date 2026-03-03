import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CrowdSync AI DJ",
  description: "AI-powered DJ with crowd-aware mixing",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#0a0a0f]">{children}</body>
    </html>
  );
}
