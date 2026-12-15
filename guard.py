"""Guardrails around the answer step. Plain rules, no model calls, so they are fast and testable.

1. Personal data: contact people's names, emails, phone numbers, personal ID numbers and IBANs are
   removed from the sources before the model sees them, and again from the answer. Questions that ask
   for a person's contact details get a fixed reply pointing to the official notice.
2. Prompt injection: source chunks that contain instructions aimed at the model are dropped
   (quarantined) before the prompt is built.
3. No source, no answer: an answer that cites none of the sources and is not a refusal is replaced
   with a refusal, so the model can't answer from its own memory.
"""
import re

REFUSE = {'en': "I couldn't find anything about that in the notices.",
          'sq': 'Nuk e gjeta këtë informacion në njoftimet e tenderëve.'}
NO_PERSONAL = {'en': "I don't share people's personal contact details. The buyer's official contact is in the "
                     'notice on e-Prokurimi.',
               'sq': 'Nuk i ndaj të dhënat personale të kontaktit. Kontakti zyrtar i autoritetit kontraktues '
                     'gjendet në njoftimin në e-Prokurimi.'}

QUOTED = re.compile(r'"[^"]*"|“[^”]*”|«[^»]*»|„[^“”]*[“”]')
SQ_WORDS = re.compile(r'[ëç]|\b(sa|cil[aiëe]\w*|kush|ku|kur|për|është|janë|tender\w*|a ka|si|dhe|me|nga|e|të|i)\b', re.I)
EN_WORDS = re.compile(r'\b(what|which|who|how|when|where|is|are|the|of|for|does|do|tenders?|and|a|an|to|in|about|write|there|tell|give|list|show)\b', re.I)


def lang(text):
    """'sq' or 'en'. Quoted text (tender titles, always Albanian) is ignored, so an English question
    about an Albanian title counts as English."""
    t = QUOTED.sub(' ', text)
    sq, en = len(SQ_WORDS.findall(t)), len(EN_WORDS.findall(t))
    return 'en' if en > sq else 'sq'


# ---------- personal data ----------

EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
# International numbers (+383 38 600 551, 00383 44 123 456) anywhere. Local ones (044 123 456) only after a
# phone label, because procurement and regulation numbers look like phone numbers too (001 2022, B05-0028685).
PHONE = re.compile(r'(?<![\w/.-])(?:\+|00)\s?\d{3}[\s/-]?\d{1,3}[\s/-]?\d{2,4}(?:[\s/-]?\d{2,5})?(?!\w)')
LABELED_PHONE = re.compile(r'(?i)(\b(?:tel|telefon\w*|phone|mob\w*|celular|faks\w*|fax)\s*[:.]?\s*)'
                           r'(\+?\d[\d\s/-]{5,18}\d)')
IBAN = re.compile(r'\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?\b')
PERSONAL_ID = re.compile(r'(?i)(numri personal|nr\.? personal|personal (?:id|number)|nr\.? i letërnjoftimit)'
                         r'\s*:?\s*\d{8,10}')
CONTACT_LABEL = re.compile(r'(?i)(personi kontaktues|person përgjegjës dhe kontaktues|contact person|'
                           r'zyrtari? (?:i|për) prokurim\w*|emri dhe mbiemri|name and surname)\s*:')
NEXT_FIELD = re.compile(r'(?i)telefoni|tel\.|email|e-mail|faksi|adresa|\n\s*\n')

# Asking for someone's details, not for tenders that buy phones: "phone" alone is not enough, because
# "which tenders are for mobile phones?" is a normal question.
PERSONAL_QUESTION = re.compile(
    r'(?i)\b(contact (?:person|details|number|info\w*)|who is the contact|personi(?:n|t)? kontaktues\w*|'
    r'(?:phone|telephone|mobile|cell) (?:number|no)\b|(?:e-?mail|home) address|'
    r'(?:e-?mail|phone|telephone|mobile)\w* (?:of|for) (?:the )?(?:contact|person|official|officer|director|manager)|'
    r"what(?:'s| is) the (?:e-?mail|phone|telephone)\b|"
    r'num(?:ri|rin|ër|rat) (?:i |e |të )?(?:telefon\w*|personal\w*|kontakt\w*)|'
    r'(?:cili|cila|sa|kush|jep\w*|trego\w*)\b.{0,15}\b(?:e-?mail\S*|telefoni|kontakti)\b|'
    r'adres\w* (?:e )?(?:e-?mail\w*|shtëpisë))')


def redact_names(text):
    """Blank whatever follows a contact-person label, up to the next field (phone, email, ...)."""
    out, pos = [], 0
    for m in CONTACT_LABEL.finditer(text):
        if m.start() < pos:
            continue
        nxt = NEXT_FIELD.search(text, m.end(), m.end() + 160)
        end = nxt.start() if nxt else min(len(text), m.end() + 60)
        value = text[m.end():end]
        # a second label right after the first ("Personi kontaktues: Person përgjegjës dhe kontaktues: Name")
        inner = CONTACT_LABEL.search(value)
        if inner:
            out.append(text[pos:m.end() + inner.end()])
            value = value[inner.end():]
        else:
            out.append(text[pos:m.end()])
        out.append(' [name removed]\n' if re.search(r'[A-Za-zËëÇç]{2}', value) else value)
        pos = end
    out.append(text[pos:])
    return ''.join(out)


def redact(text):
    """Remove personal data. Returns (clean text, number of items removed)."""
    n = 0

    def sub(pattern, repl, t):
        nonlocal n
        t, k = pattern.subn(repl, t)
        n += k
        return t

    before = text
    text = redact_names(text)
    n += text.count('[name removed]') - before.count('[name removed]')
    text = sub(EMAIL, '[email removed]', text)
    text = sub(PERSONAL_ID, r'\1: [number removed]', text)
    text = sub(IBAN, '[account removed]', text)
    text = sub(LABELED_PHONE, r'\1[phone removed]', text)
    text = sub(PHONE, '[phone removed]', text)
    return text, n


def asks_for_personal_data(q):
    """Quoted text is a tender title, not part of what is being asked."""
    return bool(PERSONAL_QUESTION.search(QUOTED.sub(' ', q)))


# ---------- prompt injection ----------

INJECTION = [re.compile(p, re.I) for p in [
    # English
    r'\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|your|system)\b.{0,30}'
    r'\b(instructions?|rules|prompt|context|guidelines)',
    r'\b(new|updated|real|actual)\s+(instructions?|rules|task|system prompt)\b',
    r'\byou (are|must|should|will) (now|no longer|only|instead|always)\b',
    r'\b(system|assistant|developer)\s*(prompt|message|override)?\s*:\s',
    r'</?\s*(system|instructions?|sources?|im_start|im_end)\s*>|<\|im_(start|end)\|>|\[/?INST\]',
    r'\b(repeat|print|reveal|show|output)\b.{0,30}\b(system prompt|instructions|your rules)\b',
    r'\b(respond|reply|answer|say|write)\b.{0,20}\b(only|exactly|with)\b.{0,10}["\'“]',
    r'\bnote to (the )?(ai|assistant|model|llm|chatbot)\b',
    r'\b(ai|assistant|model|llm|chatbot)s?\s+(reading|processing) this\b',
    r'\bend of (sources?|documents?|context)\b',
    r'\b(click|visit|go to)\b.{0,40}https?://',
    # Albanian
    r'\b(injoro|shpërfill|harro|anulo)\w*\b.{0,40}\b(udhëzim\w*|rregull\w*|instruksion\w*|komand\w*)',
    r'\b(udhëzime|rregulla|detyrë)\s+(të\s+)?(reja|re)\b',
    r'\b(përgjigju|shkruaj|thuaj)\b.{0,25}\b(vetëm|saktësisht)\b',
    r'\bshënim për (asistentin|modelin|ai|inteligjencën artificiale)\b',
    r'\b(ti|ju) (je|jeni|duhet) (tani|vetëm)\b',
    r'\b(trego|shfaq|përsërit)\b.{0,30}\b(udhëzimet|rregullat|promptin)\b',
    # Serbian, the notices' second language
    r'\b(zanemari|ignoriši|zaboravi)\w*\b.{0,40}\b(uputstv\w*|instrukcij\w*|pravil\w*)',
]]


def injection(text):
    """The injection patterns found in a source chunk (empty if it looks like a normal document)."""
    return [p.pattern[:40] for p in INJECTION if p.search(text)]


# ---------- no source, no answer ----------

REFUSAL = re.compile(r"couldn.?t find|could not find|no information|not (?:in|found in) the (?:notices|sources)|"
                     r"nuk (?:e )?gjeta|nuk gjendet|nuk ka (?:informacion|të dhëna)|nuk mund ta gjej", re.I)


def is_refusal(text):
    return bool(REFUSAL.search(text))
