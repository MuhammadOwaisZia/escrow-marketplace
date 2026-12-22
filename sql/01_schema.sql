-- =====================================================================
-- 01_schema.sql  --  Freelancer Marketplace with Escrow Payments
-- Object-relational schema: composite types, arrays, ENUMs and
-- table inheritance (users -> client / freelancer,
--                    payment -> deposit / release_payment / refund).
-- Run order: 01 -> 02 -> 03 -> 04 -> 05, load data, then 06_indexes.sql
-- =====================================================================

SET client_min_messages = warning;
DROP SCHEMA IF EXISTS escrow CASCADE;
CREATE SCHEMA escrow;
SET search_path = escrow, public;
-- New sessions on this database (pgAdmin, psql, the app) find the tables without a prefix.
DO $$ BEGIN
    EXECUTE format('ALTER DATABASE %I SET search_path = escrow, public', current_database());
END $$;

-- ---------------------------------------------------------------------
-- Custom types
-- ---------------------------------------------------------------------
-- Composite type: a postal address stored inside one column.
CREATE TYPE address_t AS (
    street      text,
    city        text,
    country     text,
    postal_code text
);

CREATE TYPE user_role        AS ENUM ('client', 'freelancer', 'arbitrator', 'admin');
CREATE TYPE job_status       AS ENUM ('open', 'in_progress', 'completed', 'cancelled');
CREATE TYPE bid_status       AS ENUM ('pending', 'accepted', 'rejected', 'withdrawn');
-- Escrow life-cycle of one milestone:
--   pending -> funded -> submitted -> released
--                 \           \-> disputed -> released | refunded
--                  \-> refunded
CREATE TYPE milestone_status AS ENUM ('pending', 'funded', 'submitted', 'released', 'refunded', 'disputed');
CREATE TYPE dispute_status   AS ENUM ('open', 'resolved');
CREATE TYPE dispute_decision AS ENUM ('release', 'refund');

-- ---------------------------------------------------------------------
-- USER hierarchy (inheritance)
-- Arbitrators and admins live in the parent table itself (ONLY users);
-- clients and freelancers live in the child tables.
-- One shared sequence keeps user_id unique across the whole hierarchy.
-- ---------------------------------------------------------------------
CREATE SEQUENCE user_id_seq;

CREATE TABLE users (
    user_id        bigint        NOT NULL DEFAULT nextval('user_id_seq'),
    full_name      text          NOT NULL,
    email          text          NOT NULL,
    role           user_role     NOT NULL,
    address        address_t,
    wallet_balance numeric(14,2) NOT NULL DEFAULT 0,
    created_at     timestamptz   NOT NULL DEFAULT now(),
    -- CHECK constraints ARE inherited by child tables:
    CONSTRAINT users_wallet_non_negative CHECK (wallet_balance >= 0),
    CONSTRAINT users_email_format        CHECK (email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$')
);
-- PRIMARY KEY / UNIQUE are NOT inherited, so each table declares its own.
ALTER TABLE users ADD CONSTRAINT users_pk PRIMARY KEY (user_id);
ALTER TABLE users ADD CONSTRAINT users_email_uq UNIQUE (email);
ALTER TABLE users ADD CONSTRAINT users_role_staff CHECK (role IN ('arbitrator', 'admin')) NO INHERIT;

CREATE TABLE client (
    company_name text,
    jobs_posted  integer NOT NULL DEFAULT 0 CHECK (jobs_posted >= 0),
    CONSTRAINT client_role_chk CHECK (role = 'client')
) INHERITS (users);
ALTER TABLE client ADD CONSTRAINT client_pk PRIMARY KEY (user_id);
ALTER TABLE client ADD CONSTRAINT client_email_uq UNIQUE (email);

CREATE TABLE freelancer (
    hourly_rate numeric(8,2) NOT NULL DEFAULT 10 CHECK (hourly_rate > 0),
    rating      numeric(3,2) NOT NULL DEFAULT 0  CHECK (rating BETWEEN 0 AND 5),
    skills      text[]       NOT NULL DEFAULT '{}',          -- array type
    headline    text,
    CONSTRAINT freelancer_role_chk CHECK (role = 'freelancer')
) INHERITS (users);
ALTER TABLE freelancer ADD CONSTRAINT freelancer_pk PRIMARY KEY (user_id);
ALTER TABLE freelancer ADD CONSTRAINT freelancer_email_uq UNIQUE (email);

-- ---------------------------------------------------------------------
-- Jobs, bids, milestones
-- ---------------------------------------------------------------------
CREATE TABLE job (
    job_id          bigserial     PRIMARY KEY,
    client_id       bigint        NOT NULL REFERENCES client (user_id),
    freelancer_id   bigint        REFERENCES freelancer (user_id),   -- set when a bid is accepted
    title           text          NOT NULL,
    description     text,
    category        text          NOT NULL DEFAULT 'General',
    required_skills text[]        NOT NULL DEFAULT '{}',
    budget          numeric(12,2) NOT NULL CHECK (budget > 0),
    status          job_status    NOT NULL DEFAULT 'open',
    posted_at       timestamptz   NOT NULL DEFAULT now()
);

CREATE TABLE bid (
    bid_id        bigserial     PRIMARY KEY,
    job_id        bigint        NOT NULL REFERENCES job (job_id),
    freelancer_id bigint        NOT NULL REFERENCES freelancer (user_id),
    amount        numeric(12,2) NOT NULL CHECK (amount > 0),
    message       text,                                       -- the note sent with the bid
    status        bid_status    NOT NULL DEFAULT 'pending',
    created_at    timestamptz   NOT NULL DEFAULT now(),
    CONSTRAINT bid_one_per_freelancer UNIQUE (job_id, freelancer_id)
);

CREATE TABLE milestone (
    milestone_id bigserial        PRIMARY KEY,
    job_id       bigint           NOT NULL REFERENCES job (job_id),
    title        text             NOT NULL,
    amount       numeric(12,2)    NOT NULL CHECK (amount > 0),
    due_date     date,
    status       milestone_status NOT NULL DEFAULT 'pending',
    work_note    text,
    created_at   timestamptz      NOT NULL DEFAULT now(),
    funded_at    timestamptz,
    submitted_at timestamptz,
    closed_at    timestamptz
);

-- ---------------------------------------------------------------------
-- PAYMENT hierarchy (inheritance)
-- SELECT ... FROM payment  returns every deposit, release and refund;
-- tableoid::regclass tells which child a row came from.
-- ---------------------------------------------------------------------
CREATE SEQUENCE payment_id_seq;

CREATE TABLE payment (
    payment_id   bigint        NOT NULL DEFAULT nextval('payment_id_seq'),
    milestone_id bigint        NOT NULL,
    amount       numeric(12,2) NOT NULL,
    status       text          NOT NULL DEFAULT 'completed',
    created_at   timestamptz   NOT NULL DEFAULT now(),
    CONSTRAINT payment_amount_positive CHECK (amount > 0)
);
ALTER TABLE payment ADD CONSTRAINT payment_pk PRIMARY KEY (payment_id);

-- Client money moving INTO escrow
CREATE TABLE deposit (
    client_id bigint NOT NULL REFERENCES client (user_id)
) INHERITS (payment);
ALTER TABLE deposit ADD CONSTRAINT deposit_pk PRIMARY KEY (payment_id);
ALTER TABLE deposit ADD CONSTRAINT deposit_milestone_fk FOREIGN KEY (milestone_id) REFERENCES milestone (milestone_id);

-- Escrow money moving OUT to the freelancer
CREATE TABLE release_payment (
    freelancer_id bigint      NOT NULL REFERENCES freelancer (user_id),
    approved_by   bigint      NOT NULL,           -- client or arbitrator who approved it
    approved_at   timestamptz NOT NULL DEFAULT now()
) INHERITS (payment);
ALTER TABLE release_payment ADD CONSTRAINT release_pk PRIMARY KEY (payment_id);
ALTER TABLE release_payment ADD CONSTRAINT release_milestone_fk FOREIGN KEY (milestone_id) REFERENCES milestone (milestone_id);

-- Escrow money moving BACK to the client
CREATE TABLE refund (
    client_id bigint NOT NULL REFERENCES client (user_id),
    reason    text   NOT NULL
) INHERITS (payment);
ALTER TABLE refund ADD CONSTRAINT refund_pk PRIMARY KEY (payment_id);
ALTER TABLE refund ADD CONSTRAINT refund_milestone_fk FOREIGN KEY (milestone_id) REFERENCES milestone (milestone_id);

-- Last line of defence against double payment: even if the application
-- logic were wrong, a milestone can be funded, released or refunded once.
CREATE UNIQUE INDEX deposit_one_per_milestone ON deposit (milestone_id);
CREATE UNIQUE INDEX release_one_per_milestone ON release_payment (milestone_id);
CREATE UNIQUE INDEX refund_one_per_milestone  ON refund (milestone_id);

-- ---------------------------------------------------------------------
-- Disputes
-- ---------------------------------------------------------------------
CREATE TABLE dispute (
    dispute_id    bigserial        PRIMARY KEY,
    milestone_id  bigint           NOT NULL REFERENCES milestone (milestone_id),
    raised_by     bigint           NOT NULL,                 -- client or freelancer
    arbitrator_id bigint           REFERENCES users (user_id), -- staff rows live in ONLY users
    reason        text             NOT NULL,
    evidence      text[]           NOT NULL DEFAULT '{}',
    status        dispute_status   NOT NULL DEFAULT 'open',
    decision      dispute_decision,
    decision_note text,
    opened_at     timestamptz      NOT NULL DEFAULT now(),
    resolved_at   timestamptz,
    CONSTRAINT dispute_decision_when_resolved CHECK ((status = 'resolved') = (decision IS NOT NULL))
);
CREATE UNIQUE INDEX dispute_one_open_per_milestone ON dispute (milestone_id) WHERE status = 'open';

-- ---------------------------------------------------------------------
-- Audit log: every money movement and status change is written here
-- by triggers (see 04_triggers.sql).
-- ---------------------------------------------------------------------
CREATE TABLE audit_log (
    log_id      bigserial   PRIMARY KEY,
    table_name  text        NOT NULL,
    record_id   bigint,
    action      text        NOT NULL,      -- INSERT / UPDATE / DELETE
    old_value   jsonb,
    new_value   jsonb,
    app_user_id bigint,                    -- marketplace user who caused it (set by procedures)
    db_user     text        NOT NULL DEFAULT current_user,
    txid        bigint      NOT NULL DEFAULT txid_current(),
    changed_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- ---------------------------------------------------------------------
-- Schema version. The app checks it on start and asks you to re-run
-- scripts/setup_db.py when the database is older than the code.
--   1 = first release   2 = bid.message, new demo users
-- ---------------------------------------------------------------------
CREATE TABLE schema_info (
    version  integer     NOT NULL,
    built_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO schema_info (version) VALUES (2);
