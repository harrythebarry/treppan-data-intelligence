"""What the finance ledger cannot answer. These get a plain refusal and supported questions."""

import re

DEFAULT_QUESTIONS = [
    "Which project should I worry about on cash?",
    "Where am I losing money this quarter?",
    "Which bank accounts have unreconciled transactions?",
]
PROJECTION = re.compile(r"open items|scheduled|13[- ]weeks?|thirteen weeks|projection", re.I)
BOUNDARIES = [
    ("forecast", re.compile(
        r"\b(forecast\w*|predict\w*|prediction|next (?:year|financial year|fiscal year)|"
        r"will (?:we|it|they|the \w+) (?:make|earn|lose|reach|hit|collect)|budget for next)\b",
        re.I),
     "I can't forecast or predict figures. The ledger holds what has happened, plus a "
     "projection of the next thirteen weeks from open instalments and unpaid vendor invoices."),
    ("valuation", re.compile(
        r"\b(valuations?|valu(?:e|ing) (?:the|our) (?:company|group|business|portfolio|land|"
        r"properties|property|assets?)|market value|fair value|apprais\w+|"
        r"what (?:is|are) .{0,40} worth)\b", re.I),
     "I can't value property, land or the business. The ledger records transactions and "
     "balances, not market or fair values."),
    ("tax_advice", re.compile(
        r"\b(tax advice|tax planning|tax[- ]efficient|(?:minimi[sz]e|reduce|lower|avoid) "
        r"(?:our |the |my )?(?:corporate )?(?:tax|vat)\b|should (?:we|i) (?:register|deregister|"
        r"claim|file) (?:for )?(?:vat|tax|corporate tax))", re.I),
     "I can't give tax advice. I can show VAT figures from the ledger: output and input VAT, "
     "returns and their status, and blocked refunds."),
    ("email", re.compile(r"\b(e-?mails?|inbox|mailbox|outlook|gmail)\b", re.I),
     "Mail is outside this finance application. I can answer questions about the ledger: "
     "cash, receivables, payables, profit and loss, projects, VAT and controls."),
]
UNSUPPORTED_WORDS = re.compile(
    r"[\[\]<>]|\bforecast|\bpredict|valuation|market value|tax advice|e-?mail", re.I)


def example_questions(examples=None):
    questions = [e["question"] for e in examples or [] if e.get("question")]
    return questions or DEFAULT_QUESTIONS.copy()


def supported_alternatives(options, examples=None):
    """Always leave a usable next step, without placeholders or unsupported topics."""
    valid = []
    for option in options or []:
        if UNSUPPORTED_WORDS.search(option) or not option.strip() or option in valid:
            continue
        valid.append(option)
    return valid[:3] or example_questions(examples)[:3]


def capability_boundary(question, examples=None):
    """Refuse forecasts, valuations, tax advice and mail before they can become SQL."""
    for name, pattern, message in BOUNDARIES:
        if not pattern.search(question):
            continue
        if name == "forecast" and PROJECTION.search(question):
            continue
        return {
            "intent": "unsupported", "resolved_question": question, "boundary": name,
            "clarification": message + " Here are questions I can answer.",
            "options": example_questions(examples)[:3],
        }
    return None
