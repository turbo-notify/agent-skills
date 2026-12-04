"""Whether a customer's messages only close the conversation, so that saying nothing is fair.

A thumbs up, an "ok" or a "thanks" at the end of a chat asks for nothing. Answering it adds noise,
and handing the customer to a person over it is worse: the assistant goes silent for that customer
until someone resumes. So the model may decide that nothing needs to be said (``no_reply_needed``),
but it cannot silence a customer on its own say-so. This is the guard that runs before the helper
honours that decision. It is a closed list, not a guess about meaning, so a question can never pass.

The rule, for every message the customer has not been answered yet:

1. it is at most ``MAX_CHARS`` characters long;
2. it has no question mark in any script, and no digit (a number is content);
3. every word in it (letters only, accents and case folded, a letter repeated three or more times
   shortened, so "obrigadooo" and "okkk" count) is in a fixed list of Portuguese and English
   thanks, acknowledgements and the small words around them, with at most ``MAX_WORDS`` words, and
   at least one of them is a thanks or an acknowledgement itself, or two of them make a closing
   phrase ("era isso", "that's all");
4. a message with no words at all passes only when it holds an emoji or a symbol (a thumbs up).

A greeting ("oi", "bom dia"), a yes or a no, an offer accepted ("pode", "sim"), a request and every
other language are not in the list, so they are answered or handed over as before. Whether an "ok"
accepts something the assistant offered is the model's judgment: the contract tells it to answer
then, and this list cannot tell the two apart.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

MAX_CHARS = 60
MAX_WORDS = 8

#: A question in any script. Checked on the text as written and after Unicode normalization.
_QUESTION_MARKS = frozenset("?¿？؟❓❔⁇⁈‽")

#: Words that thank or acknowledge. Folded: lower case, no accents.
ANCHORS = frozenset(
    """
    ok okay okey blz beleza certo certinho combinado entendi entendido perfeito perfeita otimo
    otima show top legal bacana joia massa valeu vlw obrigado obrigada obrigadinho obrigadao obg
    obgd brigado brigada agradeco agradecido agradecida grato grata fechado tranquilo tchau flw
    falou abraco abracos
    thanks thank thx thnx ty tysm cheers great perfect awesome cool nice alright noted understood
    appreciate appreciated bye goodbye cya
    """.split()
)
#: Small words that may stand next to them. None carries a question or a request.
FILLERS = frozenset(
    """
    muito demais bom bem viu ata ah pela pelo pelas pelos ajuda atencao informacao informacoes
    tempo rapidez resposta retorno gentileza simpatia paciencia atendimento era so isso isto ate
    logo mais um uma ta tah e a o mil voce voces vc vcs
    you so much very a lot big thats all it got sounds good for your the help time info
    information answer reply response quick quickly again see later soon really truly just is was
    been that needed i
    """.split()
)
#: Two words that close a conversation together, though neither does alone.
PHRASES = frozenset(
    {
        ("era", "isso"),
        ("e", "isso"),
        ("so", "isso"),
        ("tudo", "certo"),
        ("ta", "bom"),
        ("ate", "logo"),
        ("ate", "mais"),
        ("thats", "all"),
        ("thats", "it"),
        ("got", "it"),
        ("sounds", "good"),
        ("all", "good"),
        ("see", "you"),
    }
)
_ALLOWED = ANCHORS | FILLERS | {word for pair in PHRASES for word in pair}

#: What a thanks is for ("thank you for your message", "obrigado pela resposta"). Removed before
#: the words are checked, so the noun inside never has to be an allowed word of its own: that would
#: let "message me" pass. Pure noise: it closes nothing alone.
_THANKS_FOR = re.compile(
    r"\bfor (?:your|the|this|ur|ya) (?:quick |fast |prompt )?(?:message|messages|msg|reply|response"
    r"|answer|email|mail|text)\b"
    r"|\bfor (?:getting back|reaching out|contacting us|contacting|writing|replying|answering"
    r"|responding)(?: to me)?(?: so (?:quickly|fast|soon))?\b"
    r"|\bpe(?:la|lo)s? (?:sua |seu |a |o )?(?:mensagem|mensagens|msg|resposta|retorno|contato)\b"
    r"|\bpor (?:entrar em contato|responder|retornar|escrever)\b"
    # what an automatic reply promises ("we will get back to you shortly"): nothing to answer
    r"|\bwe(?: will|ll) (?:get back to you|reply|respond|be in touch|contact you|answer)"
    r"(?: to you)?(?: as soon as (?:possible|we can)| shortly| soon| asap)?\b"
    r"|\b(?:retornaremos|responderemos|entraremos em contato|retorno em breve)(?: com voce)?"
    r"(?: o mais breve possivel| em breve| logo)?\b"
)
#: Answers to a thanks that close the exchange themselves ("you're welcome", "de nada").
_WELCOME = re.compile(
    r"\byoure welcome\b|\byou are welcome\b|\bno (?:problem|worries)\b|\bmy pleasure\b"
    r"|\banytime\b|\bde nada\b|\bdisponha\b|\bimagina\b|\bpor nada\b"
)
_LETTERS = re.compile(r"[^\W\d_]+", re.UNICODE)


def _normalize(text: str) -> str:
    """Compatibility forms folded, invisible characters gone, lower case, no accents."""
    kept = [ch for ch in unicodedata.normalize("NFKC", text) if unicodedata.category(ch) != "Cf"]
    decomposed = unicodedata.normalize("NFKD", "".join(kept).lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _variants(word: str) -> Iterable[str]:
    """The word, and the word with repeated letters shortened ("obrigadooo", "okkk", "coool")."""
    yield word
    yield re.sub(r"(.)\1{2,}", r"\1\1", word)
    yield re.sub(r"(.)\1{2,}", r"\1", word)
    yield re.sub(r"(.)\1+", r"\1", word)


def _known(word: str) -> str | None:
    return next((v for v in _variants(word) if v in _ALLOWED), None)


#: "viu" closes a thanks ("valeu, viu"), but "você viu isso" asks, with or without the mark.
_SEEN_BY = frozenset({"voce", "voces", "vc", "vcs"})
_SEEN_WHAT = frozenset({"isso", "isto", "o", "a", "os", "as"})


def _asks_if_seen(words: list[str]) -> bool:
    for index, word in enumerate(words):
        if word != "viu":
            continue
        if index and words[index - 1] in _SEEN_BY:
            return True
        if index + 1 < len(words) and words[index + 1] in _SEEN_WHAT:
            return True
    return False


def is_closing(text: str) -> bool:
    """True when ``text`` is a thanks or an acknowledgement and nothing else."""
    raw = text.strip()
    if not raw or len(raw) > MAX_CHARS:
        return False
    folded = _normalize(raw)
    if any(ch in _QUESTION_MARKS for ch in raw + folded):
        return False
    if any(ch.isnumeric() for ch in folded):
        return False
    folded = folded.replace("'", "").replace("’", "")
    folded = _THANKS_FOR.sub(" ", folded)
    welcomed = _WELCOME.search(folded) is not None
    folded = _WELCOME.sub(" ", folded)
    letters = _LETTERS.findall(folded)
    if not letters and welcomed:
        return True
    if not letters:
        # no words: a thumbs up, folded hands, a heart. Punctuation alone says nothing.
        return any(unicodedata.category(ch) in ("So", "Sk") for ch in raw)
    if len(letters) > MAX_WORDS:
        return False
    words = [_known(word) for word in letters]
    if any(word is None for word in words):
        return False
    known = [word for word in words if word is not None]
    if _asks_if_seen(known):
        return False
    pairs = {(a, b) for a, b in zip(known, known[1:])}
    return any(word in ANCHORS for word in known) or bool(pairs & PHRASES)


def plainly_not_asking(texts: Iterable[str]) -> bool:
    """True when every message was read and none has a question mark. It says nothing about what
    they mean: it only decides whether a fixed line may leave out "tell me more"."""
    messages = list(texts)
    return bool(messages) and not any(ch in _QUESTION_MARKS for text in messages for ch in text)


_GOODBYE = re.compile(
    r"\b(ate (mais|logo|breve|depois|a proxima|amanha)|tchau|bom (fim de semana|dia pra voce)"
    r"|no aguardo|vou (aguardar|esperar)|depois (eu )?falo|bye|goodbye|see (you|ya)"
    r"|talk (to you )?(soon|later)|have a (good|great|nice) (one|day|weekend|evening))\b"
)


def said_goodbye(texts: Iterable[str]) -> bool:
    """True when the customer said goodbye and asked nothing."""
    messages = list(texts)
    return plainly_not_asking(messages) and any(_GOODBYE.search(_normalize(t)) for t in messages)


def closes_conversation(texts: Iterable[str]) -> bool:
    """True when there is at least one message and every one of them is a closing."""
    messages = list(texts)
    return bool(messages) and all(is_closing(text) for text in messages)
