"""The rules that decide a verdict. Code only: nothing in this file reads what a model wrote.

A case is a list of checks. A check says what was looked at, its own verdict, and, when its words hold a figure, that
they do (`figure`), so that they are left out for somebody who may not see it."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass

SUPPORTED, NOT_YET, CONTRADICTED, CANNOT_CHECK = "supported", "not_yet", "contradicted", "cannot_check"
VERDICTS = (SUPPORTED, NOT_YET, CONTRADICTED, CANNOT_CHECK)
WORDS = {SUPPORTED: "Supported", NOT_YET: "Not yet supported", CONTRADICTED: "Contradicted",
         CANNOT_CHECK: "Cannot be checked"}
# What the claim checker says (app/claims.py VERDICTS), in the app's four. "Partly" is not supported yet; a question
# ("why did it fall") is no statement to support.
FROM_CLAIM = {"supported": SUPPORTED, "contradicted": CONTRADICTED, "partly_supported": NOT_YET,
              "inconclusive": NOT_YET, "explained": CANNOT_CHECK, "not_testable": CANNOT_CHECK}


@dataclass(frozen=True)
class Check:
    about: str              # figure | mail | documents | meeting | whatsapp | bank ... | description
    verdict: str
    text: str
    figure: bool = False

    def stored(self) -> dict:
        return asdict(self)


def overall(checks: Iterable[Check]) -> str:
    """One thing against it contradicts it. It is supported only when everything named was checked and found; with
    something still missing, or a place that cannot be searched, it is not yet supported."""
    said = {c.verdict for c in checks}
    if CONTRADICTED in said:
        return CONTRADICTED
    if said <= {CANNOT_CHECK}:
        return CANNOT_CHECK
    return SUPPORTED if said == {SUPPORTED} else NOT_YET


def of_figure(verdicts: list[str], done: bool = False) -> str:
    """From what the loads said of a task's figure, newest first (met, not_met, under_review). While the task is worked
    on, the target is reached only when two loads agree. Once it is `done`, one load after it was raised is enough: the
    rule Brain is told by (tasks/verify.py), so that no two pages differ."""
    if not verdicts or verdicts[0] == "under_review":
        return CANNOT_CHECK
    if verdicts[0] == "not_met":
        return CONTRADICTED
    return SUPPORTED if done or (len(verdicts) > 1 and verdicts[1] == "met") else NOT_YET


def names_another(words: str, verdict: str) -> bool:
    """Whether words (a model's explanation) name a verdict other than the one the code reached."""
    lowered = f" {words.casefold()} "
    if verdict != NOT_YET and "not yet supported" in lowered:
        return True
    rest = lowered.replace("not yet supported", " ")
    for other, named in ((CONTRADICTED, ("contradicted", "contradicts", "not supported", "unsupported")),
                         (SUPPORTED, ("supported", "is true", "is correct")),
                         (CANNOT_CHECK, ("cannot be checked", "cannot be tested"))):
        if other != verdict and any(w in rest for w in named):
            return True
    return False
