import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";
import { WalletProviders } from "./wallet-provider";

export const metadata: Metadata = {
  title: "Portfolio Manager — Base Tokenized Stocks",
  description:
    "Multi-agent investment management for tokenized stocks on Base. Non-custodial, auditable decisions.",
};

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/markets", label: "Markets" },
  { href: "/research", label: "Research" },
  { href: "/history", label: "History" },
  { href: "/allocation", label: "Allocation" },
  { href: "/portfolio", label: "Portfolio" },
  { href: "/policy", label: "Policy" },
  { href: "/wallet", label: "Wallet" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-bg text-text antialiased">
        <WalletProviders>
        <header className="border-b border-border bg-surface">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
            <Link href="/" className="text-heading text-sm font-bold tracking-tight">
              PM<span className="text-accent">/</span>Base
            </Link>
            <nav aria-label="Main" className="flex flex-wrap gap-1">
              {NAV.map((n) => (
                <Link
                  key={n.href}
                  href={n.href}
                  className="rounded-sm px-3 py-2 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-text"
                >
                  {n.label}
                </Link>
              ))}
            </nav>
            <span className="ml-auto rounded-sm border border-warn/40 bg-warn/10 px-2 py-1 text-[10px] text-warn">
              NON-CUSTODIAL · YOUR WALLET SIGNS
            </span>
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
        <footer className="mx-auto max-w-6xl px-4 pb-8 pt-4 text-[11px] leading-relaxed text-muted">
          Reference values come from the Coinbase tokenized-stocks API or a labeled discovery
          snapshot and are not executable market prices. Tokenized stocks do not confer shareholder
          or voting rights. This manager never holds your keys and never signs: every swap is
          prepared as exact legs, stays pending until you approve it, and is signed by your own Base
          wallet. No custody, no transfers. Not available to US users.
        </footer>
        </WalletProviders>
      </body>
    </html>
  );
}
