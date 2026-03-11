class ChkParserError(Exception):
    pass

class BalanceMismatchError(ChkParserError):
    pass

class DataIntegrityError(ChkParserError):
    pass

class UnsupportedFormatError(ChkParserError):
    pass
