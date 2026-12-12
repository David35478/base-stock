# base-stock

An AI portfolio manager for tokenized stocks on Base (Coinbase-issued
`NVDAc`, `AAPLc`, `AMDc` and the rest of the universe). You talk to it in plain
language in your own AI assistant; it researches assets, builds a plan around
your target allocation, and buys, sells or rebalances on Base from your own
wallet.

It is not a separate app and there is no sign-up. The whole product is an MCP
connector you add to the assistant you already use (Claude, ChatGPT or any
other MCP client).

## What you need

1. **A Base wallet address** — the address your wallet app or Base Wallet MCP
   already uses. That address is your identity: same address, same portfolio,
   on any assistant.
2. **An agent wallet (optional, for hands-free trading)** — a separate hot
   wallet you fund with USDC and keep apart from your main wallet. Register its
   private key once and every buy, sell, rebalance and scheduled order is signed
   and sent for you. If you don't want that, you can sign each swap yourself in
   your wallet app instead.
3. **USDC on Base** — either in the agent wallet (hands-free) or in the wallet
   you sign with (manual).

Never give the assistant a seed phrase or your main wallet's key. The agent
wallet exists so a leaked key can only lose what you funded into it.

## Install in any LLM

Add a custom connector with these two values:

| Field | Value |
| --- | --- |
| Name | `base-stock` |
| URL | `https://base-stock-production.up.railway.app/mcp` |

Authentication: none.

- **Claude** — Settings → Connectors → Add custom connector.
- **ChatGPT** — Settings → Connectors → Advanced → Developer mode → Add.
- **Any other MCP client** — point it at the URL above (streamable HTTP).

Nothing else to configure and no key to copy. Then start a chat and say:

```
My Base wallet is 0xYOURWALLET. Connect it and show my portfolio.
```

The assistant connects the wallet, reads your real on-chain balances and from
then on passes your address with every request, so your book stays yours.

To turn on hands-free trading, say once:

```
Use this wallet for trading: 0x<agent wallet private key>
```

The key is stored encrypted, is never shown back and never leaves the server.
Check it any time with *"is my agent wallet ready?"*.

More guidance for the assistant itself lives in
[skills/base-stock/SKILL.md](skills/base-stock/SKILL.md).

## Features

**Markets**
- Search tokenized stocks by ticker or name, with the Base contract address.
- Full asset detail: what the token represents, rights and risk disclosures.

**Wallet and holdings**
- Connect a Base wallet by address and track it read-only.
- Sync live on-chain USDC and tokenized-stock balances at any time — the chain
  is the source of truth, never a hand-typed holding.
- Wallet status: verification, last sync, tracked positions and total value.

**Research**
- Six specialized agents research one asset in parallel: fundamentals, price
  action, sentiment, macro, on-chain and risk.
- A contrarian debate round, explicit risk checks, then a CIO verdict with a
  score, confidence and the reasoning behind it.
- Every report shows its data quality and sources; past runs and past decisions
  are kept and searchable.

**Portfolio and allocation**
- Target weights per book (strategic and tactical), with the remainder as cash.
- Drift tracking against your targets and a rebalance band.
- A deterministic trade plan: which positions are over- and underweight, what
  to sell, what to buy, what gets skipped.
- Rebalance proposals with the full plan, costs and post-trade allocation,
  which you approve, reject or let run automatically.

**Trading**
- Buy by dollar amount ("buy $50 of NVDA") or sell by amount or by quantity.
- Buy and sell tokenized stocks on Base through Aerodrome liquidity.
- One-call rebalance: sells fund the buys, and every leg carries a minimum
  output so a bad price aborts instead of filling.
- Hands-free execution from your agent wallet, with the transaction hash
  reported back; or manual signing in your wallet app if you prefer.
- Execution tracking: which legs are confirmed, which failed, with hashes.

**Scheduled and automatic trading**
- **DCA** — "buy $50 of NVDA every week": the service fires the schedule on its
  own and executes from your agent wallet.
- **Limit buy / limit sell** — "buy if NVDAc drops below $120": fires when the
  price crosses your trigger.
- **Autopilot** — a monitoring loop that re-syncs balances, checks drift and
  files (or executes) a rebalance at an interval you choose.

**Risk, policy and records**
- Per-order cap, rolling 24-hour turnover cap and maximum single-position share,
  enforced before any order is sized.
- Refuses to price a trade on a stale reference price.
- Slippage tolerance on every swap.
- Notifications: a webhook of your own receives proposal, drift-breach and
  execution events.
- Performance: average-cost basis, realized and unrealized P&L per position.
- Full audit trail of decisions, proposals, approvals and executions.
- Agent activity stats: how many reports ran, stances, confidence and whether
  data was live or a snapshot.

## Example prompts

```
What tokenized stocks can I buy on Base?
Research NVDAc — is it a buy right now?
What's my portfolio worth, and how far is it from target?
Buy $50 of NVDA.
Sell half my AAPLc.
Rebalance me back on target.
Buy $50 of NVDA every Monday.
Buy $25 of AMDc if it drops below $90.
Make it 40% NVDAc and 20% AAPLc, and alert me when it drifts 5%.
Don't risk more than $200 on any single trade.
How much have I made so far?
What did you do while I was away?
```

## Dashboard

A web dashboard ships with the same deployment and shows the same book: markets,
research runs, history, allocation, policy, portfolio and wallet.

## Notes

- Tokenized stocks trade on Base, not on a stock exchange. They track the share
  price; they are not the share itself.
- The manager never holds your main wallet's keys. Automatic trading happens
  only from the separate agent wallet you register, and only within the risk
  limits you set.
- Decimals, tickers and contract addresses come from the asset registry, and
  assets are always identified by contract address, never by ticker alone.
