from itertools import groupby


def words_by_row(page) -> list[list[dict]]:
    """Extract words from PDF page and group into rows by y-coordinate."""
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    rows = []
    for _, grp in groupby(
        sorted(words, key=lambda w: round(w["top"])),
        key=lambda w: round(w["top"])
    ):
        rows.append(sorted(grp, key=lambda w: w["x0"]))
    return rows


def in_column(word: dict, col_range: tuple[int, int]) -> bool:
    """Check if word's x0 coordinate falls within column range."""
    return col_range[0] <= word["x0"] <= col_range[1]
