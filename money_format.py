"""Dollar amounts as players see them: with thousands commas (12,345 or 1,234.50)."""
import numbers
import re

_NUMERIC_TEXT = re.compile(r'^-?\d+(\.\d+)?$')


def fmt_money(value):
    """``value`` with thousands commas; whole numbers without decimals, others with two.

    Text that is a plain number is formatted too; anything else (already formatted text, None)
    comes back as ``str(value)``.
    """
    if isinstance(value, str):
        text = value.strip()
        if not _NUMERIC_TEXT.match(text):
            return value
        value = float(text) if '.' in text else int(text)
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return str(value)
    if isinstance(value, numbers.Integral):
        return f"{int(value):,}"
    value = float(value)
    if value != value or value in (float('inf'), float('-inf')):
        return str(value)
    if value.is_integer():
        return f"{value:,.0f}"
    return f"{value:,.2f}"
