-- =====================================================================
-- 05_views_roles.sql  --  Reporting views and role-based access
-- =====================================================================
SET search_path = escrow, public;

-- Open jobs with client info and number of bids (the "job board").
CREATE OR REPLACE VIEW v_job_board AS
SELECT j.job_id, j.title, j.description, j.category, j.required_skills, j.budget,
       j.status, j.posted_at, j.client_id,
       c.full_name AS client_name, c.company_name,
       (SELECT count(*) FROM bid b WHERE b.job_id = j.job_id) AS bid_count
FROM job j
JOIN client c ON c.user_id = j.client_id;

-- Every money movement, one row per wallet it touched.
-- party_id = the user whose wallet changed; direction is from their side.
CREATE OR REPLACE VIEW v_payment_history AS
SELECT d.payment_id, 'deposit'::text AS kind, d.milestone_id, d.amount, d.created_at,
       d.client_id AS party_id, 'out'::text AS direction, NULL::text AS note
FROM deposit d
UNION ALL
SELECT r.payment_id, 'release', r.milestone_id, r.amount, r.created_at,
       r.freelancer_id, 'in', NULL
FROM release_payment r
UNION ALL
SELECT f.payment_id, 'refund', f.milestone_id, f.amount, f.created_at,
       f.client_id, 'in', f.reason
FROM refund f;

-- The same ledger read through the INHERITANCE parent:
-- tableoid::regclass tells which child table each row came from.
CREATE OR REPLACE VIEW v_ledger AS
SELECT p.payment_id, p.tableoid::regclass::text AS kind, p.milestone_id, p.amount, p.created_at,
       m.title AS milestone_title, j.job_id, j.title AS job_title, j.client_id, j.freelancer_id
FROM payment p
JOIN milestone m ON m.milestone_id = p.milestone_id
JOIN job j       ON j.job_id = m.job_id;

-- Top freelancers by money earned through escrow.
CREATE OR REPLACE VIEW v_top_freelancers AS
SELECT f.user_id, f.full_name, f.headline, f.rating, f.hourly_rate, f.skills,
       e.jobs_paid, e.total_earned
FROM (SELECT freelancer_id, count(*) AS jobs_paid, sum(amount) AS total_earned
      FROM release_payment GROUP BY freelancer_id) e
JOIN freelancer f ON f.user_id = e.freelancer_id;

-- Platform-wide escrow totals for the dashboard.
CREATE OR REPLACE VIEW v_escrow_summary AS
SELECT
    (SELECT coalesce(sum(amount), 0) FROM milestone WHERE status IN ('funded', 'submitted', 'disputed')) AS held_in_escrow,
    (SELECT coalesce(sum(amount), 0) FROM release_payment) AS total_released,
    (SELECT coalesce(sum(amount), 0) FROM refund)          AS total_refunded,
    (SELECT count(*) FROM job WHERE status = 'open')        AS open_jobs,
    (SELECT count(*) FROM job WHERE status = 'in_progress') AS active_jobs,
    (SELECT count(*) FROM dispute WHERE status = 'open')    AS open_disputes,
    (SELECT count(*) FROM ONLY users) + (SELECT count(*) FROM client) + (SELECT count(*) FROM freelancer) AS total_users;

-- Disputes with everything an arbitrator needs on one row.
CREATE OR REPLACE VIEW v_dispute_queue AS
SELECT d.dispute_id, d.status, d.reason, d.evidence, d.opened_at, d.resolved_at,
       d.decision, d.decision_note, d.arbitrator_id, d.raised_by,
       m.milestone_id, m.title AS milestone_title, m.amount, m.work_note,
       j.job_id, j.title AS job_title,
       c.user_id AS client_id, c.full_name AS client_name,
       f.user_id AS freelancer_id, f.full_name AS freelancer_name
FROM dispute d
JOIN milestone  m ON m.milestone_id = d.milestone_id
JOIN job        j ON j.job_id = m.job_id
JOIN client     c ON c.user_id = j.client_id
LEFT JOIN freelancer f ON f.user_id = j.freelancer_id;

-- =====================================================================
-- Role-based access
-- Group roles (NOLOGIN). Real logins are created with
--   CREATE ROLE ali LOGIN PASSWORD '...' IN ROLE escrow_client;
-- Nobody but the admin touches tables directly: everyone else reads
-- views and calls procedures.
-- =====================================================================
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['escrow_client', 'escrow_freelancer', 'escrow_arbitrator', 'escrow_admin'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
    END LOOP;
END $$;

-- Procedures run with their owner's rights (SECURITY DEFINER), so a role
-- that may only EXECUTE them can still move money, but only through the
-- checks written inside them. search_path is pinned for safety.
DO $$
DECLARE p record;
BEGIN
    FOR p IN SELECT oid::regprocedure AS sig FROM pg_proc
             WHERE pronamespace = 'escrow'::regnamespace AND prokind = 'p' LOOP
        EXECUTE format('ALTER PROCEDURE %s SECURITY DEFINER SET search_path = escrow, public', p.sig);
    END LOOP;
    -- Functions also get a pinned search_path, so they work from any session.
    FOR p IN SELECT oid::regprocedure AS sig FROM pg_proc
             WHERE pronamespace = 'escrow'::regnamespace AND prokind = 'f' LOOP
        EXECUTE format('ALTER FUNCTION %s SET search_path = escrow, public', p.sig);
    END LOOP;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA escrow FROM PUBLIC;
REVOKE ALL ON ALL PROCEDURES IN SCHEMA escrow FROM PUBLIC;
GRANT USAGE ON SCHEMA escrow TO escrow_client, escrow_freelancer, escrow_arbitrator, escrow_admin;

-- Everyone can browse the job board and the public freelancer ranking.
GRANT SELECT ON v_job_board, v_top_freelancers TO escrow_client, escrow_freelancer, escrow_arbitrator;

-- Clients
GRANT SELECT ON v_payment_history TO escrow_client, escrow_freelancer;
GRANT EXECUTE ON PROCEDURE sp_post_job, sp_accept_bid, sp_add_milestone, sp_fund_milestone,
                           sp_release_milestone, sp_refund_milestone, sp_open_dispute, sp_top_up
      TO escrow_client;

-- Freelancers
GRANT EXECUTE ON PROCEDURE sp_place_bid, sp_submit_work, sp_open_dispute TO escrow_freelancer;

-- Arbitrators
GRANT SELECT ON v_dispute_queue, v_ledger TO escrow_arbitrator;
GRANT SELECT ON audit_log TO escrow_arbitrator;
GRANT EXECUTE ON PROCEDURE sp_resolve_dispute TO escrow_arbitrator;

-- Admin: everything
GRANT ALL ON ALL TABLES    IN SCHEMA escrow TO escrow_admin;
GRANT ALL ON ALL SEQUENCES IN SCHEMA escrow TO escrow_admin;
GRANT EXECUTE ON ALL PROCEDURES IN SCHEMA escrow TO escrow_admin;
GRANT EXECUTE ON ALL FUNCTIONS  IN SCHEMA escrow TO escrow_admin;
