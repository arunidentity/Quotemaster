"""Decimal money/quantity helpers. Authoritative values are Decimal; strings are display only."""
import re
from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING, InvalidOperation

CENT = Decimal("0.01")
_PLAIN = re.compile(r"^[0-9]{1,9}(?:\.[0-9]+)?$")
_THOUSANDS = re.compile(r"^[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?$")


def parse_decimal(value, label="value", places=None, positive=False, nonnegative=True):
    """Parse '1500', '1,500.00' or Decimal. Raises ValueError with a readable label; never guesses."""
    if isinstance(value, Decimal):
        d = value
    else:
        text = str(value).strip() if value is not None else ""
        if not text:
            raise ValueError(f"{label} is empty.")
        if _THOUSANDS.match(text):
            text = text.replace(",", "")
        if not _PLAIN.match(text):
            raise ValueError(f"{label} must be a plain number (got {text!r}).")
        try:
            d = Decimal(text)
        except InvalidOperation as exc:  # pragma: no cover
            raise ValueError(f"{label} is not a number.") from exc
    if places is not None and -d.as_tuple().exponent > places:
        raise ValueError(f"{label} must have at most {places} decimal places.")
    if positive and d <= 0:
        raise ValueError(f"{label} must be greater than zero.")
    if nonnegative and d < 0:
        raise ValueError(f"{label} cannot be negative.")
    return d


def q2(d):
    return d.quantize(CENT, ROUND_HALF_UP)


def ceil2(d):
    return d.quantize(CENT, ROUND_CEILING)


def fmt(d):
    """Display with thousands separator and 2 decimals; None -> ''."""
    return "" if d is None else f"{d:,.2f}"


def fmt_qty(d):
    return format(d.normalize(), ",f")
