// Cloudflare Worker: NSE proxy (paste into Workers editor)
const URL_ = "https://www.nseindia.com/api/equity-stockIndices?index=SECURITIES%20IN%20F%26O";
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36";
let cookie = "", cookieAt = 0;

async function getCookie() {
  const r = await fetch("https://www.nseindia.com/", { headers: { "User-Agent": UA, "Accept": "text/html" } });
  cookie = r.headers.getSetCookie().map(c => c.split(";")[0]).join("; ");
  cookieAt = Date.now();
}
const call = () => fetch(URL_, { headers: {
  "User-Agent": UA, "Accept": "application/json", "Cookie": cookie,
  "Referer": "https://www.nseindia.com/market-data/live-equity-market" } });

export default {
  async fetch(req) {
    const h = { "Access-Control-Allow-Origin": "*", "Content-Type": "application/json" };
    const u = new URL(req.url);
    try {
      if (u.pathname === "/yahoo") {                       // Yahoo 5-min history for the Backtest tab
        const s = u.searchParams.get("s") || "";
        if (!/^[A-Z0-9&.\-]{1,20}$/.test(s)) return new Response("bad symbol", { status: 400, headers: h });
        const y = await fetch(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(s)}?interval=5m&range=60d`,
          { headers: { "User-Agent": UA }, cf: { cacheTtl: 1800, cacheEverything: true } });
        return new Response(y.body, { status: y.status, headers: h });
      }
      if (!cookie || Date.now() - cookieAt > 240000) await getCookie();
      let r = await call();
      if (r.status !== 200) { await getCookie(); r = await call(); }
      return new Response(r.body, { status: r.status, headers: h });
    } catch (e) {
      return new Response(JSON.stringify({ error: String(e) }), { status: 502, headers: h });
    }
  }
};
