import pdfplumber

from ..domain.exceptions import UnsupportedFormatError
from .base import StatementParser
from .td_business import TDBusinessCheckingParser


class ParserFactory:
    """Factory for auto-detecting bank statement format."""
    
    @staticmethod
    def create_parser(pdf_path: str) -> StatementParser:
        """
        Auto-detect bank and return appropriate parser.
        
        Raises:
            UnsupportedFormatError: If bank format is not recognized.
        """
        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                raise UnsupportedFormatError(f"{pdf_path!r} has no pages")
            
            text = pdf.pages[0].extract_text()
            if not text:
                raise UnsupportedFormatError(f"{pdf_path!r} has no extractable text")
            
            # Remove spaces for easier matching
            normalized = text.replace(" ", "").upper()
            
            # TD Business Checking
            if "TD" in normalized and "ACCOUNTSUMMARY" in normalized and "STATEMENTOFACCOUNT" in normalized:
                return TDBusinessCheckingParser()
            
            # Future: Add more banks here
            # elif "CHASE" in normalized and "BUSINESSCHECKING" in normalized:
            #     return ChaseBusinessCheckingParser()
            
            raise UnsupportedFormatError(
                f"{pdf_path!r} is not a recognized bank statement format. "
                f"Currently supported: TD Business Checking"
            )
