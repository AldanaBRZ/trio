"""Claude credit. All money in the book is in billionths of a dollar."""
import contextlib, datetime as dt, os, sqlite3

DOLLAR = 1_000_000_000
MOST, DEFAULT = 100, 90
OUTPUT = 32768
CONTEXT = 1 << 20
EXTRA = 32768  # room for the service's prompts and message formatting
# platform.claude.com/docs/en/about-claude/pricing, 27 December 2026.
# Permanent number, then nanodollars per token: new, 5 min, 1 hour, read, output.
PRICES = {
    "claude-haiku-5-5": (1, 100, 125, 200, 10, 500),
    "claude-sonnet-5-6": (2, 2000, 2500, 4000, 100, 10000),
    "claude-opus-5-6": (3, 4000, 5000, 8000, 200, 20000),
    "claude-fable-5-2": (4, 8000, 10000, 16000, 200, 40000),
    "claude-sonnet-4-6": (5, 3000, 3750, 6000, 300, 15000),
    "claude-opus-4-6": (6, 5000, 6250, 10000, 500, 25000),
    "claude-haiku-4-5-20251001": (7, 1000, 1250, 2000, 100, 5000),
}
TINY = "claude-haiku-5-5"
MODELS = {"opus": "claude-opus-5-6", "sonnet": "claude-sonnet-5-6", "haiku": TINY, "fable": "claude-fable-5-2"}
RESEARCH = ("propose", "critique", "reply", "rescore", "audit")
KINDS = (*RESEARCH, "check-gpt", "test")  # permanent order in the book
LOW = "There is too little Claude credit left for this step."
EXPIRED = "Set the next expiry date when the new Claude credit arrives."


class Refused(ValueError):
    """Only these messages may go to the page or the round."""


def may_use(kind, check, research, exhausted):
    """A check of GPT's repairs must be explicitly identified by the caller."""
    return check if kind == "check-gpt" else research and exhausted and kind in RESEARCH


def price(model, tokens):
    rates = PRICES[model][1:]
    # Haiku 5.5 charges the higher rate for the entire call, including output.
    return sum(a * b for a, b in zip(rates, tokens, strict=True)) * (
        5 if model == TINY and sum(tokens[:4]) > 100_000 else 1)


def worst(model, output, tiny=False, *, text_bytes=None):
    """Charge every possible input token as a one-hour write. Only text has a byte bound."""
    size = CONTEXT if text_bytes is None else min(CONTEXT, text_bytes + EXTRA)
    # The fixed test has one short line and no tools, files, system prompt or history.
    return price(model, (0, 0, 4096 if tiny else size, 0, output))


def tokens(usage):
    """The counters are disjoint. Never guess a missing cache lifetime."""
    writes = usage.get("cache_creation") or {}
    five, hour = writes.get("ephemeral_5m_input_tokens", 0), writes.get("ephemeral_1h_input_tokens", 0)
    counts = (usage["input_tokens"], five, hour, usage.get("cache_read_input_tokens", 0), usage["output_tokens"])
    if (any(type(n) is not int or n < 0 for n in counts) or
            usage.get("cache_creation_input_tokens", five + hour) != five + hour or
            usage.get("speed") not in (None, "standard") or usage.get("inference_geo") not in (None, "global") or
            any((usage.get("server_tool_use") or {}).values())):
        raise ValueError
    return counts


def today():
    return dt.date.today().toordinal()


class Book:
    """One row per step. A crash leaves every unfinished request charged at its ceiling."""
    def __init__(self, path):
        self.path = path

    @contextlib.contextmanager
    def open(self):
        with contextlib.closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS settings (expiry INTEGER, cap INTEGER, checks INTEGER, research INTEGER)")
            db.execute("""CREATE TABLE IF NOT EXISTS steps (month INTEGER, kind INTEGER, model INTEGER,
                       estimate INTEGER, owner INTEGER, cost INTEGER DEFAULT 0, pending INTEGER DEFAULT 0,
                       fresh INTEGER DEFAULT 0, five INTEGER DEFAULT 0, hour INTEGER DEFAULT 0,
                       hits INTEGER DEFAULT 0, output INTEGER DEFAULT 0)""")
            row = db.execute("SELECT * FROM settings").fetchone()
            if not row:
                db.execute("INSERT INTO settings VALUES (0, ?, 0, 0)", (DEFAULT * DOLLAR,))
            yield db

    def totals(self, db, month):
        # A dead page no longer needs its step estimates. Its debits stay.
        for pid, in db.execute("SELECT DISTINCT owner FROM steps WHERE owner != 0").fetchall():
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                db.execute("UPDATE steps SET owner=0 WHERE owner=?", (pid,))
        return db.execute("""SELECT coalesce(sum(cost),0),
                          coalesce(sum(CASE WHEN owner THEN max(estimate-cost,0) ELSE 0 END),0)
                          FROM steps WHERE month=?""", (month,)).fetchone()

    def state(self):
        with self.open() as db:
            month, cap, check, research = db.execute("SELECT * FROM settings").fetchone()
            spent, held = self.totals(db, month)
            by = {KINDS[k]: n / DOLLAR for k, n in db.execute(
                "SELECT kind,sum(cost) FROM steps WHERE month=? GROUP BY kind HAVING sum(cost)>0", (month,))}
            return {"expires": dt.date.fromordinal(month).isoformat() if month else "", "expired": month <= today(),
                    "limit": cap / DOLLAR, "max": MOST, "check": bool(check), "research": bool(research),
                    "used": spent / DOLLAR, "held": held / DOLLAR, "left": max(0, cap - spent - held) / DOLLAR, "by": by}

    def change(self, q):
        try:
            month = dt.date.fromisoformat(q["expires"]).toordinal()
        except (ValueError, KeyError, TypeError):
            raise Refused("Enter the day your credit expires.") from None
        limit = q.get("limit", DEFAULT)
        if type(limit) not in (int, float) or not 0.01 <= limit <= MOST or round(limit, 2) != limit:
            raise Refused(f"Choose a limit from $0.01 to ${MOST}, no more than your credit.")
        if month <= today():
            raise Refused(EXPIRED)
        cap = round(limit * 100) * (DOLLAR // 100)
        with self.open() as db:
            old, = db.execute("SELECT expiry FROM settings").fetchone()
            spent, held = self.totals(db, old)
            if old > today() and (spent or held) and month != old:
                raise Refused("Keep this expiry date until the current credit ends.")
            if month == old and cap < spent + held:
                raise Refused("That is less than Trio has used or set aside.")
            db.execute("UPDATE settings SET expiry=?, cap=?, checks=?, research=?",
                       (month, cap, q.get("check") is True, q.get("research") is True))

    def begin(self, kind, model, probe=False):
        if model not in PRICES:
            raise Refused("Trio has no price for this Claude model.")
        with self.open() as db:
            month, cap, check, research = db.execute("SELECT * FROM settings").fetchone()
            if month <= today():
                raise Refused(EXPIRED)
            if kind != "test" and not may_use(kind, check, research, True):
                raise Refused("Claude credit is off for this step.")
            k = KINDS.index(kind)
            high, = db.execute("SELECT max(cost) FROM steps WHERE kind=? AND owner=0 AND pending=0", (k,)).fetchone()
            # A quarter above the most expensive finished step of this kind. Each
            # request must still fit at its own ceiling, even in a cheap step.
            estimate = (high * 5 // 4) if high else 3 * DOLLAR
            if kind == "test":
                estimate = worst(model, 50, True)
            if sum(self.totals(db, month)) + estimate > cap:
                raise Refused(LOW)
            if not probe:
                return db.execute("INSERT INTO steps(month,kind,model,estimate,owner) VALUES(?,?,?,?,?)",
                                  (month, k, PRICES[model][0], estimate, os.getpid())).lastrowid

    def debit(self, step, amount):
        """Use this step's own set-aside first. Never borrow another step's."""
        with self.open() as db:
            month, cap, check, research = db.execute("SELECT * FROM settings").fetchone()
            row = db.execute("SELECT month,kind,estimate,cost FROM steps WHERE rowid=? AND owner=? AND pending=0",
                             (step, os.getpid())).fetchone()
            if not row or month != row[0] or month <= today():
                raise Refused(EXPIRED)
            kind = KINDS[row[1]]
            if kind != "test" and not may_use(kind, check, research, True):
                raise Refused("Claude credit is off for this step.")
            if sum(self.totals(db, month)) - max(0, row[2] - row[3]) + amount > cap:
                raise Refused(LOW)
            db.execute("UPDATE steps SET cost=cost+?,pending=? WHERE rowid=?", (amount, amount, step))

    def settle(self, step, model, counts):
        amount = price(model, counts)
        with self.open() as db:
            if not db.execute("""UPDATE steps SET cost=cost-pending+?, pending=0, fresh=fresh+?, five=five+?,
                              hour=hour+?, hits=hits+?, output=output+? WHERE rowid=? AND model=? AND pending>0 AND pending>=?""",
                              (amount, *counts, step, PRICES[model][0], amount)).rowcount:
                raise ValueError
        return amount

    def end(self, step):
        with self.open() as db:
            db.execute("UPDATE steps SET owner=0 WHERE rowid=?", (step,))

    def counts(self, step):
        with self.open() as db:
            return db.execute("SELECT fresh,five,hour,hits,output FROM steps WHERE rowid=?", (step,)).fetchone()
