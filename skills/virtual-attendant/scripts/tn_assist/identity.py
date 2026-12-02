"""What reads as a secret or as an identity value in a text (shared by the card and the guard).

Pure functions, no state. The card uses them to refuse a text that puts such a value where it
would travel unreviewed, and ``egress_personal`` uses them before every send. Conservative on
purpose: a false hit costs one message to the owner.
"""

from __future__ import annotations

import re
from datetime import datetime

from tn_assist.egress import _CREDENTIAL, _DATE, _fold

_DIGITS = re.compile(r"[^0-9]")
_CPF_FORMATTED = re.compile(r"(?<![0-9])[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}(?![0-9])")
_CARD_RUN = re.compile(r"(?<![0-9])[0-9](?:[0-9 \-]{11,21})[0-9](?![0-9])")
MIN_UNGROUPED_CARD_DIGITS = (
    15  # a phone number is 10 to 13 digits and passes the check 1 time in 10
)
_CVV = re.compile(r"\b(?:cvv|cvc|cvv2|security code|codigo de seguranca)\b[^0-9]{0,8}[0-9]{3,4}\b")
_SECRET_VALUE = re.compile(
    r"\b(?:senha|password|passcode|pin|palavra[- ]passe)\b\s*(?:e|is|:|=|-)\s*\S*[0-9a-z]{4,}"
    # no "is": a word of letters and digits mixed right after is a password however it was said
    r"|\b(?:senha|password|passcode)\b\s+(?:[a-z]{1,4}\s+)?(?=\S*[0-9])(?=\S*[a-z])[a-z0-9]{5,}",
)
_CODE_WORD = r"(?:codigo|code|token|otp|2fa|pin|senha|password|passcode)"
# A run of 4 to 8 digits near one of those words, in either order and with or without "is" or a
# colon between them: a one-time code, a PIN or a password made of digits. The gap may not cross
# another code word, so each run of digits is judged against the word nearest to it.
_NO_WORD = rf"(?:(?!\b{_CODE_WORD}\b)[^0-9])"
_RUN = r"[0-9](?:[ \-]?[0-9]){3,7}"  # 4 to 8 digits, a space or a dash allowed between them
_CODE_AFTER = re.compile(rf"\b{_CODE_WORD}\b{_NO_WORD}{{0,30}}(?<![0-9])({_RUN})(?![0-9])")
_CODE_BEFORE = re.compile(rf"(?<![0-9])({_RUN})(?![0-9]){_NO_WORD}{{0,20}}\b{_CODE_WORD}\b")
# "zip code 90210", "area code 1199", "promo code 2026" name a place or an offer, not a secret.
_PUBLIC_CODE = re.compile(
    r"\b(?:zip|postal|post|area|country|promo|promocional|discount|coupon|cupom|ddd|cep)\b[^0-9]{0,12}$"
)
BIRTH_YEAR_FLOOR = 1900
RECENT_YEARS = 3  # a date this many years back or older, with a 4 digit year, reads as a birth date


_MONTHS = {
    "january": 1, "jan": 1, "janeiro": 1, "february": 2, "feb": 2, "fevereiro": 2, "fev": 2,
    "march": 3, "mar": 3, "marco": 3, "april": 4, "apr": 4, "abril": 4, "abr": 4,
    "may": 5, "maio": 5, "mai": 5, "june": 6, "jun": 6, "junho": 6, "july": 7, "jul": 7,
    "julho": 7, "august": 8, "aug": 8, "agosto": 8, "ago": 8, "september": 9, "sep": 9,
    "sept": 9, "setembro": 9, "set": 9, "october": 10, "oct": 10, "outubro": 10, "out": 10,
    "november": 11, "nov": 11, "novembro": 11, "december": 12, "dec": 12, "dezembro": 12,
    "dez": 12,
}  # fmt: skip
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_SEP = r"[\s/.\-,]*"
_SEP1 = r"[\s/.\-,]+"  # at least one separator: "March 1985" is not March 19, 85
_DAY_MONTH_YEAR = re.compile(
    rf"\b([0-9]{{1,2}})(?:st|nd|rd|th|[º°o])?{_SEP}(?:de|of)?{_SEP}({_MONTH})\.?{_SEP1}(?:de|of)?{_SEP}"
    r"([0-9]{4}|[0-9]{2})\b"
)
_MONTH_DAY_YEAR = re.compile(
    rf"\b({_MONTH})\.?{_SEP}([0-9]{{1,2}})(?:st|nd|rd|th|[º°o])?{_SEP1}([0-9]{{4}}|[0-9]{{2}})\b"
)
_YEAR_MONTH_DAY = re.compile(rf"\b([0-9]{{4}}){_SEP}({_MONTH})\.?{_SEP}([0-9]{{1,2}})\b")
# Eleven digits (a CPF) or fourteen (a CNPJ) with any mix of spaces, dots and dashes between them.
_SPACED_ELEVEN = re.compile(r"(?<![0-9])(?:[0-9][ .\-]?){10}[0-9](?![0-9])")
_SPACED_FOURTEEN = re.compile(r"(?<![0-9])(?:[0-9][ .\-/]?){13}[0-9](?![0-9])")
_DOCUMENT_TOKEN = re.compile(
    r"\b(?:rg|cnh|cpf|cnpj|passaporte|passport|identidade|documento|document|id number|ssn|nif"
    r"|tax id|tax number)\b(?:[^0-9a-z]{0,3}(?:number|numero|no|n|is|e|eh|de|do|da|of|the|meu|minha"
    r"|my|um|uma)\b){0,3}[^0-9a-z]{0,12}"
    r"([a-z]{0,3}[0-9][a-z0-9.\-/ ]{3,}[a-z0-9])",
)


def digits(text: str) -> str:
    return _DIGITS.sub("", text)


def normalized(text: str) -> str:
    """Letters and digits only, lower case: the form two spellings of one value share."""
    return re.sub(r"[^0-9a-z]", "", _fold(text))


def _luhn(number: str) -> bool:
    total, flip = 0, False
    for ch in reversed(number):
        d = int(ch)
        if flip:
            d *= 2
            d -= 9 if d > 9 else 0
        total += d
        flip = not flip
    return total % 10 == 0


def valid_cpf(number: str) -> bool:
    if len(number) != 11 or len(set(number)) == 1:
        return False
    for size in (9, 10):
        total = sum(int(number[i]) * (size + 1 - i) for i in range(size))
        if (total * 10 % 11) % 10 != int(number[size]):
            return False
    return True


def _date_key(day: str, month: int, year: str) -> str:
    return f"{int(day):02d}{month:02d}{year}"


def identity_values(text: str, now: datetime) -> set[str]:
    """The identity values in ``text``, each as a key: the digits of a CPF or CNPJ, the letters
    and digits of a document number, and ``ddmmyyyy`` for a date that reads as a birth date.
    The same function reads what the owner approved, so two spellings of one value agree."""
    found: set[str] = set()
    folded = _fold(text)
    for match in _CPF_FORMATTED.finditer(text):  # written like a CPF: a typo is still the value
        found.add(digits(match.group(0)))
    for match in _SPACED_ELEVEN.finditer(text):
        if valid_cpf(digits(match.group(0))):
            found.add(digits(match.group(0)))
    for match in _SPACED_FOURTEEN.finditer(text):
        raw = match.group(0)
        if raw != digits(raw):  # a formatted CNPJ; a bare 14 digits could be anything
            found.add(digits(raw))
    for match in _DOCUMENT_TOKEN.finditer(folded):
        token = normalized(match.group(1))
        if len(token) >= 6 and len(digits(token)) >= 4:
            found.add(token)
    floor, ceiling = BIRTH_YEAR_FLOOR, now.year - RECENT_YEARS

    def full_year(text: str) -> int:
        year = int(text)
        if len(text) == 4:
            return year
        return 2000 + year if year <= now.year % 100 + 1 else 1900 + year

    for match in _DATE.finditer(text):
        parts = re.split(r"[/.\-]", match.group(0))
        year = full_year(parts[2])
        if floor <= year <= ceiling:
            found.add(_date_key(parts[0], int(parts[1]), str(year)))
    for match in _DAY_MONTH_YEAR.finditer(folded):
        year = full_year(match.group(3))
        if floor <= year <= ceiling:
            found.add(_date_key(match.group(1), _MONTHS[match.group(2)], str(year)))
    for match in _MONTH_DAY_YEAR.finditer(folded):
        year = full_year(match.group(3))
        if floor <= year <= ceiling:
            found.add(_date_key(match.group(2), _MONTHS[match.group(1)], str(year)))
    for match in _YEAR_MONTH_DAY.finditer(folded):
        year = full_year(match.group(1))
        if floor <= year <= ceiling:
            found.add(_date_key(match.group(3), _MONTHS[match.group(2)], str(year)))
    return found


_SECRET_WORD = re.compile(r"\b(?:otp|2fa|pin|senha|password|passcode|token)\b")
_PLAIN_CODE_WORD = re.compile(r"\b(?:codigo|code)\b")
WINDOW = 40  # how far a secret word can be from digits and still taint a public looking code


def _is_public_code(folded: str, match: re.Match[str]) -> bool:
    """A run of digits after "zip code" or "promo code" is not a secret, unless a word that
    names a secret (a PIN, a password, a one-time code) is anywhere near it."""
    word = _PLAIN_CODE_WORD.search(match.group(0))
    if word is None:  # the word of the match is itself a secret word
        return False
    window = folded[max(0, match.start() - WINDOW) : match.end() + WINDOW]
    if _SECRET_WORD.search(window):
        return False
    start = match.start() + word.start()
    return _PUBLIC_CODE.search(folded[max(0, start - 16) : start]) is not None


def has_secret(text: str) -> bool:
    folded = _fold(text)
    if _CREDENTIAL.search(text) or _CVV.search(folded):
        return True
    if _SECRET_VALUE.search(folded):
        return True
    for pattern in (_CODE_AFTER, _CODE_BEFORE):
        for match in pattern.finditer(folded):
            if not _is_public_code(folded, match):
                return True
    for match in _CARD_RUN.finditer(text):
        raw = match.group(0)
        digits_in = digits(raw)
        grouped = raw != digits_in
        long_enough = grouped or len(digits_in) >= MIN_UNGROUPED_CARD_DIGITS
        if 13 <= len(digits_in) <= 19 and long_enough and _luhn(digits_in):
            return True
    return False
