"""The egress guard: what may leave toward one customer.

Deterministic and conservative. A reply is refused when it contains another person's number or
name, text from a non-public source, a credential, the platform's own plan or allowance, a link
about the account's message window, or a personal-data pattern that the customer did not supply
and public knowledge does not publish. A refusal is safe by design: the caller turns it into a
hand-off, never into a retry.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from tn_assist.config import admin_numbers, load_config, own_platform
from tn_assist.i18n import STRINGS
from tn_assist.memory import Card, Fact, read_lines
from tn_assist.paths import ContactKey, InvalidContactKey, Workspace
from tn_assist.sources import SourceRegistry

SHINGLE = 5
_NUMBERISH = re.compile(r"\+?[0-9](?:[0-9\s().\-/,_\u00b7\u2022:]{6,}[0-9])")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CREDENTIAL = re.compile(r"tn_(?:live|oat|oup|ort)_[A-Za-z0-9_-]{8,}", re.IGNORECASE)
_WORD = re.compile(r"\w+", re.UNICODE)
_DATE = re.compile(
    r"(?<![0-9])(?:0?[1-9]|[12][0-9]|3[01])[/.\-](?:0?[1-9]|1[0-2])[/.\-](?:[0-9]{4}|[0-9]{2})(?![0-9])"
)
_MONEY = re.compile(
    r"(?:R\$|US\$|\$|\u20ac|EUR|USD|BRL)\s?[0-9]{1,3}(?:[.,][0-9]{3})*(?:[.,][0-9]{2})?(?![0-9])",
    re.IGNORECASE,
)
MAX_MONEY_DIGITS = 9
# What the platform says to its own account owner about plans is not for a customer of a number
# (ADR 2026-11-24, D5). Specific on purpose: the platform name together with a word about a plan,
# an allowance or an upgrade. The name is looked for without punctuation, space or underscore, so
# spelling it around does not help. The bare words plan and plano are NOT matched, because a
# business sells plans of its own and its customers must keep reading them. This guard is depth,
# not the barrier: the customer turn never holds this information to begin with.
_PLATFORM_SQUEEZED = "turbonotify"  # compared on the text without punctuation, space or underscore
_PLAN_TALK = re.compile(
    r"\b(?:plan|plans|plano|planos|assinatura|assinaturas|subscription|subscriptions|cota|cotas"
    r"|quota|quotas|allowance|allowances|limite|limites|limit|limits|upgrade|franquia)\b"
)
# The two links about how long message text is kept: the dashboard page where the account owner
# changes it (on our hosts, or written as a bare path) and the documentation page that describes
# it, in any language. An agent gives them to the person it works for, never to a customer of a
# number (spec 2026-11-26, C6). The same path on a business's own site is that business's page.
_WINDOW_LINK = re.compile(
    r"(?:(?:(?:dashboard\.turbonotify\.com|localhost)(?::\d+)?|(?<![\w.:/-]))/settings/privacy"
    r"|docs\.turbonotify\.com(?:/[a-z]{2}(?:-[a-z]{2})?)?/messages/retention)(?![\w-])",
    re.IGNORECASE,
)


# Turbo Notify answering its own customers (spec 2026-12-03, D11). A price, a discount or a limit
# copied into a message goes stale and misleads, so two things hold. When the conversation is about
# money or plans, the model's words are not sent at all (apply.py sends a fixed line with the
# pricing page). And no other reply may write a figure. The first closes what no word list can:
# the many ways of saying a price; the second is the cheap net behind it.
_ADDRESS = re.compile(
    r"(?:https?://|www\.)[\w.~/?#=&%+-]+"
    r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|br|io|app|net|org)\b(?:/[\w.~/?#=&%+-]*)?",
    re.IGNORECASE,
)
_LIST_MARKER = re.compile(r"(?m)^[ \t]*[1-9][.)][ \t]+")
_EMPHASIS = re.compile(r"[*_~`]")  # WhatsApp bold, italics and strike must not hide a word
_SPELLED_FIGURE = re.compile(
    r"\b(?:dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze"
    r"|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta"
    r"|setenta|oitenta|noventa|cem|cento|duzent[oa]s|trezent[oa]s|quatrocent[oa]s|quinhent[oa]s"
    r"|seiscent[oa]s|setecent[oa]s|oitocent[oa]s|novecent[oa]s|mil|milhao|milhoes|bilhao|bilhoes"
    r"|dezenas?|duzias?|centenas?|milhar|milhares|metade|dobro|triplo"
    r"|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen"
    r"|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
    r"|hundreds?|thousands?|millions?|billions?|dozens?|grand|half|twice|double[sd]?|percent)\b"
    r"|\b(?:um|uma|one|a)\s+(?:real|dolar|dollar|euro|buck|cent|centavo|conto|pau)\b"
    r"|(?:\b(?:brl|usd|eur)|r\$|us\$)\s?\d"
    r"|%"
)
# The net under the model's own "about_plans": explicit words about money and allowances. It does
# not try to understand a sentence, and every word here must not be one of ordinary help. What the
# product is used for (invoices, charges to collect, payment reminders, event subscriptions, keys
# kept in secret) is left out on purpose.
_PRICE_TOPIC = re.compile(
    r"\b(?:preco|precos|price|prices|priced|pricing|custa|custam|custo|custos|custar|custara|cost"
    r"|costs|costing|plano|planos|plan|plans|assinar|assinatura (?:mensal|anual)"
    r"|subscriptions?"
    r"|mensalidades?|anuidade|mensal|mensais|anual|anuais|monthly|yearly|annual(?:ly)?|daily"
    r"|cobramos|cobrad[oa]s?|charges?|charged|billing|billed"
    r"|pago|paga|pagos|pagas|pagar\w*|pague\w*|pagou|paguei|pay|pays|paid|paying"
    r"|descontos?|discounts?|promocao|promocoes|promo|cupom|cupons|coupons?|gratis|gratuit[oa]s?"
    r"|de graca|free|cotas?|quotas?|franquia|allowance|limit|limits|limited|limites?|ilimitad[oa]s?"
    r"|unlimited|trial|periodo de teste|reembols\w+|refunds?|barat[oa]s?|caro|caros|cheap\w*"
    r"|expensive|upgrade|downgrade|money|dinheiro|metade|dobro|half price|half off|bucks?|reais"
    r"|dolar(?:es)?|dollars?|lone wolf|lobo solitario|empresarial|(?:business|custom) plan"
    r"|how much|how many|taxas?|tarifas?|fees?|isent[oa]s?|por nossa conta|on us|primeiro mes"
    r"|first month|cartao de credito|credit card|por quanto tempo|retencao|retention"
    r"|qual o valor|valor(?:es)? d[oe]s? planos?)\b"
    r"|\bquanto (?:e|fica|sai|seria|vale)\b"
    r"|\bficam? guardad[oa]s? (?:por|durante|um|uma)\b"
    r"|[$\u20ac\u00a3]"
    r"|\b(?:por|ao|a|per|each|cada)\s+(?:um\s+|uma\s+|one\s+)?"
    r"(?:dia|semana|mes|ano|day|week|month|year)\b"
    r"|\bquant[ao]s\s+(?:mensagens|numeros|contatos|usuarios|webhooks|aparelhos|dispositivos|chaves)\b"
)
# How-to words that hold a number without stating a figure about a plan
_HOW_TO = re.compile(
    r"\b(?:dois|duas|tres|two|three)\s+(?:formas|jeitos|maneiras|opcoes|pontos|pontinhos|etapas"
    r"|passos|ways|options|dots|steps)\b"
    r"|\b(?:double|duplo)[ -](?:check|tap|click|clique|toque)\w*"
    r"|\b(?:erro|error|status|http)\s+[1-5][0-9][0-9]\b"
)


def _plain(text: str) -> str:
    """The words as a reader takes them: no list numbering, emphasis marks or addresses."""
    lines = "\n".join(map(_normalize, text.splitlines()))
    unnumbered = _LIST_MARKER.sub("", lines)
    return _ADDRESS.sub(" ", _EMPHASIS.sub("", _ADDRESS.sub(" ", _fold(unnumbered))))


def talks_about_price(text: str) -> bool:
    """The words are about money, a plan or what a plan allows."""
    return bool(_PRICE_TOPIC.search(_plain(text).replace("feel free", " ")))


# How long an answer takes is not a price: "in 48h", "em até dois dias". Only hours, minutes and
# days, and only up to what a person promises for an answer; a month or a year is how a plan is
# priced, and a longer span is more likely a trial or a period kept.
_SPAN_WORDS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
    "sete": 7, "vinte e quatro": 24, "quarenta e oito": 48, "setenta e duas": 72,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "twenty four": 24, "twenty-four": 24, "forty eight": 48, "forty-eight": 48,
    "seventy two": 72, "seventy-two": 72,
}  # fmt: skip
_SPAN_UNITS = {"h": 72, "min": 180, "d": 14}  # the most of each that is still an answer time
_TIME_SPAN = re.compile(
    r"\b(?:(?P<digits>\d{1,3})\s?|(?P<words>"
    + "|".join(sorted(map(re.escape, _SPAN_WORDS), key=len, reverse=True))
    + r")\s+)"
    r"(?P<unit>h|hs|hr|hrs|horas?|hours?|min|mins|minutos?|minutes?|dias?|days?)\b"
)


def _answer_time(match: re.Match[str]) -> str:
    """A blank where the span is an answer time, the text itself where it may be a figure."""
    unit = match["unit"]
    cap = _SPAN_UNITS["h" if unit[0] == "h" else "min" if unit[:2] == "mi" else "d"]
    value = int(match["digits"]) if match["digits"] else _SPAN_WORDS[match["words"]]
    return " " if 0 < value <= cap else match.group(0)


def _writes_a_figure(text: str) -> bool:
    """A number, in digits or in words, outside addresses and the numbering of a list.

    An answer time (hours, minutes or days) does not count, unless the text is about money.
    """
    plain = _HOW_TO.sub(" ", _plain(text))
    if not _PRICE_TOPIC.search(plain.replace("feel free", " ")):
        plain = _TIME_SPAN.sub(_answer_time, plain)
    # "v1", "mp4" and "oauth2" are names; a word that starts with a digit is a figure
    return bool(_SPELLED_FIGURE.search(plain)) or any(w[0].isdigit() for w in _WORD.findall(plain))


@dataclass(frozen=True)
class EgressVerdict:
    ok: bool
    reasons: tuple[str, ...] = ()


NOTE_PREFIX = "note_"
MIN_NOTE_WORDS = 3  # a one or two word note ("pago") says too little to be a quote


def _contains(words: list[str], sequence: list[str]) -> bool:
    size = len(sequence)
    return any(words[i : i + size] == sequence for i in range(len(words) - size + 1))


def _normalize(text: str) -> str:
    """What a reader would see: compatibility forms folded, invisible characters gone, every
    Unicode dash and space turned into a plain one. Detection runs on this, never on raw text."""
    out = []
    for ch in unicodedata.normalize("NFKC", text):
        category = unicodedata.category(ch)
        if category == "Cf":
            continue
        if category == "Nd":
            out.append(str(unicodedata.digit(ch)))
        elif category == "Pd" or ch in "\u2212\u2011\u2010":
            out.append("-")
        elif category in ("Zs", "Zl", "Zp") or ch in "\t\r\n":
            out.append(" ")
        else:
            out.append(ch)
    return "".join(out)


def _fold(text: str) -> str:
    base = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in base if not unicodedata.combining(ch))


def _words(text: str) -> list[str]:
    return _WORD.findall(_fold(text))


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = _words(text)
    return {tuple(words[i : i + SHINGLE]) for i in range(max(0, len(words) - SHINGLE + 1))}


def _digit_runs(text: str) -> list[str]:
    runs = []
    for match in _NUMBERISH.finditer(text):
        digits = re.sub(r"[^0-9]", "", match.group(0))
        if 8 <= len(digits) <= 19:
            runs.append(digits)
    return runs


def _mask_dates_and_money(text: str) -> str:
    """Hide what is plainly a date or a price from the "unknown number" rule. A match with too
    many digits to be a price is left in place, so a long number cannot hide inside a currency."""
    text = _DATE.sub(" ", text)

    def money(match: re.Match[str]) -> str:
        digits = re.sub(r"[^0-9]", "", match.group(0))
        return " " if len(digits) <= MAX_MONEY_DIGITS else match.group(0)

    return _MONEY.sub(money, text)


def _same_person(digits: str, number: str) -> bool:
    return digits.endswith(number) or number.endswith(digits)


def _canonical(digits: str) -> str:
    try:
        return str(ContactKey.parse(digits))
    except InvalidContactKey:
        return digits


def _read(ws: Workspace, *parts: str) -> str:
    try:
        return ws.path(*parts).read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError):
        return ""


def _knowledge_texts(ws: Workspace) -> tuple[str, str]:
    """(public text, non-public text) of the knowledge base."""
    public: list[str] = []
    internal: list[str] = []
    root = ws.path("knowledge")
    if root.is_dir():
        for path in sorted(root.rglob("*.md")):
            relative = path.relative_to(root).parts
            text = path.read_text(encoding="utf-8")
            if relative == ("INDEX.md",):
                # the index also lists the internal files, with the first words of each
                lines = text.splitlines()
                internal += [ln for ln in lines if ln.lstrip("- ").startswith("internal/")]
                public += [ln for ln in lines if not ln.lstrip("- ").startswith("internal/")]
                continue
            (internal if relative[0] == "internal" else public).append(text)
    return "\n".join(public), "\n".join(internal)


# Words a customer could set as their WhatsApp display name to make every reply that uses the word
# look like a leak (a hand-off for everyone else). A one-word name from WhatsApp that is one of
# these is not protected; a person-confirmed name always is.
COMMON_WORDS = frozenset(
    """obrigado obrigada valeu thanks thank hello hola ola oi ola bom boa dia tarde noite bye tchau
    sim nao yes none nome name cliente customer loja store atendente suporte support empresa company
    pedido order preco price valor total plano plan mensal anual monthly annual entrega delivery
    prazo horario hours segunda terca quarta quinta sexta sabado domingo monday tuesday wednesday
    thursday friday saturday sunday hoje amanha today tomorrow aqui here agora now ajuda help
    produto product servico service desconto discount pagamento payment""".split()
)


def _protects(fact: Fact) -> bool:
    """Whether another customer's name keeps replies from mentioning it.

    A person-confirmed name always does, and so does any full name. A one-word name only when
    WhatsApp reported it (the model's own inference from a stranger's words never counts) and it is
    not a word every reply uses.
    """
    if fact.source in ("admin", "attendant") or len(fact.value.split()) >= 2:
        return True
    return fact.source == "platform" and _fold(fact.value).strip() not in COMMON_WORDS


def _other_contacts(ws: Workspace, contact: ContactKey | None) -> tuple[set[str], set[str]]:
    numbers: set[str] = set(admin_numbers(ws))
    names: set[str] = set()
    contacts = ws.root / "contacts"
    if contacts.is_dir():
        for directory in contacts.iterdir():
            if not directory.is_dir() or directory.name == str(contact):
                continue
            numbers.add(directory.name)
            try:
                card = Card.load(ws, ContactKey.parse(directory.name))
            except InvalidContactKey:
                continue
            fact = card.get("name")
            if fact and len(fact.value) >= 4 and _protects(fact):
                names.add(fact.value)
    return numbers, names


def _own_text(ws: Workspace, contact: ContactKey) -> str:
    """Only what this person said, or what a human confirmed about them. Facts the model inferred
    are left out on purpose: the model could otherwise whitelist a leak by recording it first."""
    said = [ln.text for ln in read_lines(ws, contact) if ln.role == "contact"]
    confirmed = [
        f.value
        for f in Card.load(ws, contact).facts()
        if f.source != "inferred" and not f.key.startswith(NOTE_PREFIX)
    ]
    return " ".join(said + confirmed + [str(contact)])


def quotes_another_customer(ws: Workspace, text: str, *, contact: ContactKey) -> bool:
    """Whether ``text`` repeats something from a different customer's conversation.

    For text written by a model that could see several conversations. What a customer wrote is
    private to them. What the team or the assistant wrote is private when it was said in only one
    conversation: a sentence repeated to several people is stock. A phrase of the public
    knowledge, of the helper's own texts or of this customer's conversation is nobody's secret.
    """
    public_text, _ = _knowledge_texts(ws)
    standard = " . ".join(text for by_lang in STRINGS.values() for text in by_lang.values())
    own = " . ".join(line.text for line in read_lines(ws, contact))
    allowed: set[tuple[str, ...]] = set()
    for known in (public_text, standard, own):
        allowed |= _shingles(_normalize(known))
    outgoing = _shingles(_normalize(text)) - allowed
    if not outgoing:
        return False
    told: Counter[tuple[str, ...]] = Counter()
    root = ws.root / "contacts"
    for directory in sorted(root.iterdir()) if root.is_dir() else []:
        try:
            other = ContactKey.parse(directory.name)
        except InvalidContactKey:
            continue
        if other == contact:
            continue
        lines = read_lines(ws, other)
        wrote = " . ".join(ln.text for ln in lines if ln.role == "contact")
        if outgoing & _shingles(_normalize(wrote)):
            return True
        answered = " . ".join(ln.text for ln in lines if ln.role != "contact")
        told.update(outgoing & _shingles(_normalize(answered)))
    return any(count == 1 for count in told.values())


def check_egress(
    ws: Workspace, text: str, *, contact: ContactKey, published: str = ""
) -> EgressVerdict:
    reasons: set[str] = set()
    platform_itself = bool(own_platform(load_config(ws)))
    # before normalizing, which joins the lines the numbering of a list is found by
    if platform_itself and _writes_a_figure(text):
        reasons.add("price_figure")
    text = _normalize(text)
    public_text, internal_text = _knowledge_texts(ws)
    # What the team wrote about this customer is for the team: it must not come back as a quote.
    notes = [f.value for f in Card.load(ws, contact).facts() if f.key.startswith(NOTE_PREFIX)]
    if notes:
        internal_text = f"{internal_text}\n{' '.join(notes)}"
    own_text = _normalize(_own_text(ws, contact))
    public_text = _normalize(public_text)
    allowed_digits = {_canonical(d) for d in _digit_runs(public_text + " " + own_text)}
    allowed_digits.add(str(contact))
    # A page of the business's site, read for this turn, is public: its figures, addresses and
    # sentences may be repeated. It never opens another customer's number or name: a page can
    # carry words of strangers, which the knowledge the business wrote does not.
    published = _normalize(published)
    page_digits = {_canonical(d) for d in _digit_runs(published)}
    allowed_mail = {m.lower() for m in _EMAIL.findall(f"{public_text} {own_text} {published}")}
    others, other_names = _other_contacts(ws, contact)

    # Dates and amounts of money are not phone numbers, but only for the "unknown number" rule:
    # another contact's number is looked for in the whole text, however it is dressed.
    def is_allowed(canonical: str) -> bool:
        return canonical in allowed_digits or any(
            _same_person(canonical, a) for a in allowed_digits
        )

    for digits in _digit_runs(text):
        canonical = _canonical(digits)
        if not is_allowed(canonical) and any(_same_person(canonical, n) for n in others):
            reasons.add("other_contact")
    for digits in _digit_runs(_mask_dates_and_money(text)):
        canonical = _canonical(digits)
        known = is_allowed(canonical) or canonical in page_digits
        if not known and not any(_same_person(canonical, n) for n in others):
            reasons.add("personal_data")
    only_digits = re.sub(r"[^0-9]", "", text)
    allowed_run = re.sub(r"[^0-9]", "", own_text + public_text)
    for number in others:
        if len(number) < 10:
            continue
        # the whole number, and the national forms people write ("11 99999-0001", or without the 9)
        national = number[2:] if number.startswith("55") and len(number) >= 12 else number
        forms = {number, national, national[:2] + national[-8:]}
        if any(
            form in only_digits and form not in allowed_run for form in forms if len(form) >= 10
        ):
            reasons.add("other_contact")
    for mail in _EMAIL.findall(text):
        if mail.lower() not in allowed_mail:
            reasons.add("personal_data")

    folded = _fold(text)
    own_names = _fold(own_text + " " + public_text)
    for name in other_names:
        pattern = r"\b" + re.escape(_fold(name)) + r"\b"
        if re.search(pattern, folded) and not re.search(pattern, own_names):
            reasons.add("other_contact")

    markers = SourceRegistry.load(ws).non_public_markers()
    squeezed = re.sub(r"\W", "", folded)  # spaced out or punctuated, a marker is still a marker
    if any(
        m.lower() in text.lower()
        or (len(squeezed_m := re.sub(r"\W", "", _fold(m))) >= 6 and squeezed_m in squeezed)
        for m in markers
    ):
        reasons.add("non_public")
    if internal_text:
        hidden = _shingles(internal_text) - _shingles(public_text) - _shingles(own_text)
        hidden -= _shingles(published)
        if hidden & _shingles(text):
            reasons.add("non_public")

    # A note is checked whole, so a short one (shorter than a shingle) cannot slip through.
    outgoing = _words(text)
    allowed_words = _words(public_text) + _words(own_text) + _words(published)
    for note in notes:
        sequence = _words(note)
        if (
            len(sequence) >= MIN_NOTE_WORDS
            and _contains(outgoing, sequence)
            and not _contains(allowed_words, sequence)
        ):
            reasons.add("non_public")

    # No exemption for a business that publishes the platform name: one mention in its knowledge
    # must not switch the rule off, and a refusal only becomes a hand-over to a person.
    named = _PLATFORM_SQUEEZED in re.sub(r"[\W_]", "", folded)
    if not platform_itself and named and _PLAN_TALK.search(folded):
        reasons.add("platform_plan")

    # No exemption for a business that publishes one of these links either, for the same reason.
    if _WINDOW_LINK.search(text):
        reasons.add("window_link")

    if _CREDENTIAL.search(text):
        reasons.add("credential")
    return EgressVerdict(not reasons, tuple(sorted(reasons)))


def _taken_from_a_customer(ws: Workspace, text: str) -> bool:
    """An e-mail or a long identifier a customer wrote, which the business does not already
    publish. In public knowledge it would become something the assistant may tell anyone."""
    mails = {m.lower() for m in _EMAIL.findall(text)}
    runs = {d for d in _digit_runs(_mask_dates_and_money(text)) if len(d) >= 8}
    if not mails and not runs:
        return False
    published = _normalize(_knowledge_texts(ws)[0])
    mails -= {m.lower() for m in _EMAIL.findall(published)}
    runs -= set(_digit_runs(published))
    contacts = ws.root / "contacts"
    if not contacts.is_dir():
        return False
    for directory in contacts.iterdir():
        try:
            key = ContactKey.parse(directory.name)
        except InvalidContactKey:
            continue
        facts = " ".join(f.value for f in Card.load(ws, key).facts())
        theirs = _normalize(f"{_own_text(ws, key)} {facts}")
        if mails & {m.lower() for m in _EMAIL.findall(theirs)} or runs & set(_digit_runs(theirs)):
            return True
    return False


def check_knowledge(ws: Workspace, text: str, *, public: bool) -> EgressVerdict:
    """What may enter the knowledge base from a proposal of the console model.

    A number in public knowledge becomes one the assistant may tell customers, so no number of a
    customer or of the team is accepted, in any file; a customer's name is refused in public ones.
    """
    reasons: set[str] = set()
    text = _normalize(text)
    numbers, names = _other_contacts(ws, None)
    for digits in _digit_runs(text):
        canonical = _canonical(digits)
        if any(_same_person(canonical, n) for n in numbers):
            reasons.add("other_contact")
    only_digits = re.sub(r"[^0-9]", "", text)
    for number in numbers:
        if len(number) < 10:
            continue
        national = number[2:] if number.startswith("55") and len(number) >= 12 else number
        forms = {number, national, national[:2] + national[-8:]}
        if any(form in only_digits for form in forms if len(form) >= 10):
            reasons.add("other_contact")
    if public:
        folded = _fold(text)
        if any(re.search(r"\b" + re.escape(_fold(name)) + r"\b", folded) for name in names):
            reasons.add("other_contact")
        if _taken_from_a_customer(ws, text):
            reasons.add("personal_data")
    if _CREDENTIAL.search(text):
        reasons.add("credential")
    return EgressVerdict(not reasons, tuple(sorted(reasons)))
