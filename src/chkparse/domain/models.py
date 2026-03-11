from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import List


class TransactionType(str, Enum):
    DEPOSIT             = "DEPOSIT"
    ELECTRONIC_DEPOSIT  = "ELECTRONIC_DEPOSIT"
    OTHER_CREDIT        = "OTHER_CREDIT"
    CHECK               = "CHECK"
    ELECTRONIC_PAYMENT  = "ELECTRONIC_PAYMENT"
    OTHER_WITHDRAWAL    = "OTHER_WITHDRAWAL"


@dataclass(frozen=True)
class Transaction:
    posting_date: date
    description: str
    amount: Decimal          # always positive; sign implied by transaction_type
    transaction_type: TransactionType
    serial_number: str | None = None  # checks only


@dataclass(frozen=True)
class AccountSummary:
    beginning_balance:   Decimal
    deposits:            Decimal = Decimal("0")
    electronic_deposits: Decimal = Decimal("0")
    other_credits:       Decimal = Decimal("0")
    checks_paid:         Decimal = Decimal("0")
    electronic_payments: Decimal = Decimal("0")
    other_withdrawals:   Decimal = Decimal("0")
    service_charges:     Decimal = Decimal("0")
    ending_balance:      Decimal = Decimal("0")


@dataclass
class Statement:
    entity_name:            str
    account_number:         str
    account_suffix:         str
    statement_period_start: date
    statement_period_end:   date
    account_summary:        AccountSummary
    transactions:           List[Transaction] = field(default_factory=list)
