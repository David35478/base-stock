import Link from "next/link";
import "./site/site.css";
import { Bogie, FramedScene, FeatureIcon, NAV_GLYPHS, Parade, StepArt } from "./site/art";
import { CopyValue } from "./site/CopyValue";

const CREW = [
  { variant: 1, name: "Fundamentals", line: "Reads what the token actually is, and what it is not." },
  { variant: 3, name: "Price action", line: "Trend, volume and the levels that matter." },
  { variant: 5, name: "Sentiment", line: "News, filings and the chatter around it." },
  { variant: 2, name: "Macro", line: "Rates, risk appetite and the sector it lives in." },
  { variant: 6, name: "On-chain", line: "Pools, liquidity and who is actually holding." },
  { variant: 8, name: "Risk", line: "Says no first, and can veto the whole trade." },
];

const FEATURES: Array<{ icon: "debate" | "trade" | "clock" | "log"; name: string; text: string }> = [
  {
    icon: "debate",
    name: "Argue, then decide",
    text: "A bull and a bear take opposite sides, a risk desk checks limits, then the CIO gives a verdict with confidence and reasons.",
  },
  {
    icon: "trade",
    name: "Buy, sell, rebalance",
    text: "Exact swap legs with a minimum-out floor, or a rebalance across your whole book to a target mix you set yourself.",
  },
  {
    icon: "clock",
    name: "Run on a schedule",
    text: "Weekly DCA, limit orders and an autopilot that watches drift — or nothing, if you would rather tap each trade.",
  },
  {
    icon: "log",
    name: "Write everything down",
    text: "Every decision, tool call and transaction hash is stored, so you can replay why the desk did what it did.",
  },
];

const STEPS = [
  {
    n: 1 as const,
    title: "Connect your Base wallet",
    text: "Your address is your identity. Same address, same book, on any assistant — nothing to sign up for.",
  },
  {
    n: 2 as const,
    title: "Add the MCP connector",
    text: "Two fields: name base-stock, and the connector URL. No key, no OAuth, no install.",
  },
  {
    n: 3 as const,
    title: "Talk in plain words",
    text: "“Buy $100 of NVDAc.” “Is my book drifting?” It answers with the plan, the risks and the exact legs.",
  },
  {
    n: 4 as const,
    title: "Let the agent wallet sign",
    text: "Register a separate hot wallet once and trades go out on their own. Or sign each swap yourself.",
  },
];

export default function BogyPage() {
  return (
    <div className="bogy" id="top">
      <header className="topbar wrap">
        <div className="topbar-grid">
          <div className="circles">
            <a className="circle" href="#crew" aria-label="Jump to the crew">
              {NAV_GLYPHS.grid}
            </a>
            <a className="circle" href="#how" aria-label="Jump to how it works">
              {NAV_GLYPHS.down}
            </a>
            <a className="circle" href="#install" aria-label="Jump to install">
              {NAV_GLYPHS.right}
            </a>
          </div>
          <a className="mark" href="#top" aria-label="Bogy Agent, back to top">
            <span className="mark-top">
              <i>✳</i> The <i>✳</i>
            </span>
            <span className="mark-word">Bogy Agent</span>
            <span className="mark-sub">Base · tokenized stocks · MCP</span>
          </a>
          <div className="badge-wrap">
            <span className="badge">
              40 tools
              <br />
              six bogy
              <br />
              agents
            </span>
          </div>
        </div>
        <div className="navrow">
          <nav className="navrow-inner" aria-label="Sections">
            <a href="#about">About</a>
            <a href="#crew">The crew</a>
            <a href="#how">How it works</a>
            <a href="#install">Install</a>
            <a href="#faq">FAQ</a>
            <Link href="/desk" className="cta-mini">
              Open the desk →
            </Link>
          </nav>
        </div>
      </header>

      <main>
        <section className="hero wrap">
          <p className="kicker">An AI desk for tokenized stocks</p>
          <h1 className="display">
            Six bogies <em>run</em> your book
          </h1>
          <p className="hero-lede">
            Bogy Agent is a research and trading desk that lives inside the assistant you already
            use. Ask about a stock and six agents dig, argue and hand the CIO a verdict. Then it
            sizes the trade, swaps on Base and rebalances your mix — from your own wallet.
          </p>
          <div className="hero-actions">
            <a className="btn btn-ink" href="#install">
              Add the connector <span className="arrow">→</span>
            </a>
            <a className="btn" href="#how">
              How it works
            </a>
          </div>
          <p className="hero-note">40 tools · no sign-up · no key to copy · not available to US users</p>
        </section>

        <div className="parade" aria-hidden="true">
          <Parade />
          <div className="parade-base" />
        </div>

        <section className="section section-rule" id="about">
          <div className="wrap split">
            <div className="split-left">
              <h2 className="section-title display">Meet the bogy agents</h2>
              <p className="copy">
                Bogy is six small monsters in six hats: fundamentals, price action, sentiment, macro,
                on-chain and risk. Ask about one tokenized stock and all six dig at the same time.
              </p>
              <p className="copy">
                Then they argue. A bull and a bear take opposite sides, risk checks every limit, and
                the CIO calls it with a confidence score and the reasoning written down. You get a
                desk, not a black box.
              </p>
              <a className="btn" href="#crew">
                Meet each of them <span className="arrow">→</span>
              </a>
            </div>
            <div className="split-right">
              <div className="hang">
                <span className="hang-pin" />
                <span className="hang-string" />
                <span className="hang-wire" />
                <div className="frame">
                  <FramedScene />
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="section section-rule" id="crew">
          <div className="wrap">
            <h2 className="section-title display">The crew</h2>
            <div className="crew">
              {CREW.map((c) => (
                <article className="crew-card" key={c.name}>
                  <Bogie variant={c.variant} className="crew-art" />
                  <h3>{c.name}</h3>
                  <p>{c.line}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="section section-rule" id="how">
          <div className="wrap">
            <h2 className="section-title display">How it works</h2>
            <div className="steps">
              {STEPS.map((s) => (
                <article className="step" key={s.n}>
                  <span className="step-num">{s.n}</span>
                  <StepArt n={s.n} />
                  <h3>{s.title}</h3>
                  <p>{s.text}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="section section-rule" id="why">
          <div className="wrap split">
            <div className="split-left">
              <h2 className="section-title display">Why six bogies?</h2>
              <ul className="feature-list">
                {FEATURES.map((f) => (
                  <li className="feature" key={f.name}>
                    <FeatureIcon name={f.icon} />
                    <div>
                      <h3 className="feature-name">{f.name}</h3>
                      <p>{f.text}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
            <div className="split-right">
              <div className="rules-box">
                <p className="label">What it will not do</p>
                <ul>
                  <li>Hold your money, or move it to itself.</li>
                  <li>Ask for a seed phrase or your main wallet key.</li>
                  <li>Send a swap with no minimum-out floor.</li>
                  <li>Trade past a limit you set, or hide a decision.</li>
                </ul>
                <p className="rules-note">
                  Your agent wallet is a separate hot wallet. Fund it with what you are willing to
                  risk; its key is encrypted on the server and never shown back.
                </p>
              </div>
            </div>
          </div>
        </section>

        <section className="install" id="install">
          <div className="wrap">
            <div className="install-head">
              <div>
                <p className="label">Two fields, that is it</p>
                <h2 className="section-title display">Install the bogy</h2>
              </div>
              <p className="install-aside">
                Works in Claude, ChatGPT and any other MCP client. No app to download, no account to
                create.
              </p>
            </div>
            <div className="install-grid">
              <div>
                <div className="panel">
                  <div className="panel-row">
                    <span className="panel-key">Name</span>
                    <span className="panel-val">base-stock</span>
                  </div>
                  <div className="panel-row">
                    <span className="panel-key">URL</span>
                    <CopyValue value="https://base-stock-production.up.railway.app/mcp" />
                  </div>
                  <div className="panel-row">
                    <span className="panel-key">Auth</span>
                    <span className="panel-val">none</span>
                  </div>
                </div>
                <p className="panel-note">
                  Then start a chat and say: “My Base wallet is 0xYOURWALLET. Connect it and show my
                  portfolio.”
                </p>
                <div className="prompt">
                  <span className="label">Try this first</span>
                  <code>
                    My Base wallet is <b>0xYOURWALLET</b>. Connect it, show my portfolio, and buy{" "}
                    <b>$100 of NVDAc</b> if the desk is bullish.
                  </code>
                </div>
                <div className="prompt">
                  <span className="label">And a schedule</span>
                  <code>
                    Buy <b>$50 of NVDAc</b> every Monday, and rebalance my book to <b>60% NVDAc</b>,{" "}
                    <b>40% AAPLc</b> whenever it drifts.
                  </code>
                </div>
              </div>
              <div>
                <div className="clients">
                  <div className="client">
                    <h3>Claude</h3>
                    <p>Settings → Connectors → Add custom connector, then paste the URL.</p>
                  </div>
                  <div className="client">
                    <h3>ChatGPT</h3>
                    <p>Settings → Connectors → Advanced → Developer mode → Add, then paste the URL.</p>
                  </div>
                  <div className="client">
                    <h3>Any MCP client</h3>
                    <p>Point it at the streamable HTTP endpoint above. Nothing else to configure.</p>
                  </div>
                </div>
                <div className="need">
                  <p className="label">Before you start</p>
                  <ol>
                    <li>A Base wallet address you already use.</li>
                    <li>USDC on Base, in that wallet or in your agent wallet.</li>
                    <li>Optionally, a separate agent wallet for hands-free trades.</li>
                  </ol>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="section" id="faq">
          <div className="wrap">
            <h2 className="section-title display">Questions the bogies get</h2>
            <div className="faq">
              <details>
                <summary>Does Bogy hold my money?</summary>
                <p>
                  No. There is no custody and no transfer to us. Trades leave your own wallet: either
                  your agent wallet signs them, or you sign each swap in your wallet app. The server
                  prepares exact legs with a minimum-out price floor.
                </p>
              </details>
              <details>
                <summary>What is an agent wallet, and why a separate one?</summary>
                <p>
                  An agent wallet is a hot wallet you create and fund with USDC. Register its key once
                  and the desk can trade hands-free. Because it is separate from your main wallet, the
                  worst case of a leaked key is limited to what you funded into it. The key is stored
                  encrypted and never returned.
                </p>
              </details>
              <details>
                <summary>Which stocks can it trade?</summary>
                <p>
                  Coinbase-issued tokenized stocks on Base — NVDAc, AAPLc, AMDc and the rest of the
                  universe the desk can search. Tokenized stocks track a price; they do not give you
                  shares, dividends or voting rights.
                </p>
              </details>
              <details>
                <summary>Can I see what it did and why?</summary>
                <p>
                  Every research run, proposal, decision and execution is stored with its reasoning
                  and transaction hash. The open desk at <Link href="/desk">/desk</Link> shows the same
                  book, history and policy from a browser.
                </p>
              </details>
              <details>
                <summary>Who should not use it?</summary>
                <p>
                  US users, and anyone who cannot afford to lose what they put in an agent wallet.
                  This is a software desk on a public chain, not a broker or an adviser.
                </p>
              </details>
            </div>
          </div>
        </section>
      </main>

      <footer className="footer">
        <div className="wrap">
          <div className="footer-top">
            <div className="footer-word">
              Bogy agent
              <span>Six agents. One book. No guessing.</span>
            </div>
            <nav className="footer-links" aria-label="Footer">
              <a href="#about">About</a>
              <a href="#install">Install</a>
              <a href="#faq">FAQ</a>
              <Link href="/desk">Open the desk</Link>
            </nav>
          </div>
          <p className="footer-small">
            Reference prices come from the Coinbase tokenized-stocks API or a labeled snapshot and are
            not executable market prices. Tokenized stocks do not confer shareholder or voting
            rights. Bogy Agent never holds your keys: your agent wallet signs every swap. Not
            available to US users.
          </p>
        </div>
      </footer>
    </div>
  );
}
