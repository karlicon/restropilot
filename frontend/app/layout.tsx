import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DinePilot AI — Your restaurant’s AI co-pilot",
  description: "Live floor, waitlist and restaurant operations.",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>{children}</body>
    </html>
  );
}
