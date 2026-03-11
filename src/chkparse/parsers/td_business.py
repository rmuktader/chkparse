import re
from datetime import datetime, date

from ..domain.exceptions import DataIntegrityError
from ..domain.models import TransactionType
from .base import BankConfig, StatementParser


class TDBusinessCheckingParser(StatementParser):
    """Parser for TD Business Convenience Plus checking statements."""
    
    def get_config(self) -> BankConfig:
        return BankConfig(
            col_date=(55, 110),
            col_desc=(130, 520),
            col_amount=(520, 590),
            col_serial=(125, 200),
            date_pattern=r"^\d{2}/\d{2}$",
            amount_pattern=r"^[\d,]+\.\d{2}$",
            summary_labels={
                "BeginningBalance": "beginning_balance",
                "Deposits": "deposits",
                "ElectronicDeposits": "electronic_deposits",
                "OtherCredits": "other_credits",
                "ChecksPaid": "checks_paid",
                "ElectronicPayments": "electronic_payments",
                "OtherWithdrawals": "other_withdrawals",
                "ServiceCharges": "service_charges",
                "EndingBalance": "ending_balance",
            },
            section_headers={
                "Deposits": TransactionType.DEPOSIT,
                "ElectronicDeposits": TransactionType.ELECTRONIC_DEPOSIT,
                "OtherCredits": TransactionType.OTHER_CREDIT,
                "ChecksPaid": TransactionType.CHECK,
                "ElectronicPayments": TransactionType.ELECTRONIC_PAYMENT,
                "OtherWithdrawals": TransactionType.OTHER_WITHDRAWAL,
            },
            fingerprints={"STATEMENTOFACCOUNT", "ACCOUNTSUMMARY", "BeginningBalance"},
        )
    
    def extract_header(self, rows: list[list[dict]]) -> dict:
        """Extract TD-specific header metadata."""
        result = {}
        for row in rows:
            joined = "".join(w["text"] for w in row)
            
            if not result.get("entity") and "AUNVALLC" in joined:
                result["entity"] = "AUNVA LLC"
            
            if not result.get("account") and "PrimaryAccount#:" in joined:
                m = re.search(r"(\d{3}-\d{7})", joined)
                if m:
                    result["account"] = m.group(1)
                    result["suffix"] = m.group(1).replace("-", "")[-4:]
            
            if not result.get("period") and "StatementPeriod:" in joined:
                m = re.search(r"(\w{3}\d+\d{4}-\w{3}\d+\d{4})", joined)
                if m:
                    result["period"] = m.group(1)
            
            if all(k in result for k in ("entity", "account", "period")):
                break
        
        return result
    
    def parse_period(self, raw: str) -> tuple[date, date]:
        """Parse TD-specific period format: 'Dec262024-Jan252025'."""
        m = re.match(r"(\w{3})(\d{1,2})(\d{4})-(\w{3})(\d{1,2})(\d{4})", raw)
        if not m:
            raise DataIntegrityError(f"Cannot parse statement period: {raw!r}")
        
        start = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date()
        end = datetime.strptime(f"{m.group(4)} {m.group(5)} {m.group(6)}", "%b %d %Y").date()
        return start, end
