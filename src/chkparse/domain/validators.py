from decimal import Decimal

from .exceptions import BalanceMismatchError
from .models import AccountSummary


def calculate_balance(summary: AccountSummary) -> Decimal:
    """Calculate ending balance from account summary components."""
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


def validate_balance(summary: AccountSummary) -> None:
    """Validate the Golden Equation: Beginning + Credits - Debits = Ending."""
    calculated = calculate_balance(summary)
    if calculated != summary.ending_balance:
        raise BalanceMismatchError(
            f"Balance mismatch: calculated={calculated}, stated={summary.ending_balance}"
        )
