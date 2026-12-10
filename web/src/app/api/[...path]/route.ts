import { NextRequest, NextResponse } from "next/server";

const API = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";

type Ctx = { params: Promise<{ path: string[] }> };

async function proxy(req: NextRequest, ctx: Ctx) {
  const { path } = await ctx.params;
  const url = `${API}/api/${path.join("/")}${req.nextUrl.search}`;
  const body = ["GET", "HEAD"].includes(req.method) ? undefined : await req.text();
  try {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    for (const name of ["authorization", "x-api-key", "x-wallet-address"]) {
      const value = req.headers.get(name);
      if (value) headers[name] = value;
    }
    const res = await fetch(url, {
      method: req.method,
      headers,
      body: body || undefined,
      cache: "no-store",
    });
    const text = await res.text();
    return new NextResponse(text, {
      status: res.status,
      headers: { "Content-Type": "application/json" },
    });
  } catch (e) {
    return NextResponse.json(
      { error: `market-data API unreachable: ${e instanceof Error ? e.message : e}` },
      { status: 503 }
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const DELETE = proxy;
