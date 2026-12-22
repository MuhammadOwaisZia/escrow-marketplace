-- =====================================================================
-- 04_jobs.sql  --  Background jobs
-- Cursor-based auto-release: if a client does not respond within N days
-- of the freelancer submitting work, the escrow is released
-- automatically (the same rule big freelance marketplaces use).
-- =====================================================================
SET search_path = escrow, public;

CREATE TABLE IF NOT EXISTS job_run (
    run_id      bigserial   PRIMARY KEY,
    job_name    text        NOT NULL,
    started_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    processed   integer     NOT NULL DEFAULT 0,
    skipped     integer     NOT NULL DEFAULT 0
);

CREATE OR REPLACE PROCEDURE sp_auto_release_overdue(p_days integer DEFAULT 7, INOUT p_released integer DEFAULT 0)
LANGUAGE plpgsql AS $$
DECLARE
    -- Explicit cursor over overdue submitted milestones.
    -- FOR UPDATE SKIP LOCKED: rows that a user is releasing right now are
    -- skipped instead of blocking the job, so the job never waits on users.
    c_overdue CURSOR (p_cutoff timestamptz) FOR
        SELECT m.milestone_id, m.amount
        FROM milestone m
        WHERE m.status = 'submitted'
          AND m.submitted_at < p_cutoff
        ORDER BY m.submitted_at
        FOR UPDATE OF m SKIP LOCKED;
    v_row    record;
    v_run_id bigint;
BEGIN
    p_released := 0;
    INSERT INTO job_run (job_name) VALUES ('auto_release') RETURNING run_id INTO v_run_id;
    PERFORM set_config('escrow.actor', '0', true);   -- 0 = system

    OPEN c_overdue(now() - make_interval(days => p_days));
    LOOP
        FETCH c_overdue INTO v_row;
        EXIT WHEN NOT FOUND;
        PERFORM _escrow_release(v_row.milestone_id, 0);
        p_released := p_released + 1;
    END LOOP;
    CLOSE c_overdue;

    UPDATE job_run SET finished_at = clock_timestamp(), processed = p_released WHERE run_id = v_run_id;
    RAISE NOTICE 'Auto-release: % milestone(s) released', p_released;
END;
$$;

-- Usage:
--   CALL escrow.sp_auto_release_overdue(7);
-- To run it every hour you could use the pg_cron extension (if installed):
--   SELECT cron.schedule('escrow-auto-release', '0 * * * *', 'CALL escrow.sp_auto_release_overdue(7)');
-- or Windows Task Scheduler with:  psql -d escrow -c "CALL escrow.sp_auto_release_overdue(7)"
