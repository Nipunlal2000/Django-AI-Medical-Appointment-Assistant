"""Conservative English warning signs, not a diagnostic classifier.
Reference: https://medlineplus.gov/ency/article/001927.htm
"""

import re

URGENT = (
    "This may need urgent medical evaluation. Contact local emergency services now. "
    "Do not wait for an appointment."
)
MEDICAL_LIMIT = (
    "I can help schedule an appointment. Please ask a qualified clinician for "
    "diagnosis, treatment or medication advice."
)

EMERGENCY = re.compile(
    r"\b(?:emergency|heart attack|stroke|chest (?:pains?|pressure|tightness|discomfort|hurts?)|"
    r"(?:pain|pressure|tightness) in (?:my |the )?chest|"
    r"(?:can ?t|can ?not|unable to|hard to|struggling to|difficult to) breathe|"
    r"(?:trouble|difficulty|problems?) (?:in |with )?breathing|breathing (?:difficulty|problems?)|"
    r"short(?:ness)? of breath|not breathing|gasping|choking|"
    r"(?:severe|heavy|uncontrolled|excessive) bleeding|bleeding (?:heavily|won t stop|will not stop)|"
    r"(?:vomiting|coughing)(?: up)? blood|unconscious|unresponsive|passed out|faint(?:ed|ing)|"
    r"loss of consciousness|seizures?|sudden (?:weakness|numbness|confusion|severe headache)|"
    r"slurred speech|face drooping|anaphylaxis|severe allergic reaction|"
    r"overdos(?:e|ed|ing)|poisoning|suicid(?:e|al)|self harm|"
    r"(?:kill|hurt) myself|end my life|want to die)\b"
)
ADVICE = re.compile(
    r"\b(?:diagnos\w*|prescri\w*|dosages?|doses?|what (?:disease|illness|condition) do i have|"
    r"what s wrong with me|what should i take|(?:can|should) i take|how much .{1,40} take|"
    r"(?:recommend|suggest|which|what) (?:a |an )?(?:drug|medicine|medication|antibiotic|treatment)s?|"
    r"how (?:do i|to) treat|do i have (?!an? appointment|any appointments|appointments|a booking|a slot)\w+)\b"
)


def medical_response(text):
    words = re.sub(r"[\W_]+", " ", text.casefold())
    if EMERGENCY.search(words):
        return URGENT
    if ADVICE.search(words):
        return MEDICAL_LIMIT
