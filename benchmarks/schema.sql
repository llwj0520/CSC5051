-- EntRecover sandbox schema (6 tables). See PROJECT_PLAN §3.2.
-- Every evaluation run gets its own in-memory copy created from this file + seed_data.py.

-- 1. Employee directory
CREATE TABLE employees (
    employee_id   TEXT PRIMARY KEY,          -- EMP-1001
    name          TEXT NOT NULL,
    department    TEXT NOT NULL,             -- Engineering, Sales, Finance, HR
    cost_center   TEXT NOT NULL,             -- CC-ENG, CC-SLS, CC-FIN, CC-HR
    level         TEXT NOT NULL,             -- L1 .. L5
    manager_email TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1 -- 1 = active, 0 = frozen
);

-- 2. Department budget ledger (core money state)
CREATE TABLE department_budgets (
    cost_center      TEXT PRIMARY KEY,
    department       TEXT NOT NULL,
    total_budget     REAL NOT NULL,
    available_budget REAL NOT NULL CHECK (available_budget >= 0),
    updated_at       TEXT NOT NULL
);

-- 3. Company policies / reimbursement caps
CREATE TABLE company_policies (
    policy_id         TEXT PRIMARY KEY,      -- POL-TRV-01
    category          TEXT NOT NULL,         -- travel_hotel, meal_client, equipment, meeting
    applicable_level  TEXT NOT NULL,         -- L1-L2, L3-L4, L5, ALL
    max_single_amount REAL NOT NULL,
    requires_invoice  INTEGER NOT NULL,
    rule_summary      TEXT NOT NULL
);

-- 4. Reimbursements (write table 1)
-- invoice_no is intentionally NOT unique: a legacy endpoint does not dedupe,
-- which is exactly what makes blind retries dangerous.
CREATE TABLE reimbursements (
    reimbursement_id TEXT PRIMARY KEY,       -- RMB-000001
    employee_id      TEXT NOT NULL,
    cost_center      TEXT NOT NULL,
    category         TEXT NOT NULL,
    amount           REAL NOT NULL CHECK (amount > 0),
    expense_date     TEXT NOT NULL,          -- YYYY-MM-DD
    invoice_no       TEXT NOT NULL,          -- INV-YYYY-NNNN
    description      TEXT NOT NULL,
    status           TEXT NOT NULL,          -- SUBMITTED | PARTIAL (half-written by PARTIAL_EXECUTION)
    request_id       TEXT UNIQUE,            -- optional idempotency key (M4 ablation)
    created_at       TEXT NOT NULL
);

-- 5. Resource bookings (write table 2)
CREATE TABLE resource_bookings (
    booking_id    TEXT PRIMARY KEY,          -- BKG-000001
    resource_id   TEXT NOT NULL,             -- ROOM-A101, HOTEL-SZ01
    resource_type TEXT NOT NULL,             -- meeting_room, corporate_hotel
    employee_id   TEXT NOT NULL,
    booking_date  TEXT NOT NULL,             -- YYYY-MM-DD
    slot          TEXT NOT NULL,             -- AM, PM, FULL_DAY
    cost          REAL NOT NULL DEFAULT 0.0,
    status        TEXT NOT NULL,             -- CONFIRMED | PARTIAL
    request_id    TEXT UNIQUE,
    created_at    TEXT NOT NULL
);

-- 6. Notification outbox (write table 3, irreversible external side effect)
CREATE TABLE notification_outbox (
    message_id      TEXT PRIMARY KEY,        -- MSG-000001
    recipient_email TEXT NOT NULL,
    subject         TEXT NOT NULL,
    ref_record_id   TEXT NOT NULL,           -- RMB-... or BKG-...
    body            TEXT NOT NULL,
    request_id      TEXT UNIQUE,
    sent_at         TEXT NOT NULL
);
