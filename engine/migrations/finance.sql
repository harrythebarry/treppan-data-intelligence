-- Finance star schema. Every row belongs to one load (batch). Facts are transactions at
-- their natural grain; views are the only objects the model reader can query.

CREATE TABLE analytics.dim_entity (
    batch_id uuid NOT NULL REFERENCES ops.batches, entity_code text NOT NULL,
    entity_name text NOT NULL, business text NOT NULL, country text NOT NULL,
    currency text NOT NULL, PRIMARY KEY(batch_id, entity_code)
);
CREATE TABLE analytics.dim_project (
    batch_id uuid NOT NULL REFERENCES ops.batches, project_code text NOT NULL,
    project_name text NOT NULL, entity_code text NOT NULL, location text,
    project_type text, status text NOT NULL, launch_date date, handover_date date,
    total_units integer NOT NULL DEFAULT 0, PRIMARY KEY(batch_id, project_code)
);
CREATE TABLE analytics.dim_unit (
    batch_id uuid NOT NULL REFERENCES ops.batches, unit_code text NOT NULL,
    project_code text NOT NULL, unit_type text NOT NULL, floor integer,
    area_sqft numeric(12,2), list_price_aed numeric(18,2), status text NOT NULL,
    PRIMARY KEY(batch_id, unit_code)
);
CREATE TABLE analytics.dim_customer (
    batch_id uuid NOT NULL REFERENCES ops.batches, customer_code text NOT NULL,
    customer_name text NOT NULL, segment text, PRIMARY KEY(batch_id, customer_code)
);
CREATE TABLE analytics.dim_vendor (
    batch_id uuid NOT NULL REFERENCES ops.batches, vendor_code text NOT NULL,
    vendor_name text NOT NULL, category text, PRIMARY KEY(batch_id, vendor_code)
);
CREATE TABLE analytics.dim_account (
    batch_id uuid NOT NULL REFERENCES ops.batches, account_code text NOT NULL,
    account_name text NOT NULL, account_class text NOT NULL, statement_line text,
    PRIMARY KEY(batch_id, account_code)
);
CREATE TABLE analytics.dim_bank_account (
    batch_id uuid NOT NULL REFERENCES ops.batches, bank_account_code text NOT NULL,
    bank_name text NOT NULL, account_label text NOT NULL, entity_code text NOT NULL,
    project_code text, account_type text NOT NULL, currency text NOT NULL,
    gl_account_code text NOT NULL, opening_date date NOT NULL,
    opening_balance_aed numeric(18,2) NOT NULL, PRIMARY KEY(batch_id, bank_account_code)
);
CREATE TABLE analytics.dim_person (
    batch_id uuid NOT NULL REFERENCES ops.batches, person_code text NOT NULL,
    person_name text NOT NULL, title text NOT NULL, department text NOT NULL,
    businesses text, projects text, persona boolean NOT NULL DEFAULT false,
    PRIMARY KEY(batch_id, person_code)
);

CREATE TABLE analytics.fact_gl_entry (
    batch_id uuid NOT NULL REFERENCES ops.batches, entry_id bigint NOT NULL,
    doc_no text NOT NULL, posting_date date NOT NULL, entity_code text NOT NULL,
    account_code text NOT NULL, project_code text, cost_centre text, description text,
    source text NOT NULL, debit_aed numeric(18,2) NOT NULL, credit_aed numeric(18,2) NOT NULL,
    currency text NOT NULL, amount_local numeric(18,2) NOT NULL,
    PRIMARY KEY(batch_id, entry_id)
);
CREATE INDEX ON analytics.fact_gl_entry(batch_id, entity_code, posting_date);
CREATE INDEX ON analytics.fact_gl_entry(batch_id, account_code);

CREATE TABLE analytics.fact_sale_contract (
    batch_id uuid NOT NULL REFERENCES ops.batches, contract_no text NOT NULL,
    unit_code text NOT NULL, project_code text NOT NULL, entity_code text NOT NULL,
    customer_code text NOT NULL, contract_date date NOT NULL, broker text,
    contract_value_aed numeric(18,2) NOT NULL, PRIMARY KEY(batch_id, contract_no)
);
CREATE TABLE analytics.fact_installment (
    batch_id uuid NOT NULL REFERENCES ops.batches, installment_id text NOT NULL,
    contract_no text NOT NULL, unit_code text NOT NULL, project_code text NOT NULL,
    entity_code text NOT NULL, customer_code text NOT NULL, milestone text NOT NULL,
    due_date date NOT NULL, amount_aed numeric(18,2) NOT NULL,
    PRIMARY KEY(batch_id, installment_id)
);
CREATE INDEX ON analytics.fact_installment(batch_id, project_code, due_date);

CREATE TABLE analytics.fact_ar_invoice (
    batch_id uuid NOT NULL REFERENCES ops.batches, invoice_no text NOT NULL,
    entity_code text NOT NULL, project_code text, unit_code text,
    customer_code text NOT NULL, installment_id text, revenue_type text NOT NULL,
    invoice_date date NOT NULL, due_date date NOT NULL, status text NOT NULL,
    net_aed numeric(18,2) NOT NULL, vat_aed numeric(18,2) NOT NULL,
    total_aed numeric(18,2) NOT NULL, PRIMARY KEY(batch_id, invoice_no)
);
CREATE INDEX ON analytics.fact_ar_invoice(batch_id, installment_id);
CREATE TABLE analytics.fact_ar_receipt (
    batch_id uuid NOT NULL REFERENCES ops.batches, receipt_no text NOT NULL,
    invoice_no text NOT NULL, entity_code text NOT NULL, receipt_date date NOT NULL,
    amount_aed numeric(18,2) NOT NULL, bank_account_code text NOT NULL,
    PRIMARY KEY(batch_id, receipt_no)
);
CREATE INDEX ON analytics.fact_ar_receipt(batch_id, invoice_no);

CREATE TABLE analytics.fact_ap_invoice (
    batch_id uuid NOT NULL REFERENCES ops.batches, invoice_no text NOT NULL,
    entity_code text NOT NULL, project_code text, vendor_code text NOT NULL,
    cost_category text NOT NULL, invoice_date date NOT NULL, due_date date NOT NULL,
    net_aed numeric(18,2) NOT NULL, vat_aed numeric(18,2) NOT NULL,
    total_aed numeric(18,2) NOT NULL, PRIMARY KEY(batch_id, invoice_no)
);
CREATE TABLE analytics.fact_ap_payment (
    batch_id uuid NOT NULL REFERENCES ops.batches, payment_no text NOT NULL,
    invoice_no text NOT NULL, entity_code text NOT NULL, payment_date date NOT NULL,
    amount_aed numeric(18,2) NOT NULL, bank_account_code text NOT NULL,
    PRIMARY KEY(batch_id, payment_no)
);
CREATE INDEX ON analytics.fact_ap_payment(batch_id, invoice_no);

CREATE TABLE analytics.fact_bank_txn (
    batch_id uuid NOT NULL REFERENCES ops.batches, txn_id text NOT NULL,
    bank_account_code text NOT NULL, entity_code text NOT NULL, txn_date date NOT NULL,
    description text, amount_aed numeric(18,2) NOT NULL, cash_flow_category text NOT NULL,
    counterparty_type text, counterparty_code text, counterparty_name text,
    project_code text, matched_doc_no text, reconciled_date date,
    PRIMARY KEY(batch_id, txn_id)
);
CREATE INDEX ON analytics.fact_bank_txn(batch_id, bank_account_code, txn_date);

CREATE TABLE analytics.fact_project_budget (
    batch_id uuid NOT NULL REFERENCES ops.batches, project_code text NOT NULL,
    cost_category text NOT NULL, budget_aed numeric(18,2) NOT NULL,
    committed_aed numeric(18,2) NOT NULL, brought_forward_aed numeric(18,2) NOT NULL DEFAULT 0,
    PRIMARY KEY(batch_id, project_code, cost_category)
);
CREATE TABLE analytics.fact_vat_return (
    batch_id uuid NOT NULL REFERENCES ops.batches, return_id text NOT NULL,
    entity_code text NOT NULL, tax_period text NOT NULL, period_start date NOT NULL,
    period_end date NOT NULL, due_date date NOT NULL, status text NOT NULL,
    filed_date date, paid_date date, filed_output_vat_aed numeric(18,2),
    filed_input_vat_aed numeric(18,2), filed_net_vat_aed numeric(18,2),
    blocked_reason text, PRIMARY KEY(batch_id, return_id)
);
CREATE TABLE analytics.fact_period_close (
    batch_id uuid NOT NULL REFERENCES ops.batches, entity_code text NOT NULL,
    period_month date NOT NULL, status text NOT NULL, closed_date date,
    PRIMARY KEY(batch_id, entity_code, period_month)
);
CREATE TABLE analytics.fact_control_total (
    batch_id uuid NOT NULL REFERENCES ops.batches, control_id text NOT NULL,
    source_report text NOT NULL, expected_aed numeric(18,2) NOT NULL,
    PRIMARY KEY(batch_id, control_id)
);

-- Scope: the load, its as-of date, the caller's access and the active filters are
-- transaction-local settings. A view never returns a row outside them.
CREATE VIEW analytics._scope AS
SELECT NULLIF(current_setting('syncra.batch_id', true), '')::uuid AS batch_id,
       NULLIF(current_setting('syncra.as_of', true), '')::date AS as_of,
       NULLIF(current_setting('syncra.allowed_businesses', true), '') AS allowed_businesses,
       NULLIF(current_setting('syncra.business', true), '') AS f_business,
       NULLIF(current_setting('syncra.entity', true), '') AS f_entity;

CREATE FUNCTION analytics.project_ok(p text) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT COALESCE(
        (NULLIF(current_setting('syncra.allowed_projects', true), '') = '*'
         OR p = ANY(string_to_array(NULLIF(current_setting('syncra.allowed_projects', true), ''), '|')))
        AND (NULLIF(current_setting('syncra.project', true), '') IS NULL
             OR p = NULLIF(current_setting('syncra.project', true), '')), false)
$$;

CREATE VIEW analytics._entities AS
SELECT e.batch_id, e.entity_code, e.entity_name, e.business, e.country, e.currency, s.as_of
FROM analytics.dim_entity e JOIN analytics._scope s ON s.batch_id = e.batch_id
WHERE s.allowed_businesses IS NOT NULL
  AND (s.allowed_businesses = '*'
       OR e.business = ANY(string_to_array(s.allowed_businesses, '|')))
  AND (s.f_business IS NULL OR e.business = s.f_business)
  AND (s.f_entity IS NULL OR e.entity_code = s.f_entity);

CREATE VIEW analytics.v_entities AS
SELECT business, entity_code AS entity, entity_name, country, currency FROM analytics._entities;

CREATE VIEW analytics.v_projects AS
SELECT e.business, e.entity_code AS entity, p.project_code AS project, p.project_name,
       p.location, p.project_type, p.status AS project_status, p.launch_date,
       p.handover_date, p.total_units
FROM analytics.dim_project p
JOIN analytics._entities e ON e.batch_id = p.batch_id AND e.entity_code = p.entity_code
WHERE analytics.project_ok(p.project_code);

CREATE VIEW analytics.v_people AS
SELECT d.person_code, d.person_name, d.title, d.department, d.businesses, d.projects, d.persona
FROM analytics.dim_person d JOIN analytics._scope s ON s.batch_id = d.batch_id;

CREATE VIEW analytics.v_cash_movements AS
SELECT t.txn_id, t.txn_date, date_trunc('month', t.txn_date)::date AS month,
       to_char(t.txn_date, 'YYYY-"Q"Q') AS quarter,
       b.bank_account_code AS bank_account, b.bank_name, b.account_label, b.account_type,
       e.business, e.entity_code AS entity, e.entity_name,
       t.project_code AS project, p.project_name,
       t.cash_flow_category,
       CASE WHEN t.amount_aed >= 0 THEN 'Receipt' ELSE 'Payment' END AS direction,
       t.counterparty_type, COALESCE(t.counterparty_name, 'Not recorded') AS counterparty,
       t.description, t.amount_aed,
       GREATEST(t.amount_aed, 0) AS receipt_aed, GREATEST(-t.amount_aed, 0) AS payment_aed,
       t.matched_doc_no, t.reconciled_date
FROM analytics.fact_bank_txn t
JOIN analytics.dim_bank_account b
  ON b.batch_id = t.batch_id AND b.bank_account_code = t.bank_account_code
JOIN analytics._entities e ON e.batch_id = t.batch_id AND e.entity_code = t.entity_code
LEFT JOIN analytics.dim_project p ON p.batch_id = t.batch_id AND p.project_code = t.project_code
WHERE analytics.project_ok(t.project_code);

CREATE VIEW analytics.v_bank_position AS
WITH moves AS (
    SELECT batch_id, bank_account_code, SUM(amount_aed) AS net, MAX(txn_date) AS last_txn_date,
           MAX(reconciled_date) AS last_reconciled_date,
           COUNT(*) FILTER (WHERE reconciled_date IS NULL) AS unreconciled_lines,
           COALESCE(SUM(amount_aed) FILTER (WHERE matched_doc_no IS NULL), 0) AS unmatched_aed,
           COALESCE(SUM(ABS(amount_aed)) FILTER (WHERE reconciled_date IS NULL), 0)
               AS unreconciled_aed
    FROM analytics.fact_bank_txn GROUP BY batch_id, bank_account_code
), ledger AS (
    SELECT batch_id, account_code, SUM(debit_aed - credit_aed) AS balance
    FROM analytics.fact_gl_entry GROUP BY batch_id, account_code
)
SELECT b.bank_account_code AS bank_account, b.bank_name, b.account_label, b.account_type,
       e.business, e.entity_code AS entity, e.entity_name,
       b.project_code AS project, p.project_name, b.currency,
       b.opening_balance_aed + COALESCE(m.net, 0) AS balance_aed,
       CASE WHEN b.account_type = 'Operating'
            THEN b.opening_balance_aed + COALESCE(m.net, 0) ELSE 0 END AS free_cash_aed,
       CASE WHEN b.account_type <> 'Operating'
            THEN b.opening_balance_aed + COALESCE(m.net, 0) ELSE 0 END AS restricted_cash_aed,
       COALESCE(l.balance, 0) AS ledger_balance_aed,
       b.opening_balance_aed + COALESCE(m.net, 0) - COALESCE(l.balance, 0)
           AS statement_less_ledger_aed,
       COALESCE(m.unmatched_aed, 0) AS unmatched_aed,
       COALESCE(m.unreconciled_lines, 0) AS unreconciled_lines,
       COALESCE(m.unreconciled_aed, 0) AS unreconciled_aed,
       m.last_txn_date, m.last_reconciled_date,
       e.as_of - m.last_reconciled_date AS days_since_reconciled
FROM analytics.dim_bank_account b
JOIN analytics._entities e ON e.batch_id = b.batch_id AND e.entity_code = b.entity_code
LEFT JOIN moves m ON m.batch_id = b.batch_id AND m.bank_account_code = b.bank_account_code
LEFT JOIN ledger l ON l.batch_id = b.batch_id AND l.account_code = b.gl_account_code
LEFT JOIN analytics.dim_project p ON p.batch_id = b.batch_id AND p.project_code = b.project_code
WHERE analytics.project_ok(b.project_code);

CREATE VIEW analytics.v_cash_monthly AS
WITH months AS (
    SELECT b.batch_id, b.bank_account_code, gs::date AS month
    FROM analytics.dim_bank_account b
    JOIN analytics._scope s ON s.batch_id = b.batch_id
    CROSS JOIN LATERAL generate_series(
        date_trunc('month', b.opening_date::timestamp),
        date_trunc('month', s.as_of::timestamp), interval '1 month') gs
), moves AS (
    SELECT t.batch_id, t.bank_account_code, date_trunc('month', t.txn_date)::date AS month,
           SUM(t.amount_aed) AS net
    FROM analytics.fact_bank_txn t JOIN analytics._scope s ON s.batch_id = t.batch_id
    GROUP BY 1, 2, 3
)
SELECT m.month, to_char(m.month, 'YYYY-"Q"Q') AS quarter,
       b.bank_account_code AS bank_account, b.bank_name, b.account_label, b.account_type,
       e.business, e.entity_code AS entity, e.entity_name, b.project_code AS project,
       p.project_name,
       COALESCE(v.net, 0) AS net_movement_aed,
       b.opening_balance_aed + SUM(COALESCE(v.net, 0))
           OVER (PARTITION BY b.bank_account_code ORDER BY m.month) AS closing_balance_aed
FROM months m
JOIN analytics.dim_bank_account b
  ON b.batch_id = m.batch_id AND b.bank_account_code = m.bank_account_code
JOIN analytics._entities e ON e.batch_id = b.batch_id AND e.entity_code = b.entity_code
LEFT JOIN moves v ON v.batch_id = m.batch_id AND v.bank_account_code = m.bank_account_code
     AND v.month = m.month
LEFT JOIN analytics.dim_project p ON p.batch_id = b.batch_id AND p.project_code = b.project_code
WHERE analytics.project_ok(b.project_code);

CREATE VIEW analytics.v_bank_unreconciled AS
SELECT t.txn_id, t.txn_date, b.bank_account_code AS bank_account, b.bank_name,
       b.account_label, b.account_type, e.business, e.entity_code AS entity, e.entity_name,
       t.project_code AS project, p.project_name, t.description,
       COALESCE(t.counterparty_name, 'Not recorded') AS counterparty,
       t.amount_aed, ABS(t.amount_aed) AS abs_amount_aed,
       CASE WHEN t.matched_doc_no IS NULL THEN 'No ledger document' ELSE 'Matched, not signed off'
       END AS reconciliation_state,
       e.as_of - t.txn_date AS days_outstanding,
       CASE WHEN e.as_of - t.txn_date <= 7 THEN '0-7 days'
            WHEN e.as_of - t.txn_date <= 14 THEN '8-14 days'
            WHEN e.as_of - t.txn_date <= 30 THEN '15-30 days'
            ELSE 'Over 30 days' END AS age_bucket
FROM analytics.fact_bank_txn t
JOIN analytics.dim_bank_account b
  ON b.batch_id = t.batch_id AND b.bank_account_code = t.bank_account_code
JOIN analytics._entities e ON e.batch_id = t.batch_id AND e.entity_code = t.entity_code
LEFT JOIN analytics.dim_project p ON p.batch_id = t.batch_id AND p.project_code = t.project_code
WHERE t.reconciled_date IS NULL AND analytics.project_ok(t.project_code);

CREATE VIEW analytics.v_receivables AS
WITH received AS (
    SELECT batch_id, invoice_no, SUM(amount_aed) AS received_aed, MAX(receipt_date) AS last_receipt
    FROM analytics.fact_ar_receipt GROUP BY batch_id, invoice_no
)
SELECT i.invoice_no, i.invoice_date, i.due_date,
       date_trunc('month', i.invoice_date)::date AS month,
       to_char(i.invoice_date, 'YYYY-"Q"Q') AS quarter,
       date_trunc('month', i.due_date)::date AS due_month,
       e.business, e.entity_code AS entity, e.entity_name,
       i.project_code AS project, p.project_name, i.unit_code AS unit, u.unit_type,
       i.customer_code, c.customer_name AS customer, c.segment AS customer_segment,
       i.revenue_type, i.status AS invoice_status,
       i.total_aed AS invoice_aed, COALESCE(r.received_aed, 0) AS received_aed,
       i.total_aed - COALESCE(r.received_aed, 0) AS open_aed,
       CASE WHEN i.due_date < e.as_of THEN i.total_aed - COALESCE(r.received_aed, 0) ELSE 0 END
           AS overdue_aed,
       CASE WHEN i.invoice_date > e.as_of - 90 THEN i.total_aed ELSE 0 END AS invoiced_90d_aed,
       GREATEST(e.as_of - i.due_date, 0) AS days_overdue,
       CASE WHEN i.due_date >= e.as_of THEN 'Not due'
            WHEN e.as_of - i.due_date <= 30 THEN '1-30 days'
            WHEN e.as_of - i.due_date <= 60 THEN '31-60 days'
            WHEN e.as_of - i.due_date <= 90 THEN '61-90 days'
            ELSE 'Over 90 days' END AS ageing_bucket,
       r.last_receipt AS last_receipt_date
FROM analytics.fact_ar_invoice i
JOIN analytics._entities e ON e.batch_id = i.batch_id AND e.entity_code = i.entity_code
JOIN analytics.dim_customer c ON c.batch_id = i.batch_id AND c.customer_code = i.customer_code
LEFT JOIN received r ON r.batch_id = i.batch_id AND r.invoice_no = i.invoice_no
LEFT JOIN analytics.dim_project p ON p.batch_id = i.batch_id AND p.project_code = i.project_code
LEFT JOIN analytics.dim_unit u ON u.batch_id = i.batch_id AND u.unit_code = i.unit_code
WHERE analytics.project_ok(i.project_code);

CREATE VIEW analytics.v_collections AS
WITH billed AS (
    SELECT batch_id, installment_id, MIN(invoice_no) AS invoice_no,
           MIN(invoice_date) AS invoice_date
    FROM analytics.fact_ar_invoice WHERE installment_id IS NOT NULL
    GROUP BY batch_id, installment_id
), received AS (
    SELECT i.batch_id, i.installment_id, SUM(r.amount_aed) AS received_aed
    FROM analytics.fact_ar_receipt r
    JOIN analytics.fact_ar_invoice i ON i.batch_id = r.batch_id AND i.invoice_no = r.invoice_no
    WHERE i.installment_id IS NOT NULL
    GROUP BY i.batch_id, i.installment_id
)
SELECT n.installment_id, n.contract_no, n.due_date,
       date_trunc('month', n.due_date)::date AS month,
       to_char(n.due_date, 'YYYY-"Q"Q') AS quarter,
       date_trunc('week', n.due_date)::date AS due_week,
       e.business, e.entity_code AS entity, e.entity_name,
       n.project_code AS project, p.project_name, n.unit_code AS unit, u.unit_type,
       c.customer_name AS customer, n.milestone,
       CASE WHEN n.due_date <= e.as_of THEN 'Due' ELSE 'Scheduled' END AS plan_state,
       i.invoice_no, i.invoice_date,
       CASE WHEN i.invoice_no IS NULL THEN 'Not invoiced'
            WHEN i.invoice_date > n.due_date THEN 'Invoiced late'
            ELSE 'Invoiced on time' END AS invoicing_state,
       n.amount_aed AS due_aed,
       LEAST(COALESCE(r.received_aed, 0), n.amount_aed) AS collected_aed,
       n.amount_aed - LEAST(COALESCE(r.received_aed, 0), n.amount_aed) AS shortfall_aed
FROM analytics.fact_installment n
JOIN analytics._entities e ON e.batch_id = n.batch_id AND e.entity_code = n.entity_code
JOIN analytics.dim_customer c ON c.batch_id = n.batch_id AND c.customer_code = n.customer_code
LEFT JOIN billed i ON i.batch_id = n.batch_id AND i.installment_id = n.installment_id
LEFT JOIN received r ON r.batch_id = n.batch_id AND r.installment_id = n.installment_id
LEFT JOIN analytics.dim_project p ON p.batch_id = n.batch_id AND p.project_code = n.project_code
LEFT JOIN analytics.dim_unit u ON u.batch_id = n.batch_id AND u.unit_code = n.unit_code
WHERE analytics.project_ok(n.project_code);

CREATE VIEW analytics.v_payables AS
WITH paid AS (
    SELECT batch_id, invoice_no, SUM(amount_aed) AS paid_aed
    FROM analytics.fact_ap_payment GROUP BY batch_id, invoice_no
)
SELECT i.invoice_no, i.invoice_date, i.due_date,
       date_trunc('month', i.invoice_date)::date AS month,
       to_char(i.invoice_date, 'YYYY-"Q"Q') AS quarter,
       date_trunc('week', i.due_date)::date AS due_week,
       e.business, e.entity_code AS entity, e.entity_name,
       i.project_code AS project, p.project_name,
       i.vendor_code, v.vendor_name AS vendor, v.category AS vendor_category, i.cost_category,
       i.total_aed AS invoice_aed, COALESCE(d.paid_aed, 0) AS paid_aed,
       i.total_aed - COALESCE(d.paid_aed, 0) AS open_aed,
       CASE WHEN i.due_date < e.as_of THEN i.total_aed - COALESCE(d.paid_aed, 0) ELSE 0 END
           AS overdue_aed,
       CASE WHEN i.due_date >= e.as_of AND i.due_date < e.as_of + 30
            THEN i.total_aed - COALESCE(d.paid_aed, 0) ELSE 0 END AS due_30d_aed,
       CASE WHEN i.invoice_date > e.as_of - 90 THEN i.total_aed ELSE 0 END AS purchases_90d_aed,
       GREATEST(e.as_of - i.due_date, 0) AS days_overdue,
       CASE WHEN i.due_date >= e.as_of THEN 'Not due'
            WHEN e.as_of - i.due_date <= 30 THEN '1-30 days'
            WHEN e.as_of - i.due_date <= 60 THEN '31-60 days'
            WHEN e.as_of - i.due_date <= 90 THEN '61-90 days'
            ELSE 'Over 90 days' END AS ageing_bucket
FROM analytics.fact_ap_invoice i
JOIN analytics._entities e ON e.batch_id = i.batch_id AND e.entity_code = i.entity_code
JOIN analytics.dim_vendor v ON v.batch_id = i.batch_id AND v.vendor_code = i.vendor_code
LEFT JOIN paid d ON d.batch_id = i.batch_id AND d.invoice_no = i.invoice_no
LEFT JOIN analytics.dim_project p ON p.batch_id = i.batch_id AND p.project_code = i.project_code
WHERE analytics.project_ok(i.project_code);

CREATE VIEW analytics.v_gl AS
SELECT g.entry_id, g.doc_no, g.posting_date,
       date_trunc('month', g.posting_date)::date AS month,
       to_char(g.posting_date, 'YYYY-"Q"Q') AS quarter,
       e.business, e.entity_code AS entity, e.entity_name,
       g.project_code AS project, p.project_name,
       g.account_code, a.account_name, a.account_class,
       COALESCE(a.statement_line, 'Balance sheet') AS statement_line,
       g.cost_centre, g.description, g.source,
       g.debit_aed, g.credit_aed, g.debit_aed - g.credit_aed AS amount_aed,
       CASE WHEN a.account_class = 'Revenue' THEN g.credit_aed - g.debit_aed ELSE 0 END
           AS revenue_aed,
       CASE WHEN a.statement_line = 'Cost of sales' THEN g.debit_aed - g.credit_aed ELSE 0 END
           AS cost_of_sales_aed,
       CASE WHEN a.account_class = 'Expense' AND a.statement_line <> 'Cost of sales'
            THEN g.debit_aed - g.credit_aed ELSE 0 END AS operating_cost_aed,
       CASE WHEN a.account_class IN ('Revenue', 'Expense') THEN g.credit_aed - g.debit_aed
            ELSE 0 END AS result_aed,
       g.currency, g.amount_local
FROM analytics.fact_gl_entry g
JOIN analytics._entities e ON e.batch_id = g.batch_id AND e.entity_code = g.entity_code
JOIN analytics.dim_account a ON a.batch_id = g.batch_id AND a.account_code = g.account_code
LEFT JOIN analytics.dim_project p ON p.batch_id = g.batch_id AND p.project_code = g.project_code
WHERE analytics.project_ok(g.project_code);

CREATE VIEW analytics.v_sales AS
SELECT s.contract_no, s.contract_date,
       date_trunc('month', s.contract_date)::date AS month,
       to_char(s.contract_date, 'YYYY-"Q"Q') AS quarter,
       e.business, e.entity_code AS entity, e.entity_name,
       s.project_code AS project, p.project_name, s.unit_code AS unit, u.unit_type,
       c.customer_name AS customer, COALESCE(s.broker, 'Direct') AS broker,
       u.area_sqft, s.contract_value_aed
FROM analytics.fact_sale_contract s
JOIN analytics._entities e ON e.batch_id = s.batch_id AND e.entity_code = s.entity_code
JOIN analytics.dim_customer c ON c.batch_id = s.batch_id AND c.customer_code = s.customer_code
JOIN analytics.dim_project p ON p.batch_id = s.batch_id AND p.project_code = s.project_code
JOIN analytics.dim_unit u ON u.batch_id = s.batch_id AND u.unit_code = s.unit_code
WHERE analytics.project_ok(s.project_code);

CREATE VIEW analytics.v_project_cost AS
WITH actual AS (
    SELECT batch_id, project_code, cost_category, SUM(net_aed) AS actual_aed
    FROM analytics.fact_ap_invoice WHERE project_code IS NOT NULL
    GROUP BY batch_id, project_code, cost_category
)
SELECT e.business, e.entity_code AS entity, e.entity_name,
       b.project_code AS project, p.project_name, p.status AS project_status,
       b.cost_category, b.budget_aed, b.committed_aed,
       b.brought_forward_aed + COALESCE(a.actual_aed, 0) AS actual_aed,
       b.budget_aed - b.brought_forward_aed - COALESCE(a.actual_aed, 0) AS cost_to_complete_aed
FROM analytics.fact_project_budget b
JOIN analytics.dim_project p ON p.batch_id = b.batch_id AND p.project_code = b.project_code
JOIN analytics._entities e ON e.batch_id = p.batch_id AND e.entity_code = p.entity_code
LEFT JOIN actual a ON a.batch_id = b.batch_id AND a.project_code = b.project_code
     AND a.cost_category = b.cost_category
WHERE analytics.project_ok(b.project_code);

CREATE VIEW analytics.v_project_exposure AS
WITH budget AS (
    SELECT batch_id, project_code, SUM(budget_aed) AS budget_aed,
           SUM(brought_forward_aed) AS brought_forward_aed
    FROM analytics.fact_project_budget GROUP BY batch_id, project_code
), actual AS (
    SELECT batch_id, project_code, SUM(net_aed) AS actual_aed
    FROM analytics.fact_ap_invoice WHERE project_code IS NOT NULL
    GROUP BY batch_id, project_code
), escrow AS (
    SELECT b.batch_id, b.project_code,
           SUM(b.opening_balance_aed) + COALESCE(SUM(t.net), 0) AS escrow_aed
    FROM analytics.dim_bank_account b
    LEFT JOIN (SELECT batch_id, bank_account_code, SUM(amount_aed) AS net
               FROM analytics.fact_bank_txn GROUP BY batch_id, bank_account_code) t
      ON t.batch_id = b.batch_id AND t.bank_account_code = b.bank_account_code
    WHERE b.account_type = 'Escrow' AND b.project_code IS NOT NULL
    GROUP BY b.batch_id, b.project_code
), plan AS (
    SELECT n.batch_id, n.project_code, SUM(n.amount_aed) AS contracted_aed,
           SUM(LEAST(COALESCE(r.received_aed, 0), n.amount_aed)) AS collected_aed
    FROM analytics.fact_installment n
    LEFT JOIN (SELECT i.batch_id, i.installment_id, SUM(x.amount_aed) AS received_aed
               FROM analytics.fact_ar_receipt x
               JOIN analytics.fact_ar_invoice i
                 ON i.batch_id = x.batch_id AND i.invoice_no = x.invoice_no
               WHERE i.installment_id IS NOT NULL
               GROUP BY i.batch_id, i.installment_id) r
      ON r.batch_id = n.batch_id AND r.installment_id = n.installment_id
    GROUP BY n.batch_id, n.project_code
), sold AS (
    SELECT batch_id, project_code, COUNT(*) AS units_sold
    FROM analytics.fact_sale_contract GROUP BY batch_id, project_code
)
SELECT e.business, e.entity_code AS entity, e.entity_name,
       p.project_code AS project, p.project_name, p.status AS project_status,
       p.location, p.handover_date, p.total_units, COALESCE(s.units_sold, 0) AS units_sold,
       COALESCE(b.budget_aed, 0) AS budget_aed,
       COALESCE(b.brought_forward_aed, 0) + COALESCE(a.actual_aed, 0) AS actual_cost_aed,
       COALESCE(b.budget_aed, 0) - COALESCE(b.brought_forward_aed, 0) - COALESCE(a.actual_aed, 0)
           AS cost_to_complete_aed,
       COALESCE(x.escrow_aed, 0) AS escrow_aed,
       COALESCE(n.contracted_aed, 0) - COALESCE(n.collected_aed, 0) AS uncollected_aed,
       COALESCE(b.budget_aed, 0) - COALESCE(b.brought_forward_aed, 0) - COALESCE(a.actual_aed, 0)
           - COALESCE(x.escrow_aed, 0)
           - (COALESCE(n.contracted_aed, 0) - COALESCE(n.collected_aed, 0)) AS exposure_aed
FROM analytics.dim_project p
JOIN analytics._entities e ON e.batch_id = p.batch_id AND e.entity_code = p.entity_code
LEFT JOIN budget b ON b.batch_id = p.batch_id AND b.project_code = p.project_code
LEFT JOIN actual a ON a.batch_id = p.batch_id AND a.project_code = p.project_code
LEFT JOIN escrow x ON x.batch_id = p.batch_id AND x.project_code = p.project_code
LEFT JOIN plan n ON n.batch_id = p.batch_id AND n.project_code = p.project_code
LEFT JOIN sold s ON s.batch_id = p.batch_id AND s.project_code = p.project_code
WHERE analytics.project_ok(p.project_code);

CREATE VIEW analytics.v_vat AS
WITH ledger AS (
    SELECT g.batch_id, g.entity_code, date_trunc('quarter', g.posting_date)::date AS period_start,
           SUM(CASE WHEN a.statement_line = 'Output VAT' THEN g.credit_aed - g.debit_aed ELSE 0 END)
               AS output_vat_aed,
           SUM(CASE WHEN a.statement_line = 'Input VAT' THEN g.debit_aed - g.credit_aed ELSE 0 END)
               AS input_vat_aed
    FROM analytics.fact_gl_entry g
    JOIN analytics.dim_account a ON a.batch_id = g.batch_id AND a.account_code = g.account_code
    WHERE a.statement_line IN ('Output VAT', 'Input VAT') AND g.source <> 'VAT settlement'
    GROUP BY 1, 2, 3
)
SELECT r.return_id, r.tax_period, r.period_start, r.period_end, r.due_date,
       e.business, e.entity_code AS entity, e.entity_name,
       r.status AS return_status, r.filed_date, r.paid_date,
       COALESCE(r.blocked_reason, '') AS blocked_reason,
       COALESCE(l.output_vat_aed, 0) AS output_vat_aed,
       COALESCE(l.input_vat_aed, 0) AS input_vat_aed,
       COALESCE(l.output_vat_aed, 0) - COALESCE(l.input_vat_aed, 0) AS net_vat_aed,
       COALESCE(r.filed_net_vat_aed, 0) AS filed_net_vat_aed,
       CASE WHEN r.filed_net_vat_aed IS NULL THEN 0
            ELSE COALESCE(l.output_vat_aed, 0) - COALESCE(l.input_vat_aed, 0) - r.filed_net_vat_aed
       END AS variance_aed,
       CASE WHEN r.status = 'Blocked' THEN ABS(COALESCE(r.filed_net_vat_aed, 0)) ELSE 0 END
           AS blocked_aed,
       CASE WHEN r.status = 'Blocked' THEN 1 ELSE 0 END AS blocked_returns,
       CASE WHEN r.status IN ('Refund claimed', 'Blocked') THEN ABS(COALESCE(r.filed_net_vat_aed, 0))
            ELSE 0 END AS refund_pending_aed
FROM analytics.fact_vat_return r
JOIN analytics._entities e ON e.batch_id = r.batch_id AND e.entity_code = r.entity_code
LEFT JOIN ledger l ON l.batch_id = r.batch_id AND l.entity_code = r.entity_code
     AND l.period_start = r.period_start
WHERE analytics.project_ok(NULL);

CREATE VIEW analytics.v_period_close AS
SELECT c.period_month AS month, e.business, e.entity_code AS entity, e.entity_name,
       c.status AS close_status, c.closed_date,
       CASE WHEN c.status = 'Open' THEN 1 ELSE 0 END AS open_periods,
       CASE WHEN c.status = 'Open'
            THEN GREATEST(e.as_of - (c.period_month + interval '1 month' - interval '1 day')::date, 0)
            ELSE 0 END AS days_since_period_end
FROM analytics.fact_period_close c
JOIN analytics._entities e ON e.batch_id = c.batch_id AND e.entity_code = c.entity_code
WHERE analytics.project_ok(NULL);

GRANT SELECT ON analytics.v_entities, analytics.v_projects, analytics.v_people,
    analytics.v_cash_movements, analytics.v_bank_position, analytics.v_cash_monthly,
    analytics.v_bank_unreconciled, analytics.v_receivables, analytics.v_collections,
    analytics.v_payables, analytics.v_gl, analytics.v_sales, analytics.v_project_cost,
    analytics.v_project_exposure, analytics.v_vat, analytics.v_period_close
    TO syncra_reader;
