import type { Metadata } from "next";
import Link from "next/link";
import { WalletProviders } from "../wallet-provider";

export const metadata: Metadata = {
  title: "Bogy Agent — workspace",
  description: "Portfolio, research and trading workspace for Bogy Agent.",
};

const NAV = [
  { href: "/desk", label: "Overview" },
  { href: "/desk/markets", label: "Markets" },
  { href: "/desk/research", label: "Research" },
  { href: "/desk/history", label: "History" },
  { href: "/desk/allocation", label: "Allocation" },
  { href: "/desk/portfolio", label: "Portfolio" },
  { href: "/desk/policy", label: "Policy" },
  { href: "/desk/wallet", label: "Wallet" },
];

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-bg text-text antialiased">
      <WalletProviders>
        <header className="border-b border-border bg-surface">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
            <Link href="/" className="text-heading text-sm font-bold tracking-tight">
              BOGY<span className="text-accent">/</span>AGENT
            </Link>
            <nav aria-label="Main" className="flex flex-wrap gap-1">
              {NAV.map((n) => (
                <Link
                  key={n.href}
                  href={n.href}
                  className="flex min-h-[44px] items-center rounded-sm px-3 py-2 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-text"
                >
                  {n.label}
                </Link>
              ))}
            </nav>
            <span className="ml-auto rounded-sm border border-warn/40 bg-warn/10 px-2 py-1 text-[10px] text-warn">
              NON-CUSTODIAL · YOUR AGENT WALLET SIGNS
            </span>
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
        <footer className="mx-auto max-w-6xl px-4 pb-8 pt-4 text-[11px] leading-relaxed text-muted">
          Reference values come from the Coinbase tokenized-stocks API or a labeled discovery
          snapshot and are not executable market prices. Tokenized stocks do not confer shareholder
          or voting rights. Bogy Agent never holds your keys: your own agent wallet signs every
          swap, and the signing key stays encrypted on the server. No custody, no transfers. Not
          available to US users.
        </footer>
      </WalletProviders>
    </div>
  );
}
