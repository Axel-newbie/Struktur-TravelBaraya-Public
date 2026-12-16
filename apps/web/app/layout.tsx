import type { ReactNode } from "react";
import "./globals.css";

export const metadata = {
  title: "Baraya Travel - Dashboard Pool",
  description: "Dashboard pool Baraya Travel",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="id">
      <body>{children}</body>
    </html>
  );
}
