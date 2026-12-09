import random
from datetime import datetime, timezone

from news_feed import signal as S

T0 = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()
H = 3600


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def market(n_hours, effect_at=None, effect=0.0, seed=1):
    """Random walk; after each (t, sign) in effect_at the next 24 h drift by sign*effect in total."""
    rnd = random.Random(seed)
    drift = {}
    for t, s in effect_at or []:
        k = int((t - T0) // H) + 1
        for j in range(k, k + 24):
            drift[j] = drift.get(j, 0) + s * effect / 24
    p, out = 100.0, []
    for i in range(n_hours):
        o = p
        p = o * (1 + rnd.gauss(0, 0.004) + drift.get(i, 0))
        out.append((T0 + i * H, o, p))
    return S.Hours(out)


def news(n, span_h, seed=2):
    rnd = random.Random(seed)
    rows, ev = [], []
    for k in range(n):
        t = T0 + 48 * H + k * span_h * H / n + rnd.random() * 600
        s = rnd.choice((1, -1))
        rows.append({"id": str(k), "collected_at": iso(t), "published_at": iso(t - 300), "source": "X",
                     "title": f"t{k}", "classified": True, "importance": 4,
                     "direction": "bullish" if s > 0 else "bearish", "rule_tag": "NONE"})
        ev.append((t, s))
    return rows, ev


def test_planted_signal_passes_and_noise_does_not(monkeypatch):
    monkeypatch.setattr(S, "REPS", 800)
    span = 24 * 60
    rows, ev = news(120, span)
    now = T0 + (span + 100) * H
    good = S.study(rows, market(span + 100, ev, effect=0.03), now)
    assert good["result"] == "PASS", good
    assert good["chosen"]["mode"] == "follow"
    flat = S.study(rows, market(span + 100), now)
    assert flat["result"] != "PASS"


def test_clustering_and_stale_rows():
    rows = [{"collected_at": iso(T0 + i * 600), "published_at": iso(T0 + i * 600), "classified": True,
             "importance": 5, "direction": "bearish"} for i in range(5)]  # 5 items within 50 min
    rows.append({"collected_at": iso(T0 + 10 * H), "published_at": iso(T0), "classified": True,
                 "importance": 5, "direction": "bullish"})  # picked up 10 h late -> dropped
    ev = S.events(rows, "D1")
    assert len(ev) == 1 and ev[0][1] == -1
    late = {"collected_at": iso(T0), "labelled_at": iso(T0 + 2 * H), "published_at": iso(T0)}
    assert S.known_at(late) == T0 + 2 * H  # known only when the AI label arrived


def test_entry_is_next_hour_and_gaps_give_none():
    h = S.Hours([(T0, 100, 101), (T0 + H, 101, 102), (T0 + 3 * H, 102, 110)])
    assert h.entry(T0 + 1) == 1  # never the candle already open at t0
    assert h.ret(1, 2) is None   # missing T0+2H candle


def test_lean_unvalidated_is_neutral():
    out = S.lean([], {"result": "FAIL", "why": "x"}, T0)
    assert out["validated"] is False and out["lean"] == "neutral"


def test_lean_passed_follows_recent_event():
    res = {"result": "PASS", "chosen": {"candidate": "D1_4h", "mode": "fade"}}
    rows = [{"collected_at": iso(T0 - H), "published_at": iso(T0 - H), "classified": True, "importance": 4,
             "direction": "bullish", "source": "X", "title": "t"}]
    out = S.lean(rows, res, T0)
    assert out["validated"] and out["lean"] == "bearish" and out["valid_until"] == iso(T0 + 3 * H)
