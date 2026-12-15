# Configuring a source

How to register a further source of data (an ERP export, a bank, a property or hotel system), from the first
conversation to the first load being activated. The connector portal is Integrations in the app; Admin holds the
mappings, sign-off, loads and schedule. The portal refuses by default, so the first section is what the server's
operator must set.

## 1. What the operator sets (once per server)

| Setting | Meaning |
|---|---|
| `CONNECTOR_ROOT` | The one mounted folder. Every folder a connection names, and every file collected from SFTP, is inside it. A path that leaves it, including through a symlink or `..`, is refused (`path_outside_root`). Production will not start without it. |
| `CONNECTOR_ALLOWED_HOSTS` | JSON list of the host names the server may connect to. A name, or `name:port` to allow that port only. Anything else is refused (`host_not_allowed`). Empty means no network host at all. |
| `CONNECTOR_HOST_KEYS` | JSON object, host name to the pinned SSH host key: an OpenSSH public key line (`ssh-ed25519 AAAA...`) or a fingerprint (`SHA256:...`). An SFTP host with no pin is refused (`host_key_missing`); a host whose key is not the pin is refused (`host_key_mismatch`) before any password or key is sent. Production will not start with a listed host that has no pin. |
| `CONNECTOR_ENABLED_TYPES` | JSON list of connector types switched on beyond the file and SFTP ones. In production only `extract_folder`, `sftp_extracts` and `bank_sftp` are on; any other type answers `connector_off` until listed here. Outside production every type is on. |
| `INTEGRATION_SECRET_KEY` | Encrypts stored passwords and keys. They are never returned, logged or put in an error. |

A name is resolved once; the connection goes to the address that was checked, and an address that is link-local,
multicast or unspecified is refused (`address_refused`). HTTP addresses must be https (http only outside production),
carry no credentials, and are never followed through a redirect. There is no way to give the portal an arbitrary URL or
TCP target: only the fields of a connector type, and only to a listed host.

Pin a host key from a trusted channel (the bank's or ERP team's written fingerprint), not by connecting once and
trusting what came back.

## 2. The load contract

A load is one dated copy of the source data: a folder with `load.yaml` and one CSV per dataset.

```yaml
as_of: '2026-11-17'        # the date the figures are as of
label: November close      # as people read it
sample: false              # true labels everything "Sample data"
source: ERP nightly export
```

The datasets and their columns are the contract (`app/ingestion.py`, listed in the portal under "The extract
contract"): entities, projects, units, customers, vendors, accounts, bank_accounts, people, gl_entries, sale_contracts,
installments, ar_invoices, ar_receipts, ap_invoices, ap_payments, bank_transactions, project_budgets, vat_returns,
period_close and control_totals. A missing file, a missing column or an empty file refuses the load. A load that
repeats an earlier one (same fingerprint) is recognised and not imported twice.

## 3. Mapping datasets

For a connector that reads a system (a database or an API) rather than dropping files, each connection lists the
datasets it supplies: for each contract dataset, where it comes from (a table, a report, an endpoint) and which source
column feeds each contract column. The portal checks every name against the contract and refuses a column the dataset
does not have, and a dataset mapped twice. A mapping is configured by the owner of the source system and signed off
by them before a sync of that system is switched on. Until then the connection can be tested but not synced
(`sync_unavailable`).

## 4. Control totals

`control_totals.csv` carries what the source system says its own totals are (`control_id, source_report,
expected_aed`). The engine recomputes each from the loaded rows and records pass or fail per control. A load with a
failed control still imports, but:

- the KPIs that depend on the control show **under review**, never certified, and cannot be signed off until it passes
  or its source change is explained (Admin, KPIs and sign-off);
- Admin, Loads and schedule shows how many controls passed, and each control as passed or failed. The amounts are not
  listed there: they are figures, shown only to people whose access covers them.

Give each business-critical total a control: the trial balance, each sub-ledger against its control account, bank
balances against statements, and VAT against the return.

## 5. The schedule

Each connection has a refresh: by hand, hourly, daily (at a time) or weekly (Mondays). Admin, Loads and schedule
changes it, with a reason, audited. A scheduled sync runs as `system:schedule`, needs no person's access, and imports
only what is new. Run the worker on one server per database: a second worker double-processes.

## 6. Before the first load is activated

1. The host is on `CONNECTOR_ALLOWED_HOSTS`, its key is pinned, and the folder is under `CONNECTOR_ROOT`.
2. **Test** the connection in Integrations. A refusal names its rule; fix the setting, not the rule.
3. Read the load in the test result: every folder valid against the contract, row counts plausible against the
   previous load.
4. Import it. Check Admin, Loads and schedule: dates, `Sample data` label only where true, every control passed. Open
   each failed control and decide with its owner.
5. Check Source changes (Admin, KPIs and sign-off): a new column or a new value with no rule is listed. Explain each,
   with a reason, once its meaning is agreed.
6. Map Brain's companies and projects (Admin, Mappings). A name that matches is only a suggestion; accept it with a
   reason. Anything unmapped is visible only at the group.
7. Sign off the KPIs the new source feeds (needs the `certify` part). A KPI that does not reconcile cannot be signed
   off.
8. **Activate** the load (needs the `sources` part and a reason). Publishing and activating are both audited:
   who, which load, why. Then set the schedule.

Every step that changes something is in Admin, Change log and audit.
