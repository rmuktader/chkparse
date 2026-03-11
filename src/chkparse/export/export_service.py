import pandas as pd

from ..domain.models import Statement


def to_df(statement: Statement) -> pd.DataFrame:
    rows = [
        {
            "posting_date":     t.posting_date,
            "description":      t.description,
            "amount":           float(t.amount),
            "transaction_type": t.transaction_type.value,
            "serial_number":    t.serial_number,
        }
        for t in statement.transactions
    ]
    df = pd.DataFrame(rows)
    if not df.empty:
        df["posting_date"] = pd.to_datetime(df["posting_date"])
    return df
