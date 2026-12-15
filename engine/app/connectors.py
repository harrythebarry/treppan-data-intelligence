"""Connections to the source systems that feed the extract contract.

A connector type says what a connection needs (settings and secrets), which extract datasets
it can supply, and how it is tested. Two kinds run for real here:

- an extract folder, or an SFTP folder, holding load folders in the contract: a sync imports
  each new load through the normal pipeline (fingerprinted, checked against control totals,
  published);
- bank statements over SFTP: a sync collects new statement files. They become bank lines once
  the mapping from that bank's MT940 or CAMT.053 to the contract is signed off.

The ERP, property, CRM, hotel, database and API connectors are configured, mapped and tested
for real (the server reaches the system and signs in where it can). Their syncs need network
access from the server and an extract mapping the system's owner has signed off.

Passwords and keys are encrypted with INTEGRATION_SECRET_KEY (Fernet) and never returned.

This module is a security boundary. It refuses by default, and each refusal has a code:

- `host_not_allowed`: a host that is not in CONNECTOR_ALLOWED_HOSTS (a name, or name:port);
- `address_refused`: a listed name that resolves to a link-local, multicast, unspecified or
  reserved address. A name is resolved once and the connection goes to the address checked;
- `host_key_missing` / `host_key_mismatch`: an SFTP host with no pinned key in
  CONNECTOR_HOST_KEYS, or whose key is not the pinned one. The key is checked before any
  password or key is sent;
- `path_outside_root`: a folder or file that, once symlinks are followed, is not under
  CONNECTOR_ROOT (in local and test runs without one: the input folder);
- `url_not_allowed`: a URL that is not https (http only outside production), has credentials in
  it, or whose host differs from the one checked;
- `connector_off`: in production only the file and SFTP connectors are on, unless
  CONNECTOR_ENABLED_TYPES lists more.

No secret is returned, logged or put in an error: messages carry names and codes only.
"""

import base64
import hashlib
import hmac
import ipaddress
import json
import re
import shutil
import socket
import stat
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import settings
from app.errors import ServiceError
from app.ingestion import CONTRACT

TIMEOUT = 10
ROOT = Path(__file__).resolve().parents[1]

DATASET_LABELS = {
    "entities": "Legal entities", "projects": "Projects", "units": "Units",
    "customers": "Customers", "vendors": "Vendors", "accounts": "Chart of accounts",
    "bank_accounts": "Bank accounts", "people": "People and access",
    "gl_entries": "General ledger lines", "sale_contracts": "Sale contracts",
    "installments": "Instalment plans", "ar_invoices": "Customer invoices",
    "ar_receipts": "Customer receipts", "ap_invoices": "Vendor invoices",
    "ap_payments": "Vendor payments", "bank_transactions": "Bank lines",
    "project_budgets": "Project budgets", "vat_returns": "VAT returns",
    "period_close": "Period close", "control_totals": "Control totals",
}

GROUPS = ["Files", "ERP", "Banking", "Property and sales", "Hospitality", "Custom"]


def field(name, label, kind="text", required=False, secret=False, **extra):
    return {"name": name, "label": label, "kind": kind, "required": required,
            "secret": secret, **extra}


HOST = field("host", "Host", required=True, placeholder="sftp.example.ae")
SFTP_PORT = field("port", "Port", "number", default=22)
USER = field("username", "User name", required=True)
PASSWORD = field("password", "Password", "password", secret=True)
PRIVATE_KEY = field("private_key", "Private key (OpenSSH)", "textarea", secret=True,
                    help="Instead of a password. Paste the whole key, header lines included.")
REMOTE = field("remote_path", "Remote folder", required=True, placeholder="/outbound/finance")

CONNECTORS = {
    "extract_folder": {
        "name": "Extract folder", "vendor": "File drop", "group": "Files",
        "transport": "folder", "syncs": True,
        "description": "Load folders in the extract contract, written to a folder on this "
                       "server by the ERP's scheduled export or a shared drive.",
        "fields": [field("path", "Folder", "path", required=True, placeholder="data/input",
                         help="One sub-folder per load, each with load.yaml and the contract's "
                              "CSV files. Relative paths start at the application folder.")],
        "suggested": {},
    },
    "sftp_extracts": {
        "name": "Extracts over SFTP", "vendor": "SFTP", "group": "Files",
        "transport": "sftp", "syncs": True,
        "description": "The same load folders, collected from an SFTP server where the ERP "
                       "or a managed file transfer drops them.",
        "fields": [HOST, SFTP_PORT, USER, PASSWORD, PRIVATE_KEY, REMOTE],
        "suggested": {},
    },
    "bank_sftp": {
        "name": "Bank statements", "vendor": "MT940 / CAMT.053 over SFTP", "group": "Banking",
        "transport": "sftp", "syncs": True, "statements": True,
        "description": "End-of-day statements from each bank's host-to-host channel, for cash "
                       "and bank reconciliation.",
        "fields": [field("bank_name", "Bank", required=True, placeholder="Emirates NBD"),
                   field("statement_format", "Statement format", "select", required=True,
                         options=["MT940", "CAMT.053"], default="MT940"),
                   HOST, SFTP_PORT, USER, PASSWORD, PRIVATE_KEY, REMOTE],
        "suggested": {"bank_transactions": "Statement lines (MT940 :61:/:86:, CAMT.053 Ntry)",
                      "bank_accounts": "Account identification (MT940 :25:, CAMT.053 Acct)"},
    },
    "oracle_fusion": {
        "name": "Oracle Fusion Cloud ERP", "vendor": "Oracle", "group": "ERP",
        "transport": "rest", "syncs": False,
        "description": "General ledger, receivables, payables and cash management through the "
                       "Fusion REST APIs and BI Publisher extracts.",
        "fields": [field("base_url", "Instance URL", "url", required=True,
                         placeholder="https://<pod>.fa.<region>.oraclecloud.com"),
                   USER, dict(PASSWORD, required=True)],
        "probe": "/fscmRestApi/resources/latest/currenciesLOV?limit=1",
        "suggested": {
            "gl_entries": "BI Publisher extract of journal lines (journalBatches for headers)",
            "ar_invoices": "receivablesInvoices", "ar_receipts": "standardReceipts",
            "ap_invoices": "invoices", "ap_payments": "payablesPayments",
            "vendors": "suppliers", "bank_accounts": "cashBankAccounts",
            "control_totals": "Trial balance report (ledgerBalances)",
        },
    },
    "oracle_ebs": {
        "name": "Oracle E-Business Suite", "vendor": "Oracle", "group": "ERP",
        "transport": "database", "engine": "oracle", "syncs": False,
        "description": "A read-only database account on the EBS instance or its reporting "
                       "replica, reading the finance base tables.",
        "fields": [field("host", "Database host", required=True),
                   field("port", "Port", "number", default=1521),
                   field("service_name", "Service name", required=True, placeholder="EBSPROD"),
                   USER, dict(PASSWORD, required=True)],
        "suggested": {
            "entities": "XLE_ENTITY_PROFILES", "accounts": "GL_CODE_COMBINATIONS_KFV",
            "gl_entries": "GL_JE_LINES with GL_JE_HEADERS",
            "customers": "HZ_CUST_ACCOUNTS with HZ_PARTIES", "vendors": "AP_SUPPLIERS",
            "ar_invoices": "RA_CUSTOMER_TRX_ALL with AR_PAYMENT_SCHEDULES_ALL",
            "ar_receipts": "AR_CASH_RECEIPTS_ALL", "ap_invoices": "AP_INVOICES_ALL",
            "ap_payments": "AP_INVOICE_PAYMENTS_ALL with AP_CHECKS_ALL",
            "bank_accounts": "CE_BANK_ACCOUNTS", "bank_transactions": "CE_STATEMENT_LINES",
            "project_budgets": "PA_BUDGET_LINES", "period_close": "GL_PERIOD_STATUSES",
            "control_totals": "GL_BALANCES (trial balance)",
        },
    },
    "sap_s4hana": {
        "name": "SAP S/4HANA", "vendor": "SAP", "group": "ERP",
        "transport": "rest", "syncs": False,
        "description": "Finance documents and master data through the S/4HANA OData APIs.",
        "fields": [field("base_url", "System URL", "url", required=True,
                         placeholder="https://s4.example.ae:44300"),
                   field("sap_client", "Client", placeholder="100"),
                   USER, dict(PASSWORD, required=True)],
        "probe": "/sap/opu/odata/sap/API_COMPANYCODE_SRV/$metadata",
        "suggested": {
            "entities": "API_COMPANYCODE_SRV", "accounts": "API_GLACCOUNTINCHARTOFACCOUNTS_SRV",
            "gl_entries": "API_JOURNALENTRYITEMBASIC_SRV",
            "customers": "API_BUSINESS_PARTNER", "vendors": "API_BUSINESS_PARTNER",
            "ar_invoices": "API_BILLING_DOCUMENT_SRV",
            "ap_invoices": "API_SUPPLIERINVOICE_PROCESS_SRV",
            "ar_receipts": "API_OPLACCTGDOCITEMCUBE_SRV (cleared items)",
            "ap_payments": "API_OPLACCTGDOCITEMCUBE_SRV (cleared items)",
            "projects": "API_ENTERPRISE_PROJECT_SRV",
        },
    },
    "dynamics_365": {
        "name": "Microsoft Dynamics 365 Finance", "vendor": "Microsoft", "group": "ERP",
        "transport": "oauth", "syncs": False,
        "description": "Data entities through OData, signed in with a Microsoft Entra ID app "
                       "registration (client credentials).",
        "fields": [field("environment_url", "Environment URL", "url", required=True,
                         placeholder="https://<env>.operations.dynamics.com"),
                   field("tenant_id", "Tenant ID", required=True),
                   field("client_id", "Client ID", required=True),
                   field("client_secret", "Client secret", "password", required=True,
                         secret=True)],
        "suggested": {
            "entities": "LegalEntities", "accounts": "MainAccounts",
            "gl_entries": "General journal account entries", "customers": "CustomersV3",
            "vendors": "VendorsV2", "ap_invoices": "VendorInvoiceHeaders and lines",
            "ar_invoices": "Customer transactions", "bank_accounts": "BankAccounts",
            "projects": "Projects",
        },
    },
    "yardi": {
        "name": "Yardi Voyager", "vendor": "Yardi", "group": "Property and sales",
        "transport": "rest", "syncs": False,
        "description": "Leases, tenant charges and receipts for the Property Management "
                       "business, through Yardi's web service interfaces.",
        "fields": [field("base_url", "Web services URL", "url", required=True),
                   field("server_name", "Server name"), field("database", "Database"),
                   USER, dict(PASSWORD, required=True),
                   field("interface_entity", "Interface entity",
                         help="Issued with the interface licence from Yardi.")],
        "suggested": {"units": "Property and unit master", "customers": "Tenants",
                      "ar_invoices": "Tenant charges", "ar_receipts": "Tenant receipts",
                      "sale_contracts": "Leases"},
    },
    "salesforce": {
        "name": "Salesforce", "vendor": "Salesforce", "group": "Property and sales",
        "transport": "oauth", "syncs": False,
        "description": "Off-plan sales, buyers and payment plans from the CRM, through the "
                       "REST API with a connected app (client credentials).",
        "fields": [field("instance_url", "My Domain URL", "url", required=True,
                         placeholder="https://<company>.my.salesforce.com"),
                   field("client_id", "Consumer key", required=True),
                   field("client_secret", "Consumer secret", "password", required=True,
                         secret=True)],
        "suggested": {"sale_contracts": "Opportunity (Closed Won), or your sale contract object",
                      "installments": "Your payment plan object",
                      "customers": "Account", "units": "Your unit object or Product2"},
    },
    "opera": {
        "name": "Oracle OPERA Cloud", "vendor": "Oracle Hospitality", "group": "Hospitality",
        "transport": "oauth", "syncs": False,
        "description": "Hotel revenue, folios and receivables for the Hospitality business, "
                       "through the Oracle Hospitality Integration Platform.",
        "fields": [field("gateway_url", "Gateway URL", "url", required=True),
                   field("hotel_id", "Hotel ID", required=True),
                   field("client_id", "Client ID", required=True),
                   field("client_secret", "Client secret", "password", required=True,
                         secret=True),
                   field("app_key", "Application key", "password", required=True, secret=True)],
        "suggested": {"gl_entries": "Revenue postings (financial transactions)",
                      "ar_invoices": "Folios and accounts receivable invoices",
                      "ar_receipts": "Payments"},
    },
    "relational_db": {
        "name": "Relational database", "vendor": "PostgreSQL, SQL Server, Oracle, MySQL",
        "group": "Custom", "transport": "database", "syncs": False,
        "description": "Any reporting database or data warehouse: a table, view or query per "
                       "dataset, read with a read-only account.",
        "fields": [field("engine", "Engine", "select", required=True,
                         options=["postgresql", "sqlserver", "oracle", "mysql"],
                         default="postgresql"),
                   field("host", "Host", required=True), field("port", "Port", "number"),
                   field("database", "Database", required=True), field("schema", "Schema"),
                   USER, dict(PASSWORD, required=True)],
        "suggested": {},
    },
    "rest_api": {
        "name": "REST API", "vendor": "Any HTTPS API", "group": "Custom",
        "transport": "rest", "syncs": False,
        "description": "Any JSON API: an endpoint per dataset, with the records' path and "
                       "the column mapping.",
        "fields": [field("base_url", "Base URL", "url", required=True),
                   field("auth", "Authentication", "select", required=True,
                         options=["none", "api_key", "bearer", "basic"], default="api_key"),
                   field("auth_header", "Key header", default="X-API-Key"),
                   field("username", "User name (basic)"),
                   field("secret", "Key, token or password", "password", secret=True),
                   field("health_path", "Test path", placeholder="/health")],
        "suggested": {},
    },
}
PORTS = {"postgresql": 5432, "sqlserver": 1433, "oracle": 1521, "mysql": 3306}

# ---------------------------------------------------------------- the boundary

# Set by tests to answer HTTP calls without a network; the checks above it still run.
HTTP_TRANSPORT: httpx.BaseTransport | None = None
ALWAYS_ON = ("folder", "sftp")  # the file and SFTP load path


class Refused(ServiceError):
    """The portal refused to reach or read something. `code` says which rule."""

    def __init__(self, code, message):
        super().__init__(code, message, 403)


class ConnectorPolicy(BaseSettings):
    """Connector settings the engine's own settings do not carry (env CONNECTOR_*)."""

    model_config = SettingsConfigDict(env_prefix="CONNECTOR_", env_file=".env", extra="ignore")
    # In production, connector types beyond the file and SFTP load path that are switched on.
    enabled_types: list[str] = []


def type_enabled(key):
    spec = CONNECTORS.get(key)
    if not spec:
        return False
    if not settings().production:
        return True
    return spec["transport"] in ALWAYS_ON or key in ConnectorPolicy().enabled_types


def require_enabled(key):
    if not type_enabled(key):
        name = CONNECTORS.get(key, {}).get("name", key)
        raise Refused("connector_off", f"{name} is not switched on for this installation. "
                                       "Only file and SFTP loads are, unless the administrator "
                                       "lists more connector types.")


@dataclass(frozen=True)
class Target:
    """A host that passed the list, and the one address to connect to."""

    name: str
    address: str
    port: int


def _listed(name, port):
    for entry in settings().connector_allowed_hosts:
        entry = entry.strip().lower()
        host, _, listed_port = entry.rpartition(":") if entry.count(":") == 1 else (entry, "", "")
        if host == name and (not listed_port or listed_port == str(port)):
            return True
    return False


def vet_target(host, port):
    """Allow-list the host, resolve it once, refuse addresses no connector may reach."""
    name = str(host or "").strip().lower().rstrip(".")
    port = int(port)
    if not name or not re.fullmatch(r"[a-z0-9._-]{1,253}", name) or not _listed(name, port):
        raise Refused("host_not_allowed", "That host is not on the list of hosts this server "
                                          "may connect to.")
    try:
        infos = socket.getaddrinfo(name, port, type=socket.SOCK_STREAM)
    except OSError:
        raise Refused("address_refused", f"{name} could not be resolved from this server.")
    addresses = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise Refused("address_refused", f"{name} resolves to an address this server may "
                                             "not connect to.")
        addresses.append(str(ip))
    if not addresses:
        raise Refused("address_refused", f"{name} could not be resolved from this server.")
    return Target(name, addresses[0], port)


def pinned_key(name):
    pins = {k.strip().lower(): v for k, v in settings().connector_host_keys.items()}
    pin = (pins.get(name) or "").strip()
    if not pin:
        raise Refused("host_key_missing", f"No SSH host key is pinned for {name}. Pin it in "
                                          "CONNECTOR_HOST_KEYS before connecting.")
    return pin


def key_matches(key, pin):
    """A server key against a pin: `SHA256:<base64>` or an OpenSSH public key line."""
    blob = key.asbytes()
    if pin.startswith("SHA256:"):
        seen = "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
        return hmac.compare_digest(seen.encode(), pin.rstrip("=").encode())
    parts = pin.split()
    if len(parts) < 2:
        return False
    return parts[0] == key.get_name() and hmac.compare_digest(
        base64.b64encode(blob), parts[1].encode())


def mount_root():
    """The one folder this server reads load files from and writes them to."""
    root = settings().connector_root or settings().input_dir
    root = Path(root).expanduser()
    return (root if root.is_absolute() else ROOT / root).resolve()


def inside(root, path):
    """Whether a path, with symlinks followed, is the root or under it."""
    try:
        real = Path(path).resolve()
    except (OSError, RuntimeError):
        return False
    return real == root or root in real.parents


def vet_path(path):
    """A folder named in a connection, resolved and confined to the mounted folder."""
    root = mount_root()
    given = Path(str(path or "")).expanduser()
    base = root if settings().connector_root else ROOT
    candidate = given if given.is_absolute() else base / given
    if not inside(root, candidate):
        raise Refused("path_outside_root", "That folder is not inside the folder this server "
                                           "may read from, so it does not exist here.")
    return candidate.resolve()


NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,127}$")


def clean_name(name):
    """A file or folder name from a remote listing, or None when it is not a plain name."""
    name = str(name or "")
    if not NAME.fullmatch(name) or ".." in name:
        return None
    return name


def clean_remote_path(path):
    """An absolute POSIX path with no `..`, `.` or odd characters."""
    path = str(path or "")
    if (not path.startswith("/") or "\\" in path or "\x00" in path
            or any(c in "\r\n\t" for c in path)):
        raise ServiceError("invalid_settings", "The remote folder must be an absolute path.",
                           422)
    parts = PurePosixPath(path).parts
    if any(p in ("..", ".") for p in path.split("/")) or ".." in parts:
        raise ServiceError("invalid_settings", "The remote folder may not contain '..'.", 422)
    return str(PurePosixPath(path))


def scrub(text_, secrets):
    """A message with every secret value (and key lines) taken out."""
    text_ = str(text_)
    for value in (secrets or {}).values():
        for piece in {str(value), *str(value).splitlines()}:
            if len(piece.strip()) >= 4:
                text_ = text_.replace(piece.strip(), "[hidden]")
    return text_


def http_send(method, url, **kwargs):
    """The only HTTP call the portal makes: https to a listed host, to the address checked."""
    parts = urlsplit(url)
    secure = parts.scheme == "https" or (parts.scheme == "http" and not settings().production)
    if not secure or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise Refused("url_not_allowed", "Only https addresses without credentials in them can "
                                         "be reached.")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise Refused("url_not_allowed", "That address has an invalid port.")
    target = vet_target(parts.hostname, port)
    literal = f"[{target.address}]" if ":" in target.address else target.address
    default = 443 if parts.scheme == "https" else 80
    netloc = literal + ("" if port == default else f":{port}")
    sent = parts._replace(netloc=netloc).geturl()
    if urlsplit(sent).hostname != target.address.lower():
        raise Refused("url_not_allowed", "That address does not name the host that was checked.")
    headers = dict(kwargs.pop("headers", None) or {})
    headers["Host"] = target.name if port == default else f"{target.name}:{port}"
    extensions = {"sni_hostname": target.name}
    with httpx.Client(transport=HTTP_TRANSPORT, timeout=TIMEOUT, follow_redirects=False) as client:
        return client.request(method, sent, headers=headers, extensions=extensions, **kwargs)


def join_path(base, path):
    """`base` + a path that stays on the same host: it starts with `/` and holds no spaces,
    backslashes or control characters."""
    path = path or ""
    if path and (not path.startswith("/") or re.search(r"[\s\\\x00-\x1f]", path)):
        raise Refused("url_not_allowed", "The test path must start with / and be a plain path.")
    return base + path



def catalogue():
    return [dict(id=key, enabled=type_enabled(key),
                 **{k: v for k, v in spec.items() if k != "probe"})
            for key, spec in CONNECTORS.items()]


def contract():
    return [{"name": name, "label": DATASET_LABELS.get(name, name), "table": table,
             "columns": columns} for name, (table, columns) in CONTRACT.items()]


# ---------------------------------------------------------------- secrets

def _fernet():
    key = settings().integration_secret_key.get_secret_value()
    if not key:
        raise ServiceError("integration_key_missing", "Set INTEGRATION_SECRET_KEY in .env "
                           "before storing a password or key, then restart the API.", 409)
    try:
        return Fernet(key.encode())
    except ValueError:
        raise ServiceError("integration_key_invalid", "INTEGRATION_SECRET_KEY is not a valid "
                           "key: 32 random bytes, URL-safe base64.", 409)


def seal(values):
    values = {k: v for k, v in values.items() if v}
    return _fernet().encrypt(json.dumps(values).encode()) if values else None


def unseal(blob):
    if not blob:
        return {}
    try:
        return json.loads(_fernet().decrypt(bytes(blob)))
    except InvalidToken:
        raise ServiceError("integration_key_changed", "The stored passwords cannot be read "
                           "with the current INTEGRATION_SECRET_KEY. Enter them again.", 409)


# ---------------------------------------------------------------- validation

def check_settings(connector, values, secrets, stored_secrets=()):
    """Plain settings and secrets that fit the connector; raises with what is wrong."""
    spec = CONNECTORS.get(connector)
    if not spec:
        raise ServiceError("unknown_connector", "Unknown connector.", 404)
    require_enabled(connector)
    fields = {f["name"]: f for f in spec["fields"]}
    unknown = (set(values) | set(secrets)) - set(fields)
    if unknown:
        raise ServiceError("invalid_settings", f"Unknown settings: {', '.join(sorted(unknown))}.",
                           422)
    clean = {}
    for name, value in values.items():
        f = fields[name]
        if f["secret"]:
            raise ServiceError("invalid_settings", f"{f['label']} is a secret; send it with "
                               "the secrets.", 422)
        if value in (None, ""):
            continue
        if re.search(r"://[^/?#]*@", str(value)):   # settings are shown, and kept in the audit
            raise ServiceError("invalid_settings", f"{f['label']} must not have a user name or "
                               "password in the address. Send them with the secrets.", 422)
        if f["kind"] == "number":
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise ServiceError("invalid_settings", f"{f['label']} must be a number.", 422)
            if not 1 <= value <= 65535:
                raise ServiceError("invalid_settings", f"{f['label']} must be a port number.",
                                   422)
        elif f["kind"] == "url":
            value = str(value).strip().rstrip("/")
            if not re.match(r"^https?://[^\s/]+", value):
                raise ServiceError("invalid_settings", f"{f['label']} must start with "
                                   "https:// (or http://).", 422)
        elif f["kind"] == "select" and value not in f["options"]:
            raise ServiceError("invalid_settings", f"{f['label']} must be one of "
                               f"{', '.join(f['options'])}.", 422)
        else:
            value = str(value).strip()[:4000]
        clean[name] = value
    for name in secrets:
        if not fields[name]["secret"]:
            raise ServiceError("invalid_settings", f"{fields[name]['label']} is not a secret.",
                               422)
    for name, f in fields.items():
        given = clean.get(name) or secrets.get(name) or name in stored_secrets
        if f["required"] and not given and f.get("default") is None:
            raise ServiceError("invalid_settings", f"{f['label']} is required.", 422)
        if not given and f.get("default") is not None and not f["secret"]:
            clean[name] = f["default"]
    if clean.get("remote_path"):
        clean["remote_path"] = clean_remote_path(clean["remote_path"])
    if spec["transport"] == "sftp" and not (secrets.get("password") or secrets.get("private_key")
                                            or set(stored_secrets) & {"password", "private_key"}):
        raise ServiceError("invalid_settings", "Give a password or a private key.", 422)
    return clean


def check_datasets(datasets):
    """Which contract datasets a connection supplies, from what, with which column mapping."""
    clean = []
    for item in datasets:
        name = item.get("dataset")
        if name not in CONTRACT:
            raise ServiceError("invalid_mapping", f"{name} is not an extract dataset.", 422)
        columns = item.get("columns") or {}
        unknown = set(columns) - set(CONTRACT[name][1])
        if unknown:
            raise ServiceError("invalid_mapping", f"{DATASET_LABELS[name]} has no column "
                               f"{', '.join(sorted(unknown))}.", 422)
        clean.append({"dataset": name, "source": str(item.get("source") or "").strip()[:300],
                      "columns": {k: str(v).strip()[:200] for k, v in columns.items()
                                  if str(v).strip()}})
    names = [c["dataset"] for c in clean]
    if len(names) != len(set(names)):
        raise ServiceError("invalid_mapping", "Each dataset is mapped once.", 422)
    return clean


# ---------------------------------------------------------------- schedule

def next_run(schedule, at, now=None):
    """The next time a scheduled sync is due, in the application's time zone."""
    if schedule == "manual":
        return None
    zone = ZoneInfo(settings().app_timezone)
    now = (now or datetime.now(zone)).astimezone(zone)
    if schedule == "hourly":
        return (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    hour, minute = (int(x) for x in at.split(":"))
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if schedule == "weekly":
        due += timedelta(days=(7 - due.weekday()) % 7)  # Mondays
        return due if due > now else due + timedelta(days=7)
    return due if due > now else due + timedelta(days=1)


# ---------------------------------------------------------------- tests

def outcome(status, summary, **detail):
    return {"status": status, "summary": summary, "detail": detail}


def folder_path(values):
    """The folder a connection names, confined to the mounted folder (symlinks followed)."""
    return vet_path(values["path"])


def load_folders(path):
    """Load folders under a vetted folder. One that is a link out of the mounted folder, or
    that holds a file which is, is not read: (readable folders, refused folder names)."""
    root, readable, refused = mount_root(), [], []
    for folder in sorted(p for p in path.iterdir() if p.is_dir() and (p / "load.yaml").exists()):
        if inside(root, folder) and all(inside(root, f) for f in folder.iterdir()):
            readable.append(folder)
        else:
            refused.append(folder.name)
    return readable, refused


def scan_folder(path):
    """Load folders under a path, each read against the contract without importing it."""
    from app.db import one
    from app.ingestion import fingerprint_of, read_load

    found = []
    readable, refused = load_folders(path)
    found.extend({"folder": name, "valid": False, "problem": "it is, or holds, a link to a "
                  "file outside the mounted folder"} for name in refused)
    for folder in readable:
        try:
            meta, files, _ = read_load(folder)
        except Exception as error:  # noqa: BLE001 - a bad load is reported, not fatal
            found.append({"folder": folder.name, "valid": False, "problem": str(error)})
            continue
        known = one("SELECT id FROM ops.batches WHERE fingerprint=:f AND state='ready'",
                    {"f": fingerprint_of(files)})
        found.append({"folder": folder.name, "valid": True, "as_of": str(meta["as_of"]),
                      "rows": sum(f["rows"] for f in files.values()), "new": not known})
    return found


def test_folder(values):
    try:
        path = folder_path(values)
    except Refused as error:
        # What lies outside the mounted folder is not described: it "does not exist" here.
        return outcome("failed", f"The folder {values['path']} does not exist on this server "
                                 f"(inside the mounted folder).", refused=error.code)
    if not path.is_dir():
        return outcome("failed", f"The folder {values['path']} does not exist on this server.")
    loads = scan_folder(path)
    bad = [x for x in loads if not x["valid"]]
    new = [x for x in loads if x.get("new")]
    summary = (f"{len(loads)} load folder{'s' if len(loads) != 1 else ''} found, "
               f"{len(new)} not yet imported")
    if bad:
        return outcome("attention", summary + f"; {len(bad)} do not match the contract: "
                       + "; ".join(f"{x['folder']}: {x['problem']}" for x in bad[:3]),
                       loads=loads)
    if not loads:
        return outcome("attention", "The folder is there but holds no load folder yet.",
                       loads=loads)
    return outcome("ok", summary + ".", loads=loads)


def sftp_client(values, secrets):
    """Connect to a listed host at the address checked, verify its pinned key, and only then
    sign in. Returns (transport, sftp client)."""
    import paramiko

    target = vet_target(values["host"], int(values.get("port") or 22))
    pin = pinned_key(target.name)
    key = None
    if secrets.get("private_key"):
        from io import StringIO

        for kind in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
            try:
                key = kind.from_private_key(StringIO(secrets["private_key"]))
                break
            except paramiko.SSHException:
                continue
        if key is None:
            raise ServiceError("invalid_settings", "The private key could not be read.", 422)
    sock = socket.create_connection((target.address, target.port), timeout=TIMEOUT)
    transport = paramiko.Transport(sock)
    try:
        transport.banner_timeout = transport.auth_timeout = TIMEOUT
        transport.start_client(timeout=TIMEOUT)
        if not key_matches(transport.get_remote_server_key(), pin):
            raise Refused("host_key_mismatch", f"{target.name} presented a different SSH host "
                                               "key from the pinned one. Nothing was sent.")
        transport.auth_timeout = TIMEOUT
        if key is not None:
            transport.auth_publickey(values["username"], key)
        else:
            transport.auth_password(values["username"], secrets.get("password") or "")
        return transport, paramiko.SFTPClient.from_transport(transport)
    except BaseException:
        transport.close()
        raise


def remote_listing(client, path):
    """(name, is a folder) of each entry with a plain name: others are not listed."""
    return [(e.filename, stat.S_ISDIR(e.st_mode or 0)) for e in client.listdir_attr(path)
            if clean_name(e.filename)]


def test_sftp(spec, values, secrets):
    import paramiko

    try:
        transport, client = sftp_client(values, secrets)
    except (OSError, socket.timeout, paramiko.SSHException) as error:
        if isinstance(error, paramiko.AuthenticationException):
            return outcome("failed", "The SFTP server refused the user name and password or key.")
        return outcome("unreachable", f"{values['host']}:{values.get('port') or 22} could not "
                       f"be reached from this server ({type(error).__name__}).")
    try:
        entries = remote_listing(client, values["remote_path"])
    except OSError:
        return outcome("failed", f"Signed in, but {values['remote_path']} could not be read.")
    finally:
        client.close()
        transport.close()
    if spec.get("statements"):
        files = [n for n, is_dir in entries if not is_dir]
        return outcome("ok", f"Signed in; {len(files)} file{'s' if len(files) != 1 else ''} in "
                       f"{values['remote_path']}.", files=files[:50])
    folders = [n for n, is_dir in entries if is_dir]
    return outcome("ok", f"Signed in; {len(folders)} folder{'s' if len(folders) != 1 else ''} "
                   f"in {values['remote_path']}.", folders=folders[:50])


def http_outcome(response, system):
    if response.status_code in (401, 403):
        return outcome("failed", f"{system} answered but refused the credentials "
                       f"(HTTP {response.status_code}).")
    if response.status_code == 404:
        return outcome("attention", f"{system} answered, but the test path was not found "
                       "(HTTP 404). Check the URL.")
    if response.status_code >= 400:
        return outcome("failed", f"{system} answered with HTTP {response.status_code}.")
    return outcome("ok", f"{system} answered and accepted the credentials "
                   f"(HTTP {response.status_code}).")


def token(url, system, data, **kwargs):
    """A client-credentials token request; the outcome when it fails, else None."""
    response = http_send("POST", url, data=data, **kwargs)
    if response.status_code >= 400:
        return outcome("failed", f"{system} refused the client credentials "
                       f"(HTTP {response.status_code}).")
    return None


def test_http(key, spec, values, secrets):
    system = spec["name"]
    try:
        if key == "dynamics_365":
            if not re.fullmatch(r"[A-Za-z0-9.-]{1,64}", values["tenant_id"]):
                return outcome("failed", "The tenant id is not valid.")
            failed = token(f"https://login.microsoftonline.com/{values['tenant_id']}/oauth2/v2.0/"
                           "token", "Microsoft Entra ID",
                           {"grant_type": "client_credentials", "client_id": values["client_id"],
                            "client_secret": secrets.get("client_secret"),
                            "scope": values["environment_url"] + "/.default"})
            return failed or outcome("ok", "Microsoft Entra ID issued a token for the "
                                     "environment.")
        if key == "salesforce":
            failed = token(values["instance_url"] + "/services/oauth2/token", system,
                           {"grant_type": "client_credentials", "client_id": values["client_id"],
                            "client_secret": secrets.get("client_secret")})
            return failed or outcome("ok", "Salesforce issued a token for the connected app.")
        if key == "opera":
            failed = token(values["gateway_url"] + "/oauth/v1/tokens", system,
                           {"grant_type": "client_credentials"},
                           auth=(values["client_id"], secrets.get("client_secret") or ""),
                           headers={"x-app-key": secrets.get("app_key") or ""})
            return failed or outcome("ok", "OHIP issued a token for the hotel.")
        url, auth, headers = values.get("base_url", ""), None, {}
        if key == "rest_api":
            url = join_path(url, values.get("health_path"))
            mode = values.get("auth", "none")
            if mode == "api_key":
                headers[values.get("auth_header") or "X-API-Key"] = secrets.get("secret") or ""
            elif mode == "bearer":
                headers["Authorization"] = f"Bearer {secrets.get('secret') or ''}"
            elif mode == "basic":
                auth = (values.get("username") or "", secrets.get("secret") or "")
        else:
            url = join_path(url, spec.get("probe", ""))
            auth = (values.get("username") or "", secrets.get("password") or "")
            if key == "sap_s4hana" and values.get("sap_client"):
                url += f"?sap-client={values['sap_client']}"
        return http_outcome(http_send("GET", url, auth=auth, headers=headers), system)
    except httpx.HTTPError as error:
        return outcome("unreachable", f"{system} could not be reached from this server "
                       f"({type(error).__name__}).")


def test_database(spec, values, secrets):
    engine = values.get("engine") or spec.get("engine", "postgresql")
    host, port = values["host"], int(values.get("port") or PORTS[engine])
    target = vet_target(host, port)
    if engine == "postgresql":
        import psycopg

        try:
            with psycopg.connect(host=target.name, hostaddr=target.address, port=port,
                                 dbname=values["database"],
                                 user=values["username"], password=secrets.get("password"),
                                 connect_timeout=TIMEOUT) as conn:
                version = conn.execute("SELECT current_setting('server_version')").fetchone()[0]
            return outcome("ok", f"Signed in to PostgreSQL {version}.")
        except psycopg.OperationalError as error:
            text = str(error).lower()
            if "password" in text or "authentication" in text or "role" in text:
                return outcome("failed", "PostgreSQL refused the user name or password.")
            return outcome("unreachable", f"{host}:{port} could not be reached or the database "
                           "is not there.")
    try:
        socket.create_connection((target.address, port), timeout=TIMEOUT).close()
    except OSError as error:
        return outcome("unreachable", f"{host}:{port} could not be reached from this server "
                       f"({type(error).__name__}).")
    return outcome("attention", f"{host}:{port} answers. The {engine} driver is not installed in "
                   "this prototype, so signing in was not tried.")


def test(connection):
    spec = CONNECTORS[connection["connector"]]
    require_enabled(connection["connector"])
    values, secrets = connection["settings"], unseal(connection["secrets"])
    transport = spec["transport"]
    if transport == "folder":
        return test_folder(values)
    if transport == "sftp":
        return test_sftp(spec, values, secrets)
    if transport == "database":
        return test_database(spec, values, secrets)
    return test_http(connection["connector"], spec, values, secrets)


# ---------------------------------------------------------------- syncs

def import_folders(folders, emit):
    """Import load folders oldest first through the normal pipeline and publish each."""
    import yaml

    from app.ingestion import import_load
    from app.semantics import publish_context

    imported, skipped = [], 0
    folders = sorted(folders, key=lambda p: str(yaml.safe_load((p / "load.yaml").read_text())
                                                ["as_of"]))
    for folder in folders:
        emit("importing_load", {"folder": folder.name})
        batch = import_load(folder)
        if batch.get("imported"):
            published = publish_context(batch["id"])
            record_publication(published, batch, folder.name)
            imported.append({"id": str(batch["id"]), "as_of": str(batch["as_of"]),
                             "label": batch.get("label")})
        else:
            skipped += 1
    return imported, skipped


def record_publication(published, batch, source):
    """Publishing a load is audited: who (the person, or system:schedule), which load, whether
    it became the current one."""
    from app.db import engine, publication
    from app.platform import audit

    pub_id = published["publication_id"]
    active = publication()
    with engine().begin() as conn:
        audit.record(conn, "load.published", "load", pub_id,
                     after={"as_of": str(batch.get("as_of")), "label": batch.get("label"),
                            "folder": source, "active": bool(active and str(active["id"]) == pub_id)})


def sync_folder(values, emit):
    path = folder_path(values)
    if not path.is_dir():
        raise ServiceError("sync_failed", f"The folder {values['path']} does not exist.", 422)
    folders, refused = load_folders(path)
    imported, skipped = import_folders(folders, emit)
    skipped += len(refused)
    return imported, (f"{len(imported)} new load{'s' if len(imported) != 1 else ''} imported "
                      f"and published; {skipped} already in the store.")


def landing(connection):
    """Where a connection's collected load folders go: inside the mounted folder."""
    return mount_root() / slug(connection["name"])


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "connection"


def sync_sftp_extracts(connection, values, secrets, emit):
    """Copy each remote load folder not yet collected, then import it."""
    transport, client = sftp_client(values, secrets)
    target = landing(connection)
    target.mkdir(parents=True, exist_ok=True)
    if not inside(mount_root(), target):
        raise Refused("path_outside_root", "The landing folder is outside the mounted folder.")
    remote_root = clean_remote_path(values["remote_path"])
    collected = []
    try:
        for name, is_dir in remote_listing(client, remote_root):
            remote = str(PurePosixPath(remote_root) / name)
            local = target / name
            if not is_dir or local.exists():
                continue
            files = [n for n, d in remote_listing(client, remote) if not d]
            if "load.yaml" not in files:
                continue
            emit("collecting_load", {"folder": name})
            partial = target / f".{name}.partial"
            shutil.rmtree(partial, ignore_errors=True)
            partial.mkdir(parents=True)
            for file in files:
                if file == "load.yaml" or file.endswith(".csv"):
                    client.get(f"{remote}/{file}", str(partial / file))
            partial.rename(local)
            collected.append(local)
    finally:
        client.close()
        transport.close()
    imported, skipped = import_folders(collected, emit)
    return imported, (f"{len(collected)} load folder{'s' if len(collected) != 1 else ''} "
                      f"collected; {len(imported)} imported and published.")


def sync_statements(connection, values, secrets, emit):
    """Collect new statement files. Turning them into bank lines needs the bank's mapping."""
    transport, client = sftp_client(values, secrets)
    target = mount_root() / "statements" / slug(connection["name"])
    target.mkdir(parents=True, exist_ok=True)
    if not inside(mount_root(), target):
        raise Refused("path_outside_root", "The landing folder is outside the mounted folder.")
    remote_root = clean_remote_path(values["remote_path"])
    new = []
    try:
        for name, is_dir in remote_listing(client, remote_root):
            if is_dir or (target / name).exists():
                continue
            emit("collecting_statement", {"file": name})
            client.get(str(PurePosixPath(remote_root) / name), str(target / name))
            new.append(name)
    finally:
        client.close()
        transport.close()
    held = len([p for p in target.iterdir() if p.is_file()])
    return [], (f"{len(new)} new statement file{'s' if len(new) != 1 else ''} collected "
                f"({held} held). They become bank lines once the {values.get('statement_format')}"
                f" mapping for {values.get('bank_name')} is signed off.")


def sync(connection, emit):
    """Run one sync; returns (imported batches, summary). File connectors only."""
    spec = CONNECTORS[connection["connector"]]
    require_enabled(connection["connector"])
    if not spec["syncs"]:
        raise ServiceError("sync_unavailable", f"{spec['name']} syncs need network access from "
                           "this server and an extract mapping its owner has signed off. Test "
                           "the connection and complete the mapping here.", 409)
    values, secrets = connection["settings"], unseal(connection["secrets"])
    if spec["transport"] == "folder":
        return sync_folder(values, emit)
    if spec.get("statements"):
        return sync_statements(connection, values, secrets, emit)
    return sync_sftp_extracts(connection, values, secrets, emit)


# ---------------------------------------------------------------- runs

SCHEDULE = "system:schedule"  # who a scheduled sync runs as: it needs no person's access


def load_connection(connection_id, conn=None):
    from app.db import one

    row = one("SELECT * FROM ops.connections WHERE id=:id", {"id": connection_id}, conn)
    if not row:
        raise ServiceError("not_found", "Connection not found.", 404)
    return row


def start_run(connection_id, kind, trigger, job_id=None):
    from uuid import uuid4

    from sqlalchemy import text

    from app.db import engine
    from app.identity import current_user

    run_id = uuid4()
    with engine().begin() as conn:
        conn.execute(text("""INSERT INTO ops.connection_runs
                             (id,connection_id,kind,trigger,status,job_id,started_by)
                             VALUES(:id,:c,:k,:t,'running',:j,:u)"""),
                     {"id": run_id, "c": connection_id, "k": kind, "t": trigger, "j": job_id,
                      "u": current_user()})
    return run_id


def finish_run(run_id, connection_id, kind, result, batch_ids=()):
    """Close a run and carry its outcome onto the connection."""
    from sqlalchemy import text

    from app.db import engine, json_param

    status = result["status"]
    with engine().begin() as conn:
        conn.execute(text("""UPDATE ops.connection_runs SET status=:s,summary=:m,
                             detail=CAST(:d AS jsonb),batch_ids=CAST(:b AS jsonb),
                             finished_at=now() WHERE id=:id"""),
                     {"id": run_id, "s": "succeeded" if status in ("ok", "attention") else "failed",
                      "m": result["summary"], "d": json_param(result.get("detail", {})),
                      "b": json_param(list(batch_ids))})
        stamp = "last_tested_at" if kind == "test" else "last_run_at"
        conn.execute(text(f"""UPDATE ops.connections SET status=:s,status_detail=:m,
                              {stamp}=now(),updated_at=now() WHERE id=:id"""),
                     {"id": connection_id, "s": status, "m": result["summary"]})


def run_test(connection_id):
    connection = load_connection(connection_id)
    run_id = start_run(connection_id, "test", "manual")
    try:
        result = test(connection)
    except ServiceError as error:
        extra = {"refused": error.code} if isinstance(error, Refused) else {}
        result = outcome("failed", scrub(error.message, unseal(connection["secrets"])), **extra)
    finish_run(run_id, connection_id, "test", result)
    return dict(result, run_id=str(run_id))


def run_sync_job(payload, job_id, emit):
    """The worker's side of a sync: import what is new and record the run."""
    connection_id = payload["connection_id"]
    connection = load_connection(connection_id)
    run_id = start_run(connection_id, "sync", payload.get("trigger", "manual"), job_id)
    emit("syncing", {"connection": connection["name"]})
    try:
        batches, summary = sync(connection, emit)
    except Exception as error:
        message = error.message if isinstance(error, ServiceError) else (
            f"The sync stopped ({type(error).__name__}).")
        message = scrub(message, unseal(connection["secrets"]))
        finish_run(run_id, connection_id, "sync", outcome("failed", message))
        raise ServiceError("sync_failed", message, 502) from error
    status = "attention" if CONNECTORS[connection["connector"]].get("statements") else "ok"
    finish_run(run_id, connection_id, "sync", outcome(status, summary, batches=batches),
               [b["id"] for b in batches])
    return {"status": "succeeded", "type": "connection_sync", "connection_id": connection_id,
            "run_id": str(run_id), "summary": summary, "batches": batches}


def queue_due():
    """Queue a sync for each enabled file connection whose scheduled time has come. The next
    time is claimed first, so two workers never queue the same run."""
    from sqlalchemy import text

    from app.db import all_rows, engine
    from app.jobs import submit
    from app.platform.actor import acting_as, system_actor

    for row in all_rows("""SELECT * FROM ops.connections WHERE enabled AND schedule<>'manual'
                           AND next_run_at IS NOT NULL AND next_run_at<=now()"""):
        with engine().begin() as conn:
            claimed = conn.execute(
                text("""UPDATE ops.connections SET next_run_at=:n WHERE id=:id
                        AND next_run_at<=now() RETURNING id"""),
                {"id": row["id"], "n": next_run(row["schedule"], row["schedule_time"])}).first()
        if not claimed or not CONNECTORS.get(row["connector"], {}).get("syncs") \
                or not type_enabled(row["connector"]):
            continue
        with acting_as(system_actor(SCHEDULE)):
            submit("connection_sync", {"connection_id": str(row["id"]), "trigger": "schedule"})
