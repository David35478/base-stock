"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WagmiProvider } from "wagmi";
import { createConfig, http } from "wagmi";
import { base } from "wagmi/chains";
import { injected, coinbaseWallet } from "wagmi/connectors";

export const wagmiConfig = createConfig({
  chains: [base],
  connectors: [injected({ shimDisconnect: true }), coinbaseWallet({ appName: "Portfolio Manager" })],
  transports: { [base.id]: http() },
});

const qc = new QueryClient();

export function WalletProviders({ children }: { children: React.ReactNode }) {
  return (
    <WagmiProvider config={wagmiConfig}>
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    </WagmiProvider>
  );
}

export interface WalletStatus {
  address: string | null;
  verified: boolean;
  autopilot: boolean;
  interval_minutes: number;
  last_sync_at: string | null;
  last_scan_at: string | null;
  positions: number;
  total_value_usd: number | null;
  network: string;
  execution: string;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json();
}

export { useAccount, useConnect, useDisconnect, useSignMessage } from "wagmi";
