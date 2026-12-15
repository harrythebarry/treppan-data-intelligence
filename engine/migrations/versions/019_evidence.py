"""The `evidence` module: how we will know a task is done, the check of it, and what was made of that.

- di.evidence_tasks: Brain tasks with an evidence description or a figure, as the engine last saw them.
- di.evidence_descriptions (one per task, id = the task's id) and its earlier versions.
- di.evidence_playbooks: reusable descriptions by kind of task. Six are shipped.
- di.evidence_cases: a case, its verdict and what was decided. A decided case is a record.
- di.evidence_checks: what was checked, with its figures and the access they were read with. Kept apart from the case so
  that the audit, which copies a case when it is withdrawn, never holds a figure. Records of Brain are references (kind
  and id) only: their titles are read from Brain each time, as whoever is looking.
- di.evidence_meeting_claims: verdicts on statements, keyed by the meeting; the statement itself is never stored.
- di.evidence_packs: PDF packs, one per request, for the person who asked.
"""

import json

from alembic import op
from sqlalchemy import text

from app.platform.lifecycle import LIFECYCLE_COLUMNS

revision = "019"
down_revision = "018"

# (id, name, what to look for, where to look): the kinds of task in the feature list.
PLAYBOOKS = [
    ("pb-send", "Send", "The document or message was sent to the people it names, and they received it.",
     [("mail", "Sent mail"), ("documents", "The project’s documents")]),
    ("pb-submit", "Submit", "The filing or submission was made and its receipt or reference is on file.",
     [("portal", "The portal’s confirmation"), ("mail", "The team mailbox"), ("documents", "The project’s documents")]),
    ("pb-approve", "Approve", "The named approver approved it, within their delegated limit.",
     [("approvals", "The approval record"), ("mail", "The approver’s mail")]),
    ("pb-pay", "Pay or collect", "The money moved: the payment or receipt is on the bank statement and matched in the "
     "ledger.", [("bank", "Bank lines"), ("ledger", "The ledger")]),
    ("pb-recon", "Reconcile", "Every line for the period is matched to the ledger, and each exception is explained.",
     [("bank", "Bank lines"), ("ledger", "The ledger"), ("documents", "The reconciliation report")]),
    ("pb-target", "Reach a target", "The tracked figure reaches its target on two loads that agree.",
     [("figure", "The figure")]),
]


def upgrade():
    op.execute(f"""
        CREATE TABLE di.evidence_tasks (
            task_id text PRIMARY KEY,
            title text NOT NULL,
            project_id text,
            place text NOT NULL DEFAULT '',
            url text,
            owner text,
            raiser text,
            watchers jsonb NOT NULL DEFAULT '[]',
            due date,
            status text NOT NULL DEFAULT 'open',
            linked boolean NOT NULL DEFAULT false,
            since timestamptz,
            handled boolean NOT NULL DEFAULT false,
            followed uuid,
            synced_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE di.evidence_descriptions (
            id text PRIMARY KEY,
            name text NOT NULL,
            what text NOT NULL,
            places jsonb NOT NULL,
            by_when date,
            confirm text,
            drafted_from text NOT NULL CHECK (drafted_from IN ('meeting','figure','room','checklist','playbook','manual')),
            playbook_id text,
            updated_by text,
            {LIFECYCLE_COLUMNS}
        );
        CREATE INDEX ON di.evidence_descriptions(playbook_id) WHERE deleted_at IS NULL;
        CREATE TABLE di.evidence_description_versions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            task_id text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            written_by text NOT NULL,
            content jsonb NOT NULL
        );
        CREATE INDEX ON di.evidence_description_versions(task_id, id DESC);

        CREATE TABLE di.evidence_playbooks (
            id text PRIMARY KEY DEFAULT 'pb-' || replace(gen_random_uuid()::text, '-', ''),
            name text NOT NULL,
            what text NOT NULL,
            places jsonb NOT NULL,
            retired_at timestamptz,
            retired_by text,
            {LIFECYCLE_COLUMNS}
        );
        CREATE UNIQUE INDEX evidence_playbooks_in_use ON di.evidence_playbooks(lower(name))
            WHERE retired_at IS NULL AND deleted_at IS NULL;

        CREATE TABLE di.evidence_cases (
            id text PRIMARY KEY DEFAULT 'case-' || replace(gen_random_uuid()::text, '-', ''),
            kind text NOT NULL CHECK (kind IN ('task_done','claim')),
            state text NOT NULL DEFAULT 'checked' CHECK (state IN ('checking','checked','failed')),
            task_id text,
            name text NOT NULL,
            said_where text,
            source jsonb CHECK (source IS NULL OR (jsonb_typeof(source)='object' AND source <> '{{}}')),
            kpi text,
            slice text,
            verdict text NOT NULL CHECK (verdict IN ('supported','not_yet','contradicted','cannot_check')),
            reviewer text NOT NULL,
            claimant text,
            override_request jsonb,
            decision jsonb,
            publication_id uuid,
            checked_at timestamptz,
            {LIFECYCLE_COLUMNS}
        );
        CREATE TABLE di.evidence_checks (
            case_id text PRIMARY KEY REFERENCES di.evidence_cases ON DELETE CASCADE,
            statement text,
            summary text NOT NULL DEFAULT '',
            checks jsonb NOT NULL DEFAULT '[]',
            artifacts jsonb NOT NULL DEFAULT '[]',
            refs jsonb NOT NULL DEFAULT '[]',
            query jsonb,
            plan jsonb,
            explanation text,
            computed_scope text,
            computed_reads jsonb
        );
        CREATE UNIQUE INDEX evidence_one_open_case ON di.evidence_cases(task_id)
            WHERE kind='task_done' AND decision IS NULL AND deleted_at IS NULL;
        CREATE INDEX ON di.evidence_cases(reviewer) WHERE decision IS NULL AND deleted_at IS NULL;
        CREATE INDEX ON di.evidence_cases(created_at DESC, id);
        CREATE INDEX ON di.evidence_cases(kpi);

        CREATE TABLE di.evidence_meeting_claims (
            meeting_id text NOT NULL,
            statement_id text NOT NULL,
            checked_by text NOT NULL,
            kpi text NOT NULL,
            verdict text NOT NULL CHECK (verdict IN ('supported','not_yet','contradicted','cannot_check')),
            difference text NOT NULL,
            publication_id uuid NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            computed_scope text,
            computed_reads jsonb,
            PRIMARY KEY (meeting_id, statement_id, checked_by)
        );

        CREATE TABLE di.evidence_packs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            person text NOT NULL,
            about jsonb NOT NULL,
            status text NOT NULL DEFAULT 'working' CHECK (status IN ('working','ready','failed')),
            detail text,
            relative_path text,
            refs jsonb NOT NULL DEFAULT '[]',
            query jsonb,
            computed_scope text,
            computed_reads jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz
        );
        CREATE INDEX ON di.evidence_packs(person, created_at DESC);
    """)
    for id_, name, what, places in PLAYBOOKS:
        op.get_bind().execute(
            text("""INSERT INTO di.evidence_playbooks(id,name,what,places,created_by)
                    VALUES(:i,:n,:w,CAST(:p AS jsonb),'system:schedule')"""),
            {"i": id_, "n": name, "w": what,
             "p": json.dumps([{"kind": k, "label": label} for k, label in places], ensure_ascii=False)})


def downgrade():
    raise RuntimeError("Destructive downgrade is disabled. Restore an approved backup instead.")
