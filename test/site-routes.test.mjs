// Every internal link in the web app must land on a route that exists.
import { describe, it, expect } from "vitest";
import fs from "node:fs";
import path from "node:path";

const APP = path.resolve("web/src/app");

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? walk(p) : [p];
  });
}

function hrefs(file) {
  const src = fs.readFileSync(file, "utf8");
  const out = [];
  const re = /href="(\/[^"#?]*)"/g;
  let m;
  while ((m = re.exec(src))) out.push(m[1]);
  return out;
}

function routeExists(href) {
  const clean = href.replace(/\/+$/, "");
  if (clean === "") return fs.existsSync(path.join(APP, "page.tsx"));
  return fs.existsSync(path.join(APP, clean.slice(1), "page.tsx"));
}

const isAsset = (href) => /\.[a-z0-9]+$/i.test(href);

describe("internal links resolve", () => {
  const files = walk(APP).filter((f) => f.endsWith(".tsx") && !f.includes(`${path.sep}site${path.sep}`));
  const all = files
    .flatMap((f) => hrefs(f).map((href) => ({ file: path.relative(process.cwd(), f), href })))
    .filter((l) => !isAsset(l.href));

  it("has no link to the removed dashboard", () => {
    const stale = all
      .filter((l) => l.href.startsWith("/desk") || l.href.startsWith("/app"))
      .map((l) => `${l.href} (${l.file})`);
    expect(stale).toEqual([]);
    expect(fs.existsSync(path.join(APP, "desk"))).toBe(false);
  });

  it("has a page.tsx for every linked route", () => {
    const broken = all.filter((l) => !routeExists(l.href)).map((l) => `${l.href} (${l.file})`);
    expect(broken).toEqual([]);
  });
});

describe("in-page anchors resolve", () => {
  const page = fs.readFileSync(path.join(APP, "page.tsx"), "utf8");
  const targets = [...page.matchAll(/href="#([^"]+)"/g)].map((m) => m[1]);

  it("finds section anchors", () => {
    expect(targets.length).toBeGreaterThan(5);
  });

  it("has an element id for every anchor", () => {
    const missing = targets.filter((id) => !page.includes(`id="${id}"`));
    expect(missing).toEqual([]);
  });
});

describe("bogy site facts", () => {
  const page = fs.readFileSync(path.join(APP, "page.tsx"), "utf8");

  it("ships the connector URL and the product name", () => {
    expect(page).toContain("https://base-stock-production.up.railway.app/mcp");
    expect(page).toContain("Bogy Agent");
  });
});
