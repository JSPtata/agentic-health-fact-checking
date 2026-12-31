"""Resolve phrases such as "get that in" from the previous sentence, without rewriting the claim."""
import re

PRONOUNS = {"it", "that", "this", "them", "these", "those", "one"}
FILLER = PRONOUNS | {"get", "do", "have", "take", "make", "keep", "try", "in", "out", "on", "up", "down", "the", "a"}
NOT_SUBJECT = PRONOUNS | {"there", "he", "she", "they", "you", "we", "i", "what", "which", "who", "statement",
                          "thing", "point", "number", "some", "people", "everything", "nothing", "the", "a", "an"}
# Words that carry the direction or the chat, not the measurable topic.
CHAT = {"hamper", "hampers", "affect", "affects", "improve", "improves", "boost", "boosts", "increase", "reduce",
        "help", "helps", "with", "your", "my", "our", "the", "a", "an", "also", "going", "to", "be", "it", "of"}


def words(text):
    return re.findall(r"[a-z']+", (text or "").casefold())


def referential(phrase):
    found = set(words(phrase))
    return bool(found & PRONOUNS) and found <= FILLER


def resolve(claim, passage):
    """Return the referent only if the preceding sentence names one plain subject."""
    phrase = " ".join((claim.get("exposure") or "").split())
    if not referential(phrase):
        return None
    text = " ".join(passage.split())
    start = text.find(" ".join(claim["claim_text"].split()))
    inside = " ".join(claim["claim_text"].split()).find(phrase)
    if start < 0 or inside < 0:
        return None
    before = re.split(r"(?<=[.!?])\s+", text[:start + inside])
    if len(before) < 2:
        return None
    quote = before[-2]
    match = re.match(r"([A-Za-z][A-Za-z-]*(?: [a-z][a-z-]*)?) (?:is|are|matters?)\b", quote)
    if not match or set(words(match[1])) & NOT_SUBJECT:
        return None
    return {"phrase": phrase, "resolved_to": match[1], "quote": quote}


def core_outcome(outcome):
    return " ".join(w for w in words(outcome) if w not in CHAT)


def exposure_concepts(claim):
    ref = claim.get("reference")
    if not ref:
        return []
    subject = ref["resolved_to"].lower()
    timed = re.search(r"\b(?:hours?|minutes?)\b", claim.get("context") or "", re.I)
    return [subject] + ([subject + " duration"] if timed else [])


STRONGER = re.compile(r"\b(?:optim|maximi[sz]|ideal)[a-z]*", re.I)


NEGATED = re.compile(r"\b(?:no|not(?! only)|cannot|never|lacks?|insufficient|unclear|unknown|whether)\b", re.I)
UNPROVEN = re.compile(r"\b(?:not (?:been )?(?:established|shown|demonstrated)|unclear|unknown|uncertain)\b", re.I)


def measured_score(claim, text):
    """Ranking hint only: does the abstract report data linking this exposure and outcome?"""
    exposure = exposure_concepts(claim) or [w for w in words(claim.get("exposure")) if w not in CHAT | FILLER]
    outcome = [w[:6] for w in core_outcome(claim.get("outcome")).split() if len(w) > 3]
    low = text.casefold()
    if not outcome or not any(e.split()[0][:5] in low for e in exposure):
        return 0
    finding = r"associat|effects? of|increas|decreas|reduc|improv|\brise\b|odds ratio|\bp ?[<=]|\d ?%"
    if not any(any(o in s for o in outcome) and re.search(finding, s) for s in re.split(r"(?<=[.!?])\s+", low)):
        return 0
    data = re.search(r"\b(?:results|findings|participants|datasets?|longitudinal data|we (?:examine|find|show|use|analy))", low)
    timed = re.search(r"\b(?:hours?|minutes?)\b", claim.get("context") or "", re.I) and re.search(r"\bhours?\b|duration", low)
    return 2 + bool(data) + bool(timed)


def unstated_strength(claim_text, texts):
    """Strength words used by a draft that the speaker never said."""
    said = {w.casefold() for w in STRONGER.findall(claim_text)}
    found = set()
    for text in texts:
        for clause in re.split(r"[.;,!?]|\bbut\b", text or ""):
            for match in STRONGER.finditer(clause):
                if not (NEGATED.search(clause[:match.start()]) or UNPROVEN.search(clause[match.end():])):
                    found.add(match[0].casefold())
    return sorted(found - said)


def guidance(claim):
    note = (" Keep the speaker's wording and strength. Never restate the claim as optimal, ideal or maximizing "
            "anything unless the claim itself says so.")
    ref = claim.get("reference")
    if ref:
        note += (f' In the claim, "{ref["phrase"]}" refers to "{ref["resolved_to"]}" (from the transcript: '
                 f'"{ref["quote"]}"). This explains the wording only; do not rewrite the claim.')
    return note
