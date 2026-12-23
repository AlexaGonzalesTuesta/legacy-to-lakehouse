"""Build and change the legacy fund operations database.

Everything here is synthetic: Larkspur Funds, its funds, issuers and clients are fictional.
Eight bad price rows are planted, the two kinds a pricing team chases:
  * a vendor sends 0 for a thinly traded bond and then stops pricing it (5 securities)
  * a price is keyed with next year's date, so "latest price" keeps picking it (3 securities)
The legacy system values funds with both. The pipeline quarantines them.
"""
from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List

from .build_legacy import BASE_DAY, FIRST, LAST, phone, ts

FUNDS = {
    "LCBX": "Larkspur Core Bond", "LSTX": "Larkspur Short-Term Bond", "LMUX": "Larkspur Municipal Income",
    "LHYX": "Larkspur High Yield", "LLCX": "Larkspur Large Company", "LSCX": "Larkspur Small Company",
    "LEQX": "Larkspur Equity Income", "LBAX": "Larkspur Balanced",
}
MIX = {  # share of holdings by asset class
    "LCBX": {"Corporate bond": .6, "Treasury": .3, "Municipal bond": .1},
    "LSTX": {"Corporate bond": .5, "Treasury": .5}, "LMUX": {"Municipal bond": 1.0},
    "LHYX": {"Corporate bond": 1.0}, "LLCX": {"Equity": 1.0}, "LSCX": {"Equity": 1.0}, "LEQX": {"Equity": 1.0},
    "LBAX": {"Equity": .6, "Corporate bond": .25, "Treasury": .15},
}
CLASSES = {"Equity": 170, "Corporate bond": 120, "Municipal bond": 80, "Treasury": 30}
SECTORS = ["Technology", "Health care", "Financials", "Industrials", "Energy", "Utilities", "Consumer"]
RATINGS = ["AAA", "AA", "A", "BBB", "BB", "B"]
HISTORY_DAYS = 20
PLANTED = {"prices_zero": 5, "prices_future_dated": 3}

SCHEMA = """
CREATE TABLE securities (security_id TEXT PRIMARY KEY, issuer_name TEXT, asset_class TEXT, sector TEXT,
  credit_rating TEXT, status TEXT, updated_at TEXT);
CREATE TABLE prices (security_id TEXT, price_date TEXT, price TEXT, updated_at TEXT, PRIMARY KEY (security_id, price_date));
CREATE TABLE positions (fund_code TEXT, security_id TEXT, quantity TEXT, updated_at TEXT, is_deleted INTEGER DEFAULT 0,
  PRIMARY KEY (fund_code, security_id));
CREATE TABLE trades (trade_id TEXT PRIMARY KEY, fund_code TEXT, security_id TEXT, side TEXT, quantity TEXT, price TEXT,
  status TEXT, trade_date TEXT, settle_date TEXT, updated_at TEXT, is_deleted INTEGER DEFAULT 0);
CREATE TABLE client_accounts (account_id TEXT PRIMARY KEY, fund_code TEXT, client_name TEXT, email TEXT, phone TEXT,
  account_type TEXT, units TEXT, updated_at TEXT, is_deleted INTEGER DEFAULT 0);
CREATE TABLE unpriced (security_id TEXT PRIMARY KEY);
CREATE INDEX ix_px_updated ON prices(updated_at);
CREATE INDEX ix_tr_updated ON trades(updated_at);
"""


def dec(x: float) -> str:
    """Money and quantities are stored as fixed four-decimal text so both systems hash them identically."""
    return f"{x:.4f}"


def business_day(n: int) -> date:
    """n business days after BASE_DAY (a Monday); n may be negative."""
    d, step = BASE_DAY, 1 if n >= 0 else -1
    for _ in range(abs(n)):
        d += timedelta(days=step)
        while d.weekday() > 4:
            d += timedelta(days=step)
    return d


def _client(rng: random.Random, n: int, day: date) -> tuple:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    return (f"AC{n:06d}", rng.choice(sorted(FUNDS)), f"{first} {last}",
            f"{first.lower()}.{last.lower()}{rng.randint(1, 999)}@example.com", phone(rng),
            rng.choice(["Institutional", "Advisor", "Retirement plan", "Individual"]),
            dec(rng.randint(100, 90000)), ts(day, rng), 0)


def build(path: Path, seed: int = 20261104) -> Dict[str, int]:
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)

    securities, by_class = [], {}
    for cls, count in CLASSES.items():
        for i in range(count):
            sid = f"{cls[0]}{i + 1:04d}"
            issuer = "US Treasury" if cls == "Treasury" else (
                f"{rng.choice(LAST)} County" if cls == "Municipal bond" else
                f"{rng.choice(LAST)} {rng.choice(['Systems', 'Holdings', 'Energy', 'Health', 'Industries', 'Brands'])}")
            rating = "Not rated" if cls == "Equity" else "AA" if cls == "Treasury" else rng.choice(RATINGS)
            sector = "Government" if cls in ("Treasury", "Municipal bond") else rng.choice(SECTORS)
            securities.append((sid, issuer, cls, sector, rating, "active",
                               ts(date(2025, 1, 6) + timedelta(days=rng.randint(0, 400)), rng)))
            by_class.setdefault(cls, []).append(sid)
    con.executemany("INSERT INTO securities VALUES (?,?,?,?,?,?,?)", securities)

    # Daily closing prices: a small random walk per security
    days = [business_day(-n) for n in range(HISTORY_DAYS, 0, -1)]
    last_price: Dict[str, float] = {}
    rows = []
    for sid, _, cls, *_ in securities:
        p = rng.uniform(18, 320) if cls == "Equity" else rng.uniform(88, 107)
        vol = .014 if cls == "Equity" else .0025
        for d in days:
            p *= 1 + rng.gauss(0, vol)
            rows.append([sid, d.isoformat(), dec(p), ts(d, rng)])
        last_price[sid] = p

    positions, held = [], set()
    for fund, mix in MIX.items():
        for cls, share in mix.items():
            pool = by_class[cls]
            for sid in rng.sample(pool, min(len(pool), round(70 * share))):
                value = rng.uniform(1.5e6, 14e6)
                positions.append((fund, sid, dec(round(value / last_price[sid])),
                                  ts(days[0] + timedelta(days=rng.randint(0, 20)), rng), 0))
                held.add(sid)
    con.executemany("INSERT INTO positions VALUES (?,?,?,?,?)", positions)

    # Planted price problems, on securities the funds actually hold
    bonds = sorted(s for s in held if s[0] in "CM")
    zero = rng.sample(bonds, PLANTED["prices_zero"])
    future = rng.sample([s for s in sorted(held) if s not in zero], PLANTED["prices_future_dated"])
    for r in rows:
        if r[0] in zero and r[1] == days[-1].isoformat():
            r[2] = dec(0)
    for sid in future:
        wrong = last_price[sid] * rng.uniform(.82, .9)
        rows.append([sid, days[-3].replace(year=2027).isoformat(), dec(wrong), ts(days[-3], rng)])
    con.executemany("INSERT INTO prices VALUES (?,?,?,?)", rows)
    con.executemany("INSERT INTO unpriced VALUES (?)", [(s,) for s in zero])

    trades = []
    for n in range(1, 4001):
        fund, sid, *_ = rng.choice(positions)
        i = rng.randrange(len(days))
        settle = business_day(i - HISTORY_DAYS + 1)
        status = "settled" if settle < BASE_DAY else "pending"
        trades.append((f"T{n:07d}", fund, sid, rng.choice(["BUY", "SELL"]), dec(rng.randint(100, 20000)),
                       dec(last_price[sid] * rng.uniform(.985, 1.015)), status, days[i].isoformat(), settle.isoformat(),
                       ts(days[i], rng), 0))
    con.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?)", trades)
    con.executemany("INSERT INTO client_accounts VALUES (?,?,?,?,?,?,?,?,?)",
                    [_client(rng, n, date(2025, 3, 3) + timedelta(days=rng.randint(0, 500))) for n in range(1, 2001)])
    con.commit()
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("securities", "prices", "positions", "trades", "client_accounts")}
    con.close()
    return counts


def simulate_day(path: Path, day: int, seed: int = 11) -> Dict[str, int]:
    """One business day of activity. Every changed row gets updated_at on that day."""
    rng = random.Random(seed * 1000 + day)
    d = business_day(day - 1)
    con = sqlite3.connect(path)
    changes = {"prices_new": 0, "prices_corrected": 0, "trades_new": 0, "trades_settled": 0, "trades_cancelled": 0,
               "positions_updated": 0, "positions_closed": 0, "accounts_new": 0, "accounts_updated": 0,
               "securities_updated": 0}

    # Closing prices for every security the vendor still covers
    prev = con.execute("SELECT security_id, price FROM prices WHERE price_date = ? AND security_id NOT IN "
                       "(SELECT security_id FROM unpriced) ORDER BY security_id", (business_day(day - 2).isoformat(),)).fetchall()
    for sid, p in prev:
        vol = .014 if sid[0] == "E" else .0025
        con.execute("INSERT INTO prices VALUES (?,?,?,?)", (sid, d.isoformat(), dec(float(p) * (1 + rng.gauss(0, vol))), ts(d, rng)))
        changes["prices_new"] += 1
    for sid, p in rng.sample(prev, 6):  # the vendor restates a few of yesterday's prices
        con.execute("UPDATE prices SET price=?, updated_at=? WHERE security_id=? AND price_date=?",
                    (dec(float(p) * 1.001), ts(d, rng), sid, business_day(day - 2).isoformat()))
        changes["prices_corrected"] += 1

    # Yesterday's trades settle, then today's trades are booked and move the positions
    for (tid,) in con.execute("SELECT trade_id FROM trades WHERE status='pending' AND settle_date <= ? AND is_deleted=0",
                              (d.isoformat(),)).fetchall():
        con.execute("UPDATE trades SET status='settled', updated_at=? WHERE trade_id=?", (ts(d, rng), tid))
        changes["trades_settled"] += 1
    live = con.execute("SELECT fund_code, security_id, quantity FROM positions WHERE is_deleted=0 "
                       "ORDER BY fund_code, security_id").fetchall()
    price = dict(prev)
    n = con.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    new_ids: List[str] = []
    for fund, sid, qty in rng.sample([r for r in live if r[1] in price], 60):
        n += 1
        side = rng.choice(["BUY", "SELL"])
        amount = max(1, round(float(qty) * rng.uniform(.01, .06)))
        con.execute("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,0)",
                    (f"T{n:07d}", fund, sid, side, dec(amount), price[sid], "pending", d.isoformat(),
                     business_day(day).isoformat(), ts(d, rng)))
        con.execute("UPDATE positions SET quantity=?, updated_at=? WHERE fund_code=? AND security_id=?",
                    (dec(float(qty) + (amount if side == "BUY" else -amount)), ts(d, rng), fund, sid))
        new_ids.append(f"T{n:07d}")
        changes["trades_new"] += 1
        changes["positions_updated"] += 1
    for tid in rng.sample(new_ids, 2):  # booked by mistake: cancelled the same day
        con.execute("UPDATE trades SET is_deleted=1, updated_at=? WHERE trade_id=?", (ts(d, rng), tid))
        changes["trades_cancelled"] += 1
    fund, sid, _ = rng.choice([r for r in live if r[1] in price])
    con.execute("UPDATE positions SET is_deleted=1, updated_at=? WHERE fund_code=? AND security_id=?", (ts(d, rng), fund, sid))
    changes["positions_closed"] += 1

    n = con.execute("SELECT COUNT(*) FROM client_accounts").fetchone()[0]
    for i in range(12):
        con.execute("INSERT INTO client_accounts VALUES (?,?,?,?,?,?,?,?,?)", _client(rng, n + i + 1, d))
        changes["accounts_new"] += 1
    for (acct,) in rng.sample(con.execute("SELECT account_id FROM client_accounts WHERE is_deleted=0 ORDER BY account_id").fetchall(), 8):
        con.execute("UPDATE client_accounts SET email='updated.' || email, updated_at=? WHERE account_id=?", (ts(d, rng), acct))
        changes["accounts_updated"] += 1

    # A rating change that silver must keep history for (SCD Type 2)
    if day % 2 == 0:
        sid, rating = rng.choice(con.execute("SELECT security_id, credit_rating FROM securities WHERE asset_class IN "
                                             "('Corporate bond','Municipal bond') ORDER BY security_id").fetchall())
        i = RATINGS.index(rating)
        con.execute("UPDATE securities SET credit_rating=?, updated_at=? WHERE security_id=?",
                    (RATINGS[i + 1] if i < len(RATINGS) - 1 else RATINGS[i - 1], ts(d, rng), sid))
        changes["securities_updated"] += 1
    con.commit()
    con.close()
    return changes


def legacy_fund_values(path: Path) -> Dict[str, float]:
    """What the legacy valuation report shows: quantity times the latest-dated price, bad rows included."""
    con = sqlite3.connect(path)
    rows = con.execute("""
        SELECT p.fund_code, SUM(CAST(p.quantity AS REAL) * CAST(px.price AS REAL))
        FROM positions p
        JOIN prices px ON px.security_id = p.security_id
         AND px.price_date = (SELECT MAX(price_date) FROM prices x WHERE x.security_id = p.security_id)
        WHERE p.is_deleted = 0 GROUP BY p.fund_code""").fetchall()
    con.close()
    return {f: v for f, v in rows}
