"""News -> BTC study (docs/NEWS-SIGNAL-PREREG.md) and the hourly news_signal/latest.json writer.

Pure functions take rows / candles so tests need no network. Only `fetch_btc_hours` talks to Binance.
"""
from __future__ import annotations

import json
import random
from bisect import bisect_left
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOUR = 3600
SEED = 20261209
REPS = 5000
COST = 0.001          # round trip 0.10%
STALE_SEC = 3 * HOUR  # t0 - published_at above this = old article picked up late
CLUSTER_SEC = 4 * HOUR
HORIZONS = (4, 24)
DEFS = ("D1", "D2", "D3")
BINANCE_HOSTS = ("https://api.binance.com", "https://data-api.binance.vision")


def _ts(iso: str | None) -> float | None:
    try:
        return datetime.fromisoformat(iso).timestamp() if iso else None
    except ValueError:
        return None


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def direction(row: dict, d: str) -> int:
    """+1 호재, -1 악재, 0 = not an event under definition d."""
    if d == "D3":
        return {"POSITIVE": 1, "CRITICAL": -1}.get(row.get("rule_tag") or "", 0)
    if not row.get("classified"):
        return 0
    imp = row.get("importance") or 0
    if imp < (4 if d == "D1" else 5):
        return 0
    return {"bullish": 1, "bearish": -1}.get(row.get("direction") or "", 0)


def known_at(row: dict) -> float | None:
    """When our system knew this row's verdict; None if it is an old article picked up late."""
    t0 = max(filter(None, (_ts(row.get("collected_at")), _ts(row.get("labelled_at")))), default=None)
    pub = _ts(row.get("published_at"))
    if t0 is None or (pub is not None and t0 - pub > STALE_SEC):
        return None
    return t0


def events(rows: list[dict], d: str) -> list[tuple[float, int, dict]]:
    """(t0, sign, row) sorted by time; same-definition events within 4 h of a kept one are dropped."""
    raw = sorted((t0, s, r) for r in rows if (s := direction(r, d)) and (t0 := known_at(r)) is not None)
    out: list[tuple[float, int, dict]] = []
    for t0, s, r in raw:
        if not out or t0 - out[-1][0] >= CLUSTER_SEC:
            out.append((t0, s, r))
    return out


class Hours:
    """BTC 1h candles: list of (open_time_sec, open, close), sorted, no gaps assumed but checked."""

    def __init__(self, candles: list[tuple[float, float, float]]) -> None:
        self.c = sorted(candles)
        self.t = [c[0] for c in self.c]

    def ret(self, i: int, h: int) -> float | None:
        j = i + h - 1
        if i < 0 or j >= len(self.c) or self.c[j][0] - self.c[i][0] != (h - 1) * HOUR:
            return None  # missing candles -> no value rather than a wrong one
        return self.c[j][2] / self.c[i][1] - 1

    def entry(self, t0: float) -> int:
        return bisect_left(self.t, t0)

    def range_idx(self, lo: float, hi: float, h: int) -> list[int]:
        """Candle indexes whose open is in [lo, hi) and whose h-hour return exists."""
        return [i for i in range(bisect_left(self.t, lo), bisect_left(self.t, hi)) if self.ret(i, h) is not None]


def test(ev: list[tuple[float, int, dict]], hours: Hours, h: int, lo: float, hi: float,
         seed: int = SEED) -> dict | None:
    """Mean signed h-hour return of events vs. random hours of [lo, hi) with the same signs."""
    pairs = [(s, r) for t0, s, _ in ev if (r := hours.ret(hours.entry(t0), h)) is not None]
    pool = hours.range_idx(lo, hi, h)
    if not pairs or not pool:
        return None
    n = len(pairs)
    obs = sum(s * r for s, r in pairs) / n
    obs_abs = sum(abs(r) for _, r in pairs) / n
    rnd = random.Random(seed)
    poolr = [hours.ret(i, h) for i in pool]
    up = down = 0
    for _ in range(REPS):
        m = sum(s * rnd.choice(poolr) for s, _ in pairs) / n
        up += m >= obs
        down += m <= obs
    p_up, p_down = (1 + up) / (1 + REPS), (1 + down) / (1 + REPS)
    return {"n": n, "mean_signed_pct": round(obs * 100, 4), "p_up": round(p_up, 4), "p_down": round(p_down, 4),
            "p_two": round(min(1.0, 2 * min(p_up, p_down)), 4),
            "abs_move_ratio": round(obs_abs / (sum(abs(r) for r in poolr) / len(poolr) or 1), 3),
            "bullish_n": sum(1 for s, _ in pairs if s > 0), "bearish_n": sum(1 for s, _ in pairs if s < 0)}


def study(rows: list[dict], hours: Hours, now: float) -> dict:
    """Run the pre-registered study. Returns the full result record (selection + maybe confirmation)."""
    last_ok = now - 25 * HOUR  # needs 24 h of candles after the entry hour
    evs = {d: [e for e in events(rows, d) if e[0] <= last_ok] for d in DEFS}
    allt = sorted(e[0] for d in DEFS for e in evs[d])
    rec: dict = {"prereg": "docs/NEWS-SIGNAL-PREREG.md", "ran_at": _iso(now)}
    if len(allt) < 2:
        return {**rec, "result": "INSUFFICIENT_DATA", "why": f"자격 있는 사건 {len(allt)}개"}
    start, end = allt[0], allt[-1]
    cut = start + 0.6 * (end - start)
    rec["split"] = {"start": _iso(start), "cut": _iso(cut), "end": _iso(end)}
    sel = {}
    for d in DEFS:
        for h in HORIZONS:
            ev = [e for e in evs[d] if e[0] < cut - h * HOUR]  # window must not cross the cut
            r = test(ev, hours, h, start, cut - h * HOUR)
            sel[f"{d}_{h}h"] = r
    rec["selection"] = sel
    ok = [(k, v) for k, v in sel.items() if v and v["n"] >= 15]
    if not ok:
        return {**rec, "result": "INSUFFICIENT_DATA", "why": "앞 구간에 사건 15개 이상인 후보 없음"}
    order = [f"{d}_{h}h" for d in DEFS for h in HORIZONS]
    key, best = min(ok, key=lambda kv: (kv[1]["p_two"], order.index(kv[0])))
    mode = "follow" if best["p_up"] <= best["p_down"] else "fade"
    rec["chosen"] = {"candidate": key, "mode": mode, "selection_p_two": best["p_two"]}
    if best["p_two"] >= 0.10:
        return {**rec, "result": "FAIL", "why": f"앞 구간에서도 신호 없음 (최선 {key} p={best['p_two']})"}
    d, h = key.split("_")[0], int(key.split("_")[1][:-1])
    ev = [e for e in evs[d] if e[0] >= cut]
    n = sum(1 for t0, _, _ in ev if hours.ret(hours.entry(t0), h) is not None)  # count only, no outcomes
    if n < 10:
        return {**rec, "result": "INSUFFICIENT_DATA", "why": f"확인 구간 사건 {n}개 (<10), 뒤 구간 아직 안 열었음"}
    r = test(ev, hours, h, cut, end + HOUR)
    sign = 1 if mode == "follow" else -1
    p_one = r["p_up"] if mode == "follow" else r["p_down"]
    net = sign * r["mean_signed_pct"] / 100 - COST
    passed = p_one < 0.05 and net > 0
    return {**rec, "confirm": {**r, "p_one": p_one, "net_after_cost_pct": round(net * 100, 4)},
            "result": "PASS" if passed else "FAIL",
            "why": f"확인 구간 {key} {mode}: n={r['n']}, 한쪽 p={p_one}, 비용 뺀 평균 {net * 100:+.3f}%"}


def fetch_btc_hours(start: float, end: float, session=None) -> Hours:
    """Binance BTCUSDT spot 1h klines [start, end] (public, no key)."""
    import requests
    s = session or requests.Session()
    out: list[tuple[float, float, float]] = []
    t = int(start // HOUR * HOUR * 1000)
    while t < end * 1000:
        last = None
        for host in BINANCE_HOSTS:
            try:
                r = s.get(f"{host}/api/v3/klines", params={"symbol": "BTCUSDT", "interval": "1h",
                                                          "startTime": t, "limit": 1000}, timeout=20)
                r.raise_for_status()
                rows = r.json()
                break
            except Exception as exc:  # next host
                last = exc
        else:
            raise RuntimeError(f"Binance 1시간봉을 못 받았습니다: {last}")
        if not rows:
            break
        out += [(k[0] / 1000, float(k[1]), float(k[4])) for k in rows if k[6] / 1000 <= end]
        t = rows[-1][0] + HOUR * 1000
    return Hours(out)


# ---------------------------------------------------------------- hourly latest.json

def lean(rows: list[dict], result: dict, now: float) -> dict:
    """What latest.json says right now, given the locked study result."""
    passed = result.get("result") == "PASS"
    base = {"schema": "news_signal/1", "generated_at": _iso(now),
            "generated_at_kst": datetime.fromtimestamp(now, KST).strftime("%Y-%m-%d %H:%M"),
            "validated": passed,
            "study": {k: result.get(k) for k in ("result", "why", "ran_at", "chosen")},
            "lean": "neutral", "valid_until": None, "events": []}
    if not passed:
        base["reason_ko"] = ("연구 불통과 또는 미확정: 뉴스로 매매 판단을 바꾸지 마세요."
                             f" ({result.get('result', 'NOT_RUN')})")
        return base
    d, h = result["chosen"]["candidate"].split("_")
    h = int(h[:-1])
    flip = 1 if result["chosen"]["mode"] == "follow" else -1
    live = [e for e in events(rows, d) if now - h * HOUR <= e[0] <= now]
    signs = {s * flip for _, s, _ in live}
    base["events"] = [{"at": _iso(t0), "source": r.get("source"), "title": r.get("title"),
                       "direction": r.get("direction") or r.get("rule_tag"), "importance": r.get("importance")}
                      for t0, _, r in live[-5:]]
    if not live:
        base["reason_ko"] = f"지난 {h}시간 큰 뉴스 없음"
    elif len(signs) > 1:
        base["reason_ko"] = f"지난 {h}시간 호재·악재가 엇갈림"
    else:
        s = signs.pop()
        base["lean"] = "bullish" if s > 0 else "bearish"
        base["valid_until"] = _iso(live[-1][0] + h * HOUR)
        t = live[-1][2]
        base["reason_ko"] = (f"{'따라가기' if flip > 0 else '거꾸로'} 규칙: {t.get('source')} "
                             f"「{t.get('summary_ko') or t.get('title')}」 뒤 {h}시간")
    return base


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)  # readers never see a half-written file


def load_result(out_dir: Path) -> dict:
    p = out_dir / "study_result.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"result": "NOT_RUN"}
