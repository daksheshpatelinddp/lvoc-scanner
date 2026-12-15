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
  async fetch() {
    const h = { "Access-Control-Allow-Origin": "*", "Content-Type": "application/json" };
    try {
      if (!cookie || Date.now() - cookieAt > 240000) await getCookie();
      let r = await call();
      if (r.status !== 200) { await getCookie(); r = await call(); }
      return new Response(r.body, { status: r.status, headers: h });
    } catch (e) {
      return new Response(JSON.stringify({ error: String(e) }), { status: 502, headers: h });
    }
  }
};
