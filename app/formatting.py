"""Dates and Indian-style money formatting."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
MSME_DEADLINE_DAYS = 45


def today() -> date:
    """Business date in India, where Kaveri Motors operates."""
    return datetime.now(IST).date()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def iso_days_ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()


def parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def pretty_date(d: date | str | None) -> str | None:
    """30 Nov 2026"""
    if d is None:
        return None
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    return f"{d.day} {d:%b %Y}"


def next_weekday(d: date) -> date:
    """The next Monday-to-Friday date strictly after d."""
    n = d + timedelta(days=1)
    while n.weekday() >= 5:
        n += timedelta(days=1)
    return n


def next_friday(d: date) -> date:
    """The next Friday strictly after d."""
    ahead = (4 - d.weekday()) % 7 or 7
    return d + timedelta(days=ahead)


def inr(amount: int) -> str:
    """₹4,20,000 (Indian digit grouping)."""
    n = int(amount)
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    return ("-" if n < 0 else "") + "₹" + s


_ONES = [
    "", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _below_100(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")


def _below_1000(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(_ONES[n // 100] + " hundred")
    if n % 100:
        parts.append(_below_100(n % 100))
    return " ".join(parts)


def rupees_in_words(amount: int) -> str:
    """four lakh twenty thousand rupees"""
    n = int(amount)
    if n == 0:
        return "zero rupees"
    crore, rest = divmod(n, 10_000_000)
    lakh, rest = divmod(rest, 100_000)
    thousand, rest = divmod(rest, 1000)
    parts = []
    if crore:
        parts.append(_below_1000(crore) + " crore")
    if lakh:
        parts.append(_below_100(lakh) + " lakh")
    if thousand:
        parts.append(_below_100(thousand) + " thousand")
    if rest:
        parts.append(_below_1000(rest))
    return " ".join(parts) + (" rupee" if n == 1 else " rupees")
