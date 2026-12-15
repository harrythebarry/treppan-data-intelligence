# The build harness

How the agents that build this repo are defined, run and costed. The layout follows the eight parts Google Research's
Harness² names for an agent's setup. Harness² does not publish its file formats, so these are Markdown with a YAML
header.

| Harness² part | Here | What it holds |
|---|---|---|
| System prompt | `system-prompt.md` | What every agent is told first: the job, how to work, how to report |
| Guardrails | `guardrails.md` | Rules no agent may break: secrets, production, sends, model calls, ownership, git |
| Memory | `memory/` | Facts every agent needs (`project.md`), the kernel's API for module authors (`kernel-api.md`, written by `kernel`), and lessons from earlier waves (`lessons.md`) |
| Tool guidance | `tool-guidance.md` | The commands that work here: Python, Node, Postgres, ports, tests |
| Subagents | `subagents/<id>.md` | One definition per agent: model, wave, dependencies, owned paths, budget, acceptance, brief |
| Skills | `skills/` | Step-by-step recipes agents reuse: adding a module, adding a route, writing an HTTP repository |
| Scripts | `scripts/` | `render_map.py` (draws `map.html`), `ledger.py` (records a run), `gate.py` (checks a wave) |
| Plugins | `plugins/` | Checks run around an agent: `ownership_check.py` (did it write outside its paths?) |

`budget.yaml` holds prices, per-agent budgets and the cap. `runs/ledger.json` holds what each run actually used.
`map.html` is the picture: agents by wave, who depends on whom, model, budget against actual, and cost.

## Running an agent

The orchestrator launches an agent with its model and this prompt:

> Read `harness/system-prompt.md`, `harness/guardrails.md`, `harness/tool-guidance.md`, `harness/memory/project.md`,
> `harness/memory/lessons.md`, then your definition `harness/subagents/<id>.md`. Do what the definition says.

After it reports back:

```bash
P=engine/.venv/bin/python   # the harness scripts need PyYAML
$P harness/scripts/ledger.py record <id> --transcript <the agent's transcript> --status done   # measured cost
$P harness/plugins/ownership_check.py <wave>
$P harness/scripts/gate.py <wave>        # runs each agent's acceptance commands
$P harness/scripts/render_map.py          # redraws harness/map.html
```

A wave starts only after the wave before it passes `gate.py` and is committed.

## Improving the harness

After each wave the orchestrator writes what went wrong or was learnt into `memory/lessons.md` and, where a rule would
have prevented it, into `guardrails.md` or a skill. The model stays the same; the files around it get better.
