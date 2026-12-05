"""Feet-inch parsing/formatting. Model base unit = inches."""
import re

_FI = re.compile(r"""^\s*(?:(-?\d+(?:\.\d+)?)\s*')?\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:"|''))?\s*$""")


def parse_len(v):
    """'7'-0\"' -> 84.0 ; '1'-6\"' -> 18 ; '6\"' -> 6 ; 84 -> 84 (inches)."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("’", "'").replace("”", '"')
    m = _FI.match(s)
    if not m or (m.group(1) is None and m.group(2) is None):
        raise ValueError(f"cannot parse length {v!r}")
    ft = float(m.group(1) or 0)
    inch = float(m.group(2) or 0)
    return ft * 12 + (inch if ft >= 0 else -inch)


def fmt(inches, prec=0.125):
    """84.0 -> 7'-0" ; 18.5 -> 1'-6 1/2" (rounded to `prec` inch)."""
    neg = inches < 0
    v = round(abs(inches) / prec) * prec
    ft = int(v // 12)
    rem = v - ft * 12
    whole = int(rem)
    frac = rem - whole
    fs = ""
    if frac > 1e-9:
        from fractions import Fraction
        f = Fraction(frac).limit_denominator(int(1 / prec))
        fs = f" {f.numerator}/{f.denominator}"
    return f"{'-' if neg else ''}{ft}'-{whole}{fs}\""


def fmt_in(inches):
    """Signed deviation in inches, e.g. +0.42\"."""
    return f"{inches:+.2f}\""


# room-label size strings like 19'-6"X30'-0" or 20'-1.5" X 20'-0"
DIM_PAIR = re.compile(r"""(\d+'-\d+(?:\.\d+)?")\s*[Xx]\s*(\d+'-\d+(?:\.\d+)?")""")


def parse_pair(s):
    m = DIM_PAIR.search(s)
    if not m:
        return None
    return parse_len(m.group(1)), parse_len(m.group(2))


if __name__ == "__main__":
    for t in ["7'-0\"", "1'-6\"", "6\"", "15'-1.5\"", 84]:
        print(t, parse_len(t), fmt(parse_len(t)))
    print(parse_pair("WALK-IN 15'-0\"X15'-1.5\""))
