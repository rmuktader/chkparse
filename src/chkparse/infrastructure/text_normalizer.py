import re
from datetime import date
from decimal import Decimal, InvalidOperation

from ..domain.exceptions import DataIntegrityError


def parse_amount(raw: str) -> Decimal:
    """Parse currency string to Decimal, removing commas."""
    cleaned = raw.replace(",", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        raise DataIntegrityError(f"Cannot parse amount: {raw!r}")


def parse_posting_date(raw: str, year: int, period_end_month: int) -> date:
    """
    Parse MM/DD with year-boundary inference.
    
    If period ends in Jan and transaction month is Dec, it's prior year.
    """
    month, day = int(raw[:2]), int(raw[3:])
    txn_year = year - 1 if (period_end_month == 1 and month == 12) else year
    return date(txn_year, month, day)
