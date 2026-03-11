import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Tuple

import pdfplumber

from ..domain.exceptions import UnsupportedFormatError
from ..domain.models import AccountSummary, Statement, Transaction, TransactionType
from ..domain.validators import validate_balance
from ..infrastructure.pdf_extractor import in_column, words_by_row
from ..infrastructure.text_normalizer import parse_amount, parse_posting_date


@dataclass
class BankConfig:
    """Bank-specific parsing configuration."""
    # Column x-coordinate ranges
    col_date: Tuple[int, int]
    col_desc: Tuple[int, int]
    col_amount: Tuple[int, int]
    col_serial: Tuple[int, int] | None = None
    
    # Regex patterns
    date_pattern: str = r"^\d{2}/\d{2}$"
    amount_pattern: str = r"^[\d,]+\.\d{2}$"
    
    # Label mappings (PDF text → AccountSummary field)
    summary_labels: Dict[str, str] = None
    
    # Section headers (PDF text → TransactionType)
    section_headers: Dict[str, TransactionType] = None
    
    # Fingerprints for format detection
    fingerprints: set[str] = None
    
    def __post_init__(self):
        if self.summary_labels is None:
            self.summary_labels = {}
        if self.section_headers is None:
            self.section_headers = {}
        if self.fingerprints is None:
            self.fingerprints = set()


class StatementParser(ABC):
    """Abstract base class for all bank statement parsers."""
    
    @abstractmethod
    def get_config(self) -> BankConfig:
        """Return bank-specific configuration."""
        pass
    
    @abstractmethod
    def extract_header(self, rows: list[list[dict]]) -> dict:
        """Extract statement metadata (bank-specific layout)."""
        pass
    
    @abstractmethod
    def parse_period(self, raw: str) -> tuple[date, date]:
        """Parse statement period (bank-specific format)."""
        pass
    
    def assert_format(self, rows: list[list[dict]], pdf_path: str) -> None:
        """Validate PDF matches expected bank format."""
        config = self.get_config()
        all_text = "".join(w["text"] for row in rows for w in row)
        missing = [f for f in config.fingerprints if f not in all_text]
        if missing:
            raise UnsupportedFormatError(
                f"{pdf_path!r} is not a {self.__class__.__name__} statement. "
                f"Missing expected markers: {missing}"
            )
    
    def extract_account_summary(self, rows: list[list[dict]]) -> AccountSummary:
        """Extract account summary using bank-specific labels."""
        config = self.get_config()
        values: dict[str, any] = {}
        in_summary = False
        
        re_amount = re.compile(config.amount_pattern)
        
        for row in rows:
            joined = "".join(w["text"] for w in row)
            
            if "ACCOUNTSUMMARY" in joined:
                in_summary = True
                continue
            
            if not in_summary:
                continue
            
            # Stop at next major section
            if "DAILYACCOUNTACTIVITY" in joined or "DAILYBALANCESUMMARY" in joined:
                break
            
            for label, field_name in config.summary_labels.items():
                if field_name in values:
                    continue
                if not any(w["text"] == label for w in row):
                    continue
                
                label_word = next((w for w in row if w["text"] == label), None)
                if label_word is None:
                    continue
                
                label_x = label_word["x0"]
                # Amount must be right of label but in the same left column (x0 < 370)
                amt_words = [
                    w for w in row
                    if re_amount.match(w["text"])
                    and w["x0"] > label_x
                    and w["x0"] < 370
                ]
                if not amt_words:
                    continue
                
                best = min(amt_words, key=lambda w: w["x0"])
                values[field_name] = parse_amount(best["text"])
        
        if "beginning_balance" not in values or "ending_balance" not in values:
            from ..domain.exceptions import DataIntegrityError
            raise DataIntegrityError("Missing required balance fields in AccountSummary")
        
        return AccountSummary(**values)
    
    def extract_transactions(self, pages, period_end: date) -> List[Transaction]:
        """Extract transactions using bank-specific configuration."""
        config = self.get_config()
        transactions: List[Transaction] = []
        current_section: TransactionType | None = None
        in_activity = False
        
        re_date = re.compile(config.date_pattern)
        re_amount = re.compile(config.amount_pattern)
        
        for page in pages:
            rows = words_by_row(page)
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
                for header_text, txn_type in config.section_headers.items():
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
                
                date_words = [w for w in row if in_column(w, config.col_date) and re_date.match(w["text"])]
                
                if not date_words:
                    # Continuation line
                    desc_words = [w for w in row if in_column(w, config.col_desc)]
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
                
                amt_words = [w for w in row if in_column(w, config.col_amount) and re_amount.match(w["text"])]
                desc_words = [w for w in row if in_column(w, config.col_desc)]
                
                if current_section == TransactionType.CHECK and config.col_serial:
                    # Check rows: DATE  SERIAL  AMOUNT
                    serial_words = [w for w in row if in_column(w, config.col_serial) and w["text"].isdigit()]
                    if not (serial_words and amt_words):
                        continue
                    transactions.append(Transaction(
                        posting_date=parse_posting_date(
                            date_words[0]["text"], period_end.year, period_end.month
                        ),
                        description=f"Check #{serial_words[0]['text']}",
                        amount=parse_amount(amt_words[0]["text"]),
                        transaction_type=TransactionType.CHECK,
                        serial_number=serial_words[0]["text"],
                    ))
                else:
                    if not (desc_words and amt_words):
                        continue
                    transactions.append(Transaction(
                        posting_date=parse_posting_date(
                            date_words[0]["text"], period_end.year, period_end.month
                        ),
                        description=" ".join(w["text"] for w in desc_words),
                        amount=parse_amount(amt_words[0]["text"]),
                        transaction_type=current_section,
                    ))
        
        return transactions
    
    def parse(self, pdf_path: str) -> Statement:
        """
        Template method - same flow for all banks.
        
        Subclasses override get_config(), extract_header(), and parse_period().
        """
        with pdfplumber.open(pdf_path) as pdf:
            page1_rows = words_by_row(pdf.pages[0])
            self.assert_format(page1_rows, pdf_path)
            
            header = self.extract_header(page1_rows)
            summary = self.extract_account_summary(page1_rows)
            period_start, period_end = self.parse_period(header["period"])
            transactions = self.extract_transactions(pdf.pages, period_end)
        
        stmt = Statement(
            entity_name=header.get("entity", ""),
            account_number=header.get("account", ""),
            account_suffix=header.get("suffix", ""),
            statement_period_start=period_start,
            statement_period_end=period_end,
            account_summary=summary,
            transactions=transactions,
        )
        
        validate_balance(stmt.account_summary)
        return stmt
    
    def parse_unvalidated(self, pdf_path: str) -> Statement:
        """Parse without raising on balance mismatch. Use for diagnostics only."""
        with pdfplumber.open(pdf_path) as pdf:
            page1_rows = words_by_row(pdf.pages[0])
            self.assert_format(page1_rows, pdf_path)
            
            header = self.extract_header(page1_rows)
            summary = self.extract_account_summary(page1_rows)
            period_start, period_end = self.parse_period(header["period"])
            transactions = self.extract_transactions(pdf.pages, period_end)
        
        return Statement(
            entity_name=header.get("entity", ""),
            account_number=header.get("account", ""),
            account_suffix=header.get("suffix", ""),
            statement_period_start=period_start,
            statement_period_end=period_end,
            account_summary=summary,
            transactions=transactions,
        )
