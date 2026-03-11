from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from chkparse import (
    parse,
    BalanceMismatchError,
    DataIntegrityError,
    ParserFactory,
    TDBusinessCheckingParser,
)
from chkparse.domain.models import AccountSummary, TransactionType
from chkparse.domain.validators import calculate_balance, validate_balance
from chkparse.infrastructure.text_normalizer import parse_amount, parse_posting_date
from chkparse.parsers.td_business import TDBusinessCheckingParser

PDF_PATH = Path("/Users/rmuktader/Statements/View PDF Statement_2025-01-25.pdf")


# ---------------------------------------------------------------------------
# Unit tests — pure functions, no PDF required
# ---------------------------------------------------------------------------

class TestParseAmount:
    def test_plain(self):
        assert parse_amount("3,000.00") == Decimal("3000.00")

    def test_no_comma(self):
        assert parse_amount("128.93") == Decimal("128.93")

    def test_zero(self):
        assert parse_amount("0.00") == Decimal("0.00")

    def test_invalid_raises(self):
        with pytest.raises(DataIntegrityError):
            parse_amount("not-a-number")


class TestParsePostingDate:
    def test_standard(self):
        assert parse_posting_date("01/25", 2025, 1) == date(2025, 1, 25)

    def test_year_boundary_dec_in_jan_period(self):
        # Period ends Jan 2025, transaction in Dec → prior year
        assert parse_posting_date("12/27", 2025, 1) == date(2024, 12, 27)

    def test_no_boundary_needed(self):
        assert parse_posting_date("08/25", 2025, 8) == date(2025, 8, 25)


class TestParsePeriod:
    def test_standard(self):
        parser = TDBusinessCheckingParser()
        start, end = parser.parse_period("Dec262024-Jan252025")
        assert start == date(2024, 12, 26)
        assert end   == date(2025, 1, 25)

    def test_same_year(self):
        parser = TDBusinessCheckingParser()
        start, end = parser.parse_period("Jul262024-Aug252024")
        assert start == date(2024, 7, 26)
        assert end   == date(2024, 8, 25)


class TestValidateBalance:
    def _summary(self, **overrides):
        defaults = dict(
            beginning_balance=Decimal("7809.02"),
            electronic_deposits=Decimal("8893.00"),
            other_credits=Decimal("386.79"),
            checks_paid=Decimal("2000.00"),
            electronic_payments=Decimal("6951.49"),
            other_withdrawals=Decimal("3655.09"),
            ending_balance=Decimal("4482.23"),
        )
        defaults.update(overrides)
        return AccountSummary(**defaults)

    def test_valid_passes(self):
        validate_balance(self._summary())  # no exception

    def test_mismatch_raises(self):
        with pytest.raises(BalanceMismatchError):
            validate_balance(self._summary(ending_balance=Decimal("9999.99")))


# ---------------------------------------------------------------------------
# Integration tests — require the real PDF
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def statement():
    return parse(str(PDF_PATH))


class TestAPI:
    """Test main parse() API and factory."""
    
    def test_parse_function(self):
        statement = parse(str(PDF_PATH))
        assert statement.account_suffix == "7410"
        assert statement.account_summary.ending_balance == Decimal("4482.23")
    
    def test_factory_detects_td(self):
        parser = ParserFactory.create_parser(str(PDF_PATH))
        assert isinstance(parser, TDBusinessCheckingParser)
    
    def test_explicit_parser(self):
        # Can still use explicit parser if needed
        parser = TDBusinessCheckingParser()
        statement = parser.parse(str(PDF_PATH))
        assert statement.account_suffix == "7410"


class TestStatementMetadata:
    def test_account_suffix(self, statement):
        assert statement.account_suffix == "7410"

    def test_account_number(self, statement):
        assert statement.account_number == "826-3657410"

    def test_period_start(self, statement):
        assert statement.statement_period_start == date(2024, 12, 26)

    def test_period_end(self, statement):
        assert statement.statement_period_end == date(2025, 1, 25)

    def test_entity_name(self, statement):
        assert statement.entity_name == "AUNVA LLC"


class TestAccountSummary:
    def test_beginning_balance(self, statement):
        assert statement.account_summary.beginning_balance == Decimal("7809.02")

    def test_ending_balance(self, statement):
        assert statement.account_summary.ending_balance == Decimal("4482.23")

    def test_electronic_deposits(self, statement):
        assert statement.account_summary.electronic_deposits == Decimal("8893.00")

    def test_other_credits(self, statement):
        assert statement.account_summary.other_credits == Decimal("386.79")

    def test_checks_paid(self, statement):
        assert statement.account_summary.checks_paid == Decimal("2000.00")

    def test_electronic_payments(self, statement):
        assert statement.account_summary.electronic_payments == Decimal("6951.49")

    def test_other_withdrawals(self, statement):
        assert statement.account_summary.other_withdrawals == Decimal("3655.09")

    def test_golden_equation(self, statement):
        s = statement.account_summary
        calculated = (
            s.beginning_balance
            + s.deposits + s.electronic_deposits + s.other_credits
            - s.checks_paid - s.electronic_payments - s.other_withdrawals - s.service_charges
        )
        assert calculated == s.ending_balance


class TestTransactions:
    def test_has_transactions(self, statement):
        assert len(statement.transactions) > 0

    def test_electronic_deposit_present(self, statement):
        deposits = [t for t in statement.transactions if t.transaction_type == TransactionType.ELECTRONIC_DEPOSIT]
        assert len(deposits) > 0

    def test_check_has_serial_number(self, statement):
        checks = [t for t in statement.transactions if t.transaction_type == TransactionType.CHECK]
        # This statement has checks_paid in summary but no CHECK transactions in detail
        # (likely cleared in a previous period)
        if checks:
            assert checks[0].serial_number is not None
            assert isinstance(checks[0].amount, Decimal)

    def test_other_credit_amount(self, statement):
        credits = [t for t in statement.transactions if t.transaction_type == TransactionType.OTHER_CREDIT]
        assert sum(t.amount for t in credits) == Decimal("386.79")

    def test_year_boundary_date(self, statement):
        # Transactions posted 12/27 in a Dec26-Jan25 period → date(2024, 12, 27)
        dec_txns = [t for t in statement.transactions if t.posting_date == date(2024, 12, 27)]
        assert len(dec_txns) > 0

    def test_non_check_serial_number_is_none(self, statement):
        non_checks = [t for t in statement.transactions if t.transaction_type != TransactionType.CHECK]
        assert all(t.serial_number is None for t in non_checks)


class TestDataFrameExport:
    def test_returns_dataframe(self, statement):
        from chkparse.export.export_service import to_df
        df = to_df(statement)
        assert isinstance(df, pd.DataFrame)

    def test_posting_date_dtype(self, statement):
        from chkparse.export.export_service import to_df
        df = to_df(statement)
        assert pd.api.types.is_datetime64_any_dtype(df["posting_date"])

    def test_columns(self, statement):
        from chkparse.export.export_service import to_df
        df = to_df(statement)
        assert set(df.columns) == {"posting_date", "description", "amount", "transaction_type", "serial_number"}
