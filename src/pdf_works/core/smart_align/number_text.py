"""Conservative answer-ID text normalization, independent of OCR.

Accept decimal/fullwidth digits, kanji digit strings, and small Japanese
place-value forms, including mixed scripts. Never infer missing digits.
"""
DIGITS = {c: str(i) for i,c in enumerate("〇一二三四五六七八九")}
DIGITS["零"] = "0"
DIGITS.update({c: str(i) for i,c in enumerate("０１２３４５６７８９")})
DIGITS.update({str(i): str(i) for i in range(10)})
UNITS = {"十": 10, "百": 100, "千": 1000}


def parse_answer_number(text, *, maximum=9999):
    value = text.strip()
    if not value or len(value) > 16:
        raise ValueError("invalid identifier")
    if all(c in DIGITS for c in value):
        if len(value) > 4:
            raise ValueError("too many digits")
        number = int("".join(DIGITS[c] for c in value))
    else:
        number, previous, pending = 0, 10000, None
        for c in value:
            if c in DIGITS:
                if pending is not None:
                    raise ValueError("ambiguous mixed notation")
                pending = int(DIGITS[c])
            elif c in UNITS:
                unit = UNITS[c]
                if unit >= previous or pending == 0:
                    raise ValueError("invalid place value")
                number += (1 if pending is None else pending) * unit
                previous, pending = unit, None
            else:
                raise ValueError("unsupported character")
        if pending == 0:
            raise ValueError("ambiguous trailing zero")
        number += pending or 0
    if not 1 <= number <= min(maximum, 9999):
        raise ValueError("identifier out of range")
    return number
