# chkparse

A Python library for extracting financial data from TD Business Convenience Plus checking account PDF statements.

Parses transactions, account summaries, and validates the Golden Equation on every parse.

---

## Features

- Extracts all transactions with posting date, description, amount, and type
- Categorises transactions: `DEPOSIT`, `ELECTRONIC_DEPOSIT`, `OTHER_CREDIT`, `CHECK`, `ELECTRONIC_PAYMENT`, `OTHER_WITHDRAWAL`
- Checks include `serial_number`
- Validates `Beginning Balance + Credits - Debits = Ending Balance` on every parse
- All monetary values use `decimal.Decimal`
- Exports to Pandas DataFrame with `datetime64` date column

---

## Installation

```bash
pip install chkparse
```

Requires Python 3.11+.

---

## Quick Start

```python
from chkparse import TDCheckingParser

parser = TDCheckingParser()
statement = parser.parse("path/to/statement.pdf")

print(statement.account_suffix)           # "3410"
print(statement.statement_period_start)   # datetime.date(2024, 12, 26)
print(statement.account_summary.ending_balance)  # Decimal('4482.23')

for t in statement.transactions:
    print(t.posting_date, t.transaction_type, t.description, t.amount)
```

### Pandas Export

```python
from chkparse import TDCheckingParser
from chkparse.export import to_df

statement = TDCheckingParser().parse("path/to/statement.pdf")
df = to_df(statement)

print(df.dtypes)
# posting_date        datetime64[ns]
# description                 object
# amount                     float64
# transaction_type            object
# serial_number               object
```

---

## Error Handling

```python
from chkparse import TDCheckingParser, BalanceMismatchError, DataIntegrityError

try:
    statement = TDCheckingParser().parse("path/to/statement.pdf")
except BalanceMismatchError as e:
    print(e)
except DataIntegrityError as e:
    print(e)
```

| Exception | Raised when |
|---|---|
| `BalanceMismatchError` | Golden Equation validation fails |
| `DataIntegrityError` | A required field is missing or unparseable |
| `UnsupportedFormatError` | PDF is not a TD Business checking statement |
| `ChkParserError` | Base class for all library errors |

---

## Development

```bash
git clone https://github.com/rmuktader/chkparse
cd chkparse
uv sync
uv run pytest tests/ -v
```
