-- =====================================================================
-- 06_indexes.sql  --  Performance tuning (run AFTER the data is loaded)
-- tests/benchmark_queries.py drops these, measures the three key queries
-- with EXPLAIN ANALYZE, recreates them and measures again.
-- =====================================================================
SET search_path = escrow, public;
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;

-- ---------------------------------------------------------------------
-- Query 1: job search  (open jobs, by skill and keyword, newest first)
-- ---------------------------------------------------------------------
-- Partial B-tree: only open jobs, already sorted newest first.
CREATE INDEX IF NOT EXISTS ix_job_open_posted   ON job (posted_at DESC) WHERE status = 'open';
-- GIN on the skills array: answers  required_skills @> ARRAY['Python'].
CREATE INDEX IF NOT EXISTS ix_job_skills_gin    ON job USING gin (required_skills);
-- Trigram GIN: answers  title ILIKE '%dashboard%'  without a full scan.
CREATE INDEX IF NOT EXISTS ix_job_title_trgm    ON job USING gin (title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_bid_job           ON bid (job_id);

-- ---------------------------------------------------------------------
-- Query 2: payment history of one user, newest first
-- (child tables of the payment hierarchy are indexed individually)
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_deposit_client    ON deposit         (client_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_release_freelancer ON release_payment (freelancer_id, created_at DESC) INCLUDE (amount);
CREATE INDEX IF NOT EXISTS ix_refund_client     ON refund          (client_id, created_at DESC);

-- ---------------------------------------------------------------------
-- Query 3: top freelancers report (earnings in the last 12 months)
-- Covering index => index-only scan over the date range.
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_release_created   ON release_payment (created_at) INCLUDE (freelancer_id, amount);

-- ---------------------------------------------------------------------
-- Supporting indexes for the app
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_job_client        ON job (client_id);
CREATE INDEX IF NOT EXISTS ix_job_freelancer    ON job (freelancer_id);
CREATE INDEX IF NOT EXISTS ix_bid_freelancer    ON bid (freelancer_id);
CREATE INDEX IF NOT EXISTS ix_milestone_job     ON milestone (job_id);
CREATE INDEX IF NOT EXISTS ix_milestone_overdue ON milestone (submitted_at) WHERE status = 'submitted';
CREATE INDEX IF NOT EXISTS ix_audit_changed     ON audit_log (changed_at DESC);
CREATE INDEX IF NOT EXISTS ix_audit_record      ON audit_log (table_name, record_id);
-- Hash index: equality-only lookups of a user by e-mail (log-in screen).
CREATE INDEX IF NOT EXISTS ix_freelancer_email_hash ON freelancer USING hash (email);
CREATE INDEX IF NOT EXISTS ix_client_email_hash     ON client     USING hash (email);

-- ---------------------------------------------------------------------
-- Statistics tuning: job.status and milestone.status are very skewed
-- (most jobs are completed), so collect a bigger sample for them.
-- ---------------------------------------------------------------------
ALTER TABLE job       ALTER COLUMN status SET STATISTICS 1000;
ALTER TABLE milestone ALTER COLUMN status SET STATISTICS 1000;
ALTER TABLE job       ALTER COLUMN required_skills SET STATISTICS 1000;

ANALYZE;
