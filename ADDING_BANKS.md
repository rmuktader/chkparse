# Adding a New Bank Parser

This guide shows how to add support for a new bank in v2.0.

---

## Example: Adding Chase Business Checking

### Step 1: Create Parser File

Create `src/chkparse/parsers/chase_business.py`:

```python
import re
from datetime import datetime, date

from ..domain.exceptions import DataIntegrityError
from ..domain.models import TransactionType
from .base import BankConfig, StatementParser


class ChaseBusinessCheckingParser(StatementParser):
    """Parser for Chase Business Checking statements."""
    
    def get_config(self) -> BankConfig:
        return BankConfig(
            # Chase uses different column coordinates
            col_date=(40, 95),
            col_desc=(100, 450),
            col_amount=(480, 550),
            col_serial=None,  # Chase doesn't show check serial numbers
            
            # Chase uses different patterns
            date_pattern=r"^\d{2}/\d{2}$",
            amount_pattern=r"^[\d,]+\.\d{2}$",
            
            # Chase uses different labels (with spaces)
            summary_labels={
                "Beginning Balance": "beginning_balance",
                "Total Deposits": "deposits",
                "Total Electronic Deposits": "electronic_deposits",
                "Total Credits": "other_credits",
                "Total Checks": "checks_paid",
                "Total Electronic Payments": "electronic_payments",
                "Total Withdrawals": "other_withdrawals",
                "Service Charges": "service_charges",
                "Ending Balance": "ending_balance",
            },
            
            # Chase uses different section headers
            section_headers={
                "Deposits and Additions": TransactionType.DEPOSIT,
                "Electronic Deposits": TransactionType.ELECTRONIC_DEPOSIT,
                "Other Credits": TransactionType.OTHER_CREDIT,
                "Checks": TransactionType.CHECK,
                "Electronic Payments": TransactionType.ELECTRONIC_PAYMENT,
                "Withdrawals": TransactionType.OTHER_WITHDRAWAL,
            },
            
            # Chase-specific fingerprints
            fingerprints={"CHASE", "BUSINESS CHECKING", "Account Summary"},
        )
    
    def extract_header(self, rows: list[list[dict]]) -> dict:
        """Extract Chase-specific header metadata."""
        result = {}
        for row in rows:
            joined = "".join(w["text"] for w in row)
            
            # Chase format: "Business Name: ACME CORP"
            if not result.get("entity") and "Business Name:" in joined:
                m = re.search(r"Business Name:\s*(.+?)(?:\s|$)", joined)
                if m:
                    result["entity"] = m.group(1).strip()
            
            # Chase format: "Account Number: 123456789"
            if not result.get("account") and "Account Number:" in joined:
                m = re.search(r"Account Number:\s*(\d+)", joined)
                if m:
                    result["account"] = m.group(1)
                    result["suffix"] = m.group(1)[-4:]
            
            # Chase format: "Statement Period: 01/26/2024 - 02/25/2024"
            if not result.get("period") and "Statement Period:" in joined:
                m = re.search(r"(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})", joined)
                if m:
                    result["period"] = f"{m.group(1)}-{m.group(2)}"
            
            if all(k in result for k in ("entity", "account", "period")):
                break
        
        return result
    
    def parse_period(self, raw: str) -> tuple[date, date]:
        """Parse Chase-specific period format: '01/26/2024 - 02/25/2024'."""
        m = re.match(r"(\d{2}/\d{2}/\d{4})-(\d{2}/\d{2}/\d{4})", raw)
        if not m:
            raise DataIntegrityError(f"Cannot parse statement period: {raw!r}")
        
        start = datetime.strptime(m.group(1), "%m/%d/%Y").date()
        end = datetime.strptime(m.group(2), "%m/%d/%Y").date()
        return start, end
```

### Step 2: Update Factory

Edit `src/chkparse/parsers/factory.py`:

```python
import pdfplumber

from ..domain.exceptions import UnsupportedFormatError
from .base import StatementParser
from .td_business import TDBusinessCheckingParser
from .chase_business import ChaseBusinessCheckingParser  # Add import


class ParserFactory:
    @staticmethod
    def create_parser(pdf_path: str) -> StatementParser:
        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                raise UnsupportedFormatError(f"{pdf_path!r} has no pages")
            
            text = pdf.pages[0].extract_text()
            if not text:
                raise UnsupportedFormatError(f"{pdf_path!r} has no extractable text")
            
            normalized = text.replace(" ", "").upper()
            
            # TD Business Checking
            if "TD" in normalized and "ACCOUNTSUMMARY" in normalized:
                return TDBusinessCheckingParser()
            
            # Chase Business Checking (NEW)
            elif "CHASE" in normalized and "BUSINESSCHECKING" in normalized:
                return ChaseBusinessCheckingParser()
            
            raise UnsupportedFormatError(
                f"{pdf_path!r} is not a recognized bank statement format. "
                f"Currently supported: TD Business Checking, Chase Business Checking"
            )
```

### Step 3: Update Public API (Optional)

Edit `src/chkparse/__init__.py`:

```python
from .parsers.chase_business import ChaseBusinessCheckingParser

__all__ = [
    # ... existing exports
    "ChaseBusinessCheckingParser",  # Add to exports
]
```

### Step 4: Add Tests

Create `tests/test_chase_parser.py`:

```python
from chkparse import parse, ChaseBusinessCheckingParser
from chkparse.parsers.factory import ParserFactory

def test_factory_detects_chase():
    parser = ParserFactory.create_parser("path/to/chase_statement.pdf")
    assert isinstance(parser, ChaseBusinessCheckingParser)

def test_parse_chase_statement():
    statement = parse("path/to/chase_statement.pdf")
    assert statement.account_suffix is not None
    assert statement.account_summary.ending_balance is not None
```

---

## That's It!

You've added Chase support by:
1. Creating one file (150 lines)
2. Implementing 3 methods
3. Adding 2 lines to factory
4. Writing tests

**No changes to:**
- Domain models
- Validators
- Export layer
- Infrastructure utilities
- Existing TD parser

**Time estimate:** 4-6 hours

---

## What You Need to Implement

### Required Methods (3)

1. **`get_config()`** - Return bank-specific configuration
   - Column coordinates (analyze PDF with pdfplumber)
   - Label mappings (from PDF text to field names)
   - Section headers (transaction categories)
   - Fingerprints (unique strings for detection)

2. **`extract_header()`** - Parse statement metadata
   - Entity name
   - Account number
   - Statement period

3. **`parse_period()`** - Parse date range format
   - Bank-specific date format
   - Return (start_date, end_date)

### Inherited (Automatic)

- `parse()` - Template method (same for all banks)
- `parse_unvalidated()` - Diagnostic parsing
- `extract_account_summary()` - Uses your config
- `extract_transactions()` - Uses your config
- `assert_format()` - Uses your fingerprints

---

## Tips for Adding New Banks

### 1. Analyze PDF Structure

```python
import pdfplumber

with pdfplumber.open("statement.pdf") as pdf:
    page = pdf.pages[0]
    
    # Extract words with coordinates
    words = page.extract_words()
    for w in words[:20]:
        print(f"{w['text']:20} x0={w['x0']:.1f} top={w['top']:.1f}")
```

### 2. Find Column Ranges

Look for consistent x0 coordinates:
- Date column: x0 ≈ 40-95
- Description: x0 ≈ 100-450
- Amount: x0 ≈ 480-550

### 3. Identify Fingerprints

Unique strings that appear in every statement:
- Bank name
- "Account Summary" or similar
- Specific formatting patterns

### 4. Map Labels

Find the exact text used for:
- Beginning Balance
- Deposits
- Withdrawals
- Ending Balance

### 5. Test Thoroughly

- Multiple statement periods
- Edge cases (year boundaries)
- Different transaction types
- Balance validation

---

## Common Patterns

### Pattern 1: Different Date Format

```python
def parse_period(self, raw: str) -> tuple[date, date]:
    # Wells Fargo: "January 26, 2024 to February 25, 2024"
    m = re.match(r"(\w+ \d+, \d{4}) to (\w+ \d+, \d{4})", raw)
    start = datetime.strptime(m.group(1), "%B %d, %Y").date()
    end = datetime.strptime(m.group(2), "%B %d, %Y").date()
    return start, end
```

### Pattern 2: No Check Serial Numbers

```python
def get_config(self) -> BankConfig:
    return BankConfig(
        col_serial=None,  # Bank doesn't show check numbers
        # ...
    )
```

### Pattern 3: Different Section Names

```python
section_headers={
    "Deposits": TransactionType.DEPOSIT,
    "ACH Credits": TransactionType.ELECTRONIC_DEPOSIT,
    "Wire Transfers": TransactionType.OTHER_CREDIT,
    # ...
}
```

---

## Summary

Adding a new bank requires:
- ✅ 1 new file (~150 lines)
- ✅ 3 methods to implement
- ✅ 2 lines in factory
- ✅ Tests

**Reuses:**
- ✅ All infrastructure (PDF extraction, coordinate detection)
- ✅ All domain logic (validation, models)
- ✅ All export logic (DataFrame, future OFX/CSV)

**Time:** 4-6 hours per bank
