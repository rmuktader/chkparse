# Domain models and exceptions
from .domain.exceptions import (
    BalanceMismatchError,
    ChkParserError,
    DataIntegrityError,
    UnsupportedFormatError,
)
from .domain.models import AccountSummary, Statement, Transaction, TransactionType

# Parsers
from .parsers.factory import ParserFactory
from .parsers.td_business import TDBusinessCheckingParser


def parse(pdf_path: str) -> Statement:
    """
    Parse a checking account statement PDF (auto-detects bank).
    
    Args:
        pdf_path: Path to the PDF statement file.
    
    Returns:
        Statement: Parsed and validated statement.
    
    Raises:
        UnsupportedFormatError: If bank format is not recognized.
        BalanceMismatchError: If Golden Equation validation fails.
        DataIntegrityError: If required fields are missing or unparseable.
    
    Example:
        >>> from chkparse import parse
        >>> statement = parse("statement.pdf")
        >>> print(statement.account_summary.ending_balance)
    """
    parser = ParserFactory.create_parser(pdf_path)
    return parser.parse(pdf_path)


__all__ = [
    # Main API
    "parse",
    "ParserFactory",
    # Domain models
    "Statement",
    "Transaction",
    "TransactionType",
    "AccountSummary",
    # Exceptions
    "ChkParserError",
    "BalanceMismatchError",
    "DataIntegrityError",
    "UnsupportedFormatError",
    # Parsers (for advanced use)
    "TDBusinessCheckingParser",
]
