import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Bogy Agent — AI desk for tokenized stocks on Base",
  description:
    "Bogy Agent is a six-agent research and trading desk for tokenized stocks on Base. Add it to your LLM as an MCP connector, talk in plain words, and it researches, sizes, swaps and rebalances from your own agent wallet.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preload" href="/fonts/Anton-400.woff2" as="font" type="font/woff2" crossOrigin="" />
        <link
          rel="preload"
          href="/fonts/ArchivoNarrow-400.woff2"
          as="font"
          type="font/woff2"
          crossOrigin=""
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
