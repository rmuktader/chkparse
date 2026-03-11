import re
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from itertools import groupby
from typing import List

import pdfplumber

from .exceptions import BalanceMismatchError, DataIntegrityError, UnsupportedFormatError
from .models import AccountSummary, Statement, Transaction, TransactionType

# ---------------------------------------------------------------------------
# Column x-coordinate anchors (from PDF word extraction analysis)
# Posting Date:  x0 ≈ 64.8   → (55,  110)
# Description:   x0 ≈ 145.4  → (130, 520)
# Amount:        x0 ≈ 530+   → (520, 590)
# Serial No:     x0 ≈ 136.8  → (125, 200)  (checks section only)
# ---------------------------------------------------------------------------
_COL_DATE   = (55,  110)
_COL_DESC   = (130, 520)
_COL_AMOUNT = (520, 590)
_COL_SERIAL = (125, 200)

_RE_POSTING_DATE = re.compile(r"^\d{2}/\d{2}$")
_RE_AMOUNT       = re.compile(r"^[\d,]+\.\d{2}$")

# Account Summary label → AccountSummary field
_SUMMARY_LABELS = {
    "BeginningBalance":   "beginning_balance",
    "Deposits":           "deposits",
    "ElectronicDeposits": "electronic_deposits",
    "OtherCredits":       "other_credits",
    "ChecksPaid":         "checks_paid",
    "ElectronicPayments": "electronic_payments",
    "OtherWithdrawals":   "other_withdrawals",
    "ServiceCharges":     "service_charges",
    "EndingBalance":      "ending_balance",
}

# Section header text → TransactionType
_SECTION_HEADERS = {
    "Deposits":           TransactionType.DEPOSIT,
    "ElectronicDeposits": TransactionType.ELECTRONIC_DEPOSIT,
    "OtherCredits":       TransactionType.OTHER_CREDIT,
    "ChecksPaid":         TransactionType.CHECK,
    "ElectronicPayments": TransactionType.ELECTRONIC_PAYMENT,
    "OtherWithdrawals":   TransactionType.OTHER_WITHDRAWAL,
}

_CHK_FINGERPRINTS = {"STATEMENTOFACCOUNT", "ACCOUNTSUMMARY", "BeginningBalance"}


def _words_by_row(page) -> list[list[dict]]:
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    rows = []
    for _, grp in groupby(
        sorted(words, key=lambda w: round(w["top"])),
        key=lambda w: round(w["top"])
    ):
        rows.append(sorted(grp, key=lambda w: w["x0"]))
    return rows


def _in_col(word: dict, col: tuple) -> bool:
    return col[0] <= word["x0"] <= col[1]


def _parse_amount(raw: str) -> Decimal:
    cleaned = raw.replace(",", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        raise DataIntegrityError(f"Cannot parse amount: {raw!r}")


def _parse_posting_date(raw: str, year: int, period_end_month: int) -> date:
    """Parse MM/DD with year-boundary inference."""
    month, day = int(raw[:2]), int(raw[3:])
    # If period ends in Jan and transaction month is Dec, it's prior year
    txn_year = year - 1 if (period_end_month == 1 and month == 12) else year
    return date(txn_year, month, day)


def _parse_period(raw: str) -> tuple[date, date]:
    """Parse 'Dec262024-Jan252025' → (date, date)."""
    m = re.match(r"(\w{3})(\d{1,2})(\d{4})-(\w{3})(\d{1,2})(\d{4})", raw)
    if not m:
        raise DataIntegrityError(f"Cannot parse statement period: {raw!r}")
    start = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date()
    end   = datetime.strptime(f"{m.group(4)} {m.group(5)} {m.group(6)}", "%b %d %Y").date()
    return start, end


def _extract_header(all_rows: list[list[dict]]) -> dict:
    result = {}
    for row in all_rows:
        joined = "".join(w["text"] for w in row)
        if not result.get("entity") and "AUNVALLC" in joined:
            result["entity"] = "AUNVA LLC"
        if not result.get("account") and "PrimaryAccount#:" in joined:
            m = re.search(r"(\d{3}-\d{7})", joined)
            if m:
                result["account"] = m.group(1)
                result["suffix"]  = m.group(1).replace("-", "")[-4:]
        if not result.get("period") and "StatementPeriod:" in joined:
            m = re.search(r"(\w{3}\d+\d{4}-\w{3}\d+\d{4})", joined)
            if m:
                result["period"] = m.group(1)
        if all(k in result for k in ("entity", "account", "period")):
            break
    return result


def _extract_account_summary(all_rows: list[list[dict]]) -> AccountSummary:
    values: dict[str, Decimal] = {}
    in_summary = False

    for row in all_rows:
        joined = "".join(w["text"] for w in row)

        if "ACCOUNTSUMMARY" in joined:
            in_summary = True
            continue

        if not in_summary:
            continue

        # Stop at next major section
        if "DAILYACCOUNTACTIVITY" in joined or "DAILYBALANCESUMMARY" in joined:
            break

        for label, field_name in _SUMMARY_LABELS.items():
            if field_name in values:
                continue
            if not any(w["text"] == label for w in row):
                continue
            # Find the label word's x0 to anchor the search
            label_word = next((w for w in row if w["text"] == label), None)
            if label_word is None:
                continue
            label_x = label_word["x0"]
            # Amount must be right of label but in the same left column (x0 < 370)
            amt_words = [
                w for w in row
                if _RE_AMOUNT.match(w["text"])
                and w["x0"] > label_x
                and w["x0"] < 370
            ]
            if not amt_words:
                continue
            best = min(amt_words, key=lambda w: w["x0"])
            values[field_name] = _parse_amount(best["text"])

    if "beginning_balance" not in values or "ending_balance" not in values:
        raise DataIntegrityError("Missing required balance fields in AccountSummary")

    return AccountSummary(**values)


def _extract_transactions(
    pages, period_end: date
) -> List[Transaction]:
    transactions: List[Transaction] = []
    current_section: TransactionType | None = None
    in_activity = False

    for page in pages:
        rows = _words_by_row(page)
        for row in rows:
            joined = "".join(w["text"] for w in row)

            if "DAILYACCOUNTACTIVITY" in joined:
                in_activity = True
                continue

            if "DAILYBALANCESUMMARY" in joined or "Call1-800-747-7000" in joined:
                in_activity = False
                current_section = None
                continue

            if not in_activity:
                continue

            # Detect section header
            for header_text, txn_type in _SECTION_HEADERS.items():
                if joined.startswith(header_text) and "POSTINGDATE" not in joined:
                    current_section = txn_type
                    break

            if current_section is None:
                continue

            # Skip column header rows and subtotal rows
            if "POSTINGDATE" in joined or "Subtotal:" in joined:
                continue

            # Skip check section metadata rows
            if "No.Checks:" in joined or "Indicates" in joined or "SERIALNO." in joined:
                continue

            date_words = [w for w in row if _in_col(w, _COL_DATE) and _RE_POSTING_DATE.match(w["text"])]

            if not date_words:
                # Continuation line — must start at indent x0 ≈ 154 (not page boilerplate)
                desc_words = [w for w in row if _in_col(w, _COL_DESC)]
                if desc_words and transactions and desc_words[0]["x0"] > 140:
                    extra = " ".join(w["text"] for w in desc_words)
                    last = transactions[-1]
                    transactions[-1] = Transaction(
                        posting_date=last.posting_date,
                        description=f"{last.description} {extra}",
                        amount=last.amount,
                        transaction_type=last.transaction_type,
                        serial_number=last.serial_number,
                    )
                continue

            amt_words  = [w for w in row if _in_col(w, _COL_AMOUNT) and _RE_AMOUNT.match(w["text"])]
            desc_words = [w for w in row if _in_col(w, _COL_DESC)]

            if current_section == TransactionType.CHECK:
                # Check rows: DATE  SERIAL  AMOUNT  (two-column layout possible)
                serial_words = [w for w in row if _in_col(w, _COL_SERIAL) and w["text"].isdigit()]
                if not (serial_words and amt_words):
                    continue
                transactions.append(Transaction(
                    posting_date=_parse_posting_date(
                        date_words[0]["text"], period_end.year, period_end.month
                    ),
                    description=f"Check #{serial_words[0]['text']}",
                    amount=_parse_amount(amt_words[0]["text"]),
                    transaction_type=TransactionType.CHECK,
                    serial_number=serial_words[0]["text"],
                ))
            else:
                if not (desc_words and amt_words):
                    continue
                transactions.append(Transaction(
                    posting_date=_parse_posting_date(
                        date_words[0]["text"], period_end.year, period_end.month
                    ),
                    description=" ".join(w["text"] for w in desc_words),
                    amount=_parse_amount(amt_words[0]["text"]),
                    transaction_type=current_section,
                ))

    return transactions


def _calculate_balance(summary: AccountSummary) -> Decimal:
    return (
        summary.beginning_balance
        + summary.deposits
        + summary.electronic_deposits
        + summary.other_credits
        - summary.checks_paid
        - summary.electronic_payments
        - summary.other_withdrawals
        - summary.service_charges
    )


def _validate_balance(summary: AccountSummary) -> None:
    calculated = _calculate_balance(summary)
    if calculated != summary.ending_balance:
        raise BalanceMismatchError(
            f"Balance mismatch: calculated={calculated}, stated={summary.ending_balance}"
        )


_CHK_FINGERPRINTS = {"STATEMENTOFACCOUNT", "ACCOUNTSUMMARY", "BeginningBalance"}


def _assert_checking_statement(all_rows: list[list[dict]], pdf_path: str) -> None:
    all_text = "".join(w["text"] for row in all_rows for w in row)
    missing = [f for f in _CHK_FINGERPRINTS if f not in all_text]
    if missing:
        raise UnsupportedFormatError(
            f"{pdf_path!r} is not a TD Business checking statement. "
            f"Missing expected markers: {missing}"
        )


class TDCheckingParser:
    def _extract(self, pdf_path: str) -> Statement:
        with pdfplumber.open(pdf_path) as pdf:
            page1_rows = _words_by_row(pdf.pages[0])
            _assert_checking_statement(page1_rows, pdf_path)

            header  = _extract_header(page1_rows)
            summary = _extract_account_summary(page1_rows)

            period_start, period_end = _parse_period(header["period"])
            all_pages_rows = [_words_by_row(p) for p in pdf.pages]
            transactions = _extract_transactions(pdf.pages, period_end)

        return Statement(
            entity_name=header.get("entity", ""),
            account_number=header.get("account", ""),
            account_suffix=header.get("suffix", ""),
            statement_period_start=period_start,
            statement_period_end=period_end,
            account_summary=summary,
            transactions=transactions,
        )

    def parse(self, pdf_path: str) -> Statement:
        stmt = self._extract(pdf_path)
        _validate_balance(stmt.account_summary)
        return stmt

    def parse_unvalidated(self, pdf_path: str) -> Statement:
        """Parse without raising on balance mismatch. Use for diagnostics only."""
        return self._extract(pdf_path)
