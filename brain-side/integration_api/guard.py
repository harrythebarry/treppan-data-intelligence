"""No figure in words that leave the engine (ARCHITECTURE section 5). Brain checks again what it is asked to store
or send, so a figure cannot reach a task or a notification even if the engine's own guard were bypassed.

The rule is the app's `hasFigure` (`web/src/features/data/access.ts`): any digit is a figure. Python's `\\d`
also counts other scripts' digits (Arabic-Indic), which is stricter, not looser.
"""

from __future__ import annotations

import re

_DIGIT = re.compile(r"\d")


def has_figure(text: str | None) -> bool:
    return bool(text) and bool(_DIGIT.search(text))
