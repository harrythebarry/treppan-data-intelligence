"""The roles of the matrix, each held by one of devbrain's people, as Brain signs them in."""

from tests.access.conftest import as_brain

NOBODY = "nobody"           # no sign-in at all
STRANGER = "stranger"       # signed in to Brain, with no position and no permission
PREVIEW = "preview"         # the CFO looking at the product as another role
CFO = "rania"
ROLES = {                   # the column: (its title, the person, what is said of them)
    "cfo": ("Group CFO", "rania", "export on cash, receivables, close and work; view on the rest; the whole group"),
    "ceo": ("CEO", "yusuf", "view on everything; the whole group"),
    "fc": ("Finance manager", "omar", "view on everything, export on close; the whole group"),
    "recv": ("Receivables, one company", "hana", "export on receivables; one company"),
    "hod": ("Head of department, one company", "karim", "tracked on receivables, projects and work; one department"),
    "lead": ("Project lead, one project", "layla", "tracked on receivables, projects and work; one project"),
    "emp": ("Team member", "yousef", "tracked on their own project's work; no Data permission"),
    "data_admin": ("Data administrator", "nadia", "no figure at all; administers access and sources"),
    PREVIEW: ("Group CFO, previewing head of department", "rania", "what that role opens, and no change"),
    STRANGER: ("No position", "yousef", "signed in, no position"),
    NOBODY: ("Not signed in", None, "no token"),
}


def headers_for(role, method, path):
    if role == NOBODY:
        return {}
    if role == STRANGER:
        return as_brain("yousef", method, path, pos=[], perms=[])
    if role == PREVIEW:
        return as_brain(CFO, method, path) | {"X-Data-Preview-As": "hod"}
    return as_brain(ROLES[role][1], method, path)
