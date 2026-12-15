import os, time, threading, datetime as dt, requests
from flask import Flask, jsonify, send_from_directory

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
RISK = float(os.getenv("RISK_PER_TRADE", 50))
TOPN = int(os.getenv("TOPN", 10))            # candidates per side, frozen at 9:20
POLL = float(os.getenv("POLL_SECONDS", 6))   # NSE poll gap; extra poll 1s after each 5-min close
LAST_IDX = 23                                # candle starting 11:10 closes 11:15
TG, CHAT = os.getenv("TG_TOKEN"), os.getenv("TG_CHAT")
URL = "https://www.nseindia.com/api/equity-stockIndices?index=SECURITIES%20IN%20F%26O"
HOME = "https://www.nseindia.com/"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
       "Accept": "application/json", "Accept-Language": "en-US,en;q=0.9",
       "Referer": "https://www.nseindia.com/market-data/live-equity-market"}

app = Flask(__name__)
ses = requests.Session(); ses.headers.update(HDR)
lock = threading.Lock()
st = {}

def reset(day):
    st.clear()
    st.update(day=day, stocks={}, bias=None, cands=None, setups={}, adv=0, dec=0,
              last=None, err=None, sent=set())

def label(j):
    m = 555 + 5 * j
    return f"{m // 60:02d}:{m % 60:02d}"

def tg(msg):
    if not (TG and CHAT): return
    def go():
        try: requests.post(f"https://api.telegram.org/bot{TG}/sendMessage", data={"chat_id": CHAT, "text": msg}, timeout=8)
        except Exception: pass
    threading.Thread(target=go, daemon=True).start()

def fetch():
    r = None
    for _ in range(3):
        r = ses.get(URL, timeout=8)
        if r.status_code == 200: return r.json()["data"]
        ses.get(HOME, timeout=8)
    raise RuntimeError(f"NSE returned {r.status_code}")

def update(rows, now):
    secs = now.hour * 3600 + now.minute * 60 + now.second - 555 * 60
    i, into = secs // 300, secs % 300
    S = st["stocks"]
    for r in rows:
        s = r.get("symbol", "")
        if not s or " " in s: continue   # skip the index summary row
        p, v = r["lastPrice"], r["totalTradedVolume"]
        d = S.setdefault(s, dict(bars={}, dh=r["dayHigh"], dl=r["dayLow"]))
        d["pc"] = r["pChange"]
        b = d["bars"].get(i)
        if b is None:
            if i - 1 in d["bars"]: d["bars"][i - 1]["v1"] = v   # close previous bar on first poll after boundary
            b = d["bars"][i] = dict(o=r["open"] if i == 0 else p, h=p, l=p, c=p, v0=v, v1=v, partial=into > 20)
        b["c"], b["v1"] = p, v
        b["h"] = max(b["h"], p, r["dayHigh"] if r["dayHigh"] > d["dh"] else 0)
        b["l"] = min(b["l"], p, r["dayLow"] if r["dayLow"] < d["dl"] else 1e18)
        d["dh"], d["dl"] = r["dayHigh"], r["dayLow"]
    pcs = [d["pc"] for d in S.values()]
    st["adv"], st["dec"] = sum(x > 0 for x in pcs), sum(x < 0 for x in pcs)
    if st["cands"] is None and i >= 1 and len(S) > 50:   # freeze bias + candidates at ~9:20
        st["bias"] = "LONG" if st["adv"] > st["dec"] else "SHORT"
        rank = sorted(S, key=lambda k: S[k]["pc"], reverse=(st["bias"] == "LONG"))
        st["cands"] = rank[:TOPN]
    if st["cands"]: scan(i)

def scan(i):
    side_ = st["bias"]; out = {}; skipped = 0
    for s in st["cands"]:
        bars = st["stocks"][s]["bars"]; b0 = bars.get(0)
        if not b0 or b0["c"] == b0["o"]: continue
        if (b0["c"] > b0["o"]) != (side_ == "LONG"): continue
        # every completed candle 1..i-1 must be fully captured, else the day's lowest volume is unreliable
        if any(k not in bars or bars[k]["partial"] for k in range(1, i)):
            skipped += 1; continue
        best, run = None, None
        for k in range(0, i):                      # includes the first 3 candles in the running minimum
            bk = bars[k]; vk = bk["v1"] - bk["v0"]
            opp = (bk["c"] < bk["o"]) if side_ == "LONG" else (bk["c"] > bk["o"])
            if 3 <= k <= LAST_IDX and opp and run is not None and vk < run:
                best = k                           # lowest volume so far and opposite colour; latest one wins
            run = vk if run is None else min(run, vk)
        if best is None: continue
        j, b = best, bars[best]
        trig, sl = (b["h"], b["l"]) if side_ == "LONG" else (b["l"], b["h"])
        rng = b["h"] - b["l"]
        later = [x for k, x in bars.items() if k > j]
        hit = any(x["h"] > trig for x in later) if side_ == "LONG" else any(x["l"] < trig for x in later)
        status = "TRIGGERED" if hit else "WAIT"
        out[s] = dict(sym=s, side=side_, candle=label(j), vol=b["v1"] - b["v0"], trigger=round(trig, 2),
                      sl=round(sl, 2), qty=int(RISK // rng) if rng > 0 else 0, ltp=bars[i]["c"], status=status)
        key = (s, j, status)
        if key not in st["sent"]:
            st["sent"].add(key)
            tg(f"{status}: {side_} {s}\ncandle {label(j)} vol {out[s]['vol']}\ntrigger {trig} SL {sl} qty {out[s]['qty']}")
    st["setups"] = out; st["skipped"] = skipped

def loop():
    reset(None)
    while True:
        now = dt.datetime.now(IST)
        try:
            if now.weekday() < 5 and dt.time(9, 14) <= now.time() <= dt.time(11, 25):
                with lock:
                    if st["day"] != now.date(): reset(now.date())
                rows = fetch()
                with lock:
                    update(rows, now); st["last"] = now.strftime("%H:%M:%S"); st["err"] = None
        except Exception as e:
            st["err"] = str(e)
        t = now.minute * 60 + now.second + now.microsecond / 1e6 - 555 * 60
        to_close = 300 - (t % 300)
        time.sleep(max(0.5, min(POLL, to_close + 1)))

threading.Thread(target=loop, daemon=True).start()

@app.get("/api/state")
def state():
    with lock:
        out = dict(bias=st["bias"], adv=st["adv"], dec=st["dec"], last=st["last"], err=st["err"],
                   n=len(st["stocks"]), skipped=st.get("skipped", 0), setups=sorted(st["setups"].values(), key=lambda x: x["status"] != "TRIGGERED"))
    r = jsonify(out); r.headers["Access-Control-Allow-Origin"] = "*"; return r

@app.get("/health")
def health(): return "ok"

@app.get("/")
def index(): return send_from_directory(os.path.dirname(os.path.abspath(__file__)), "index.html")
