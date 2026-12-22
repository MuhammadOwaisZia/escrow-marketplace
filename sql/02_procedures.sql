-- =====================================================================
-- 02_procedures.sql  --  All business logic lives here.
-- The GUI and the test scripts only ever CALL these procedures.
--
-- Locking rule (prevents deadlocks): every procedure that moves money
-- locks rows in the SAME order:  milestone  ->  wallets (lowest user_id first).
-- =====================================================================
SET search_path = escrow, public;

-- ---------------------------------------------------------------------
-- Helpers
-- ---------------------------------------------------------------------
-- Remember which marketplace user is acting, so audit triggers can log it.
CREATE OR REPLACE FUNCTION set_actor(p_user_id bigint) RETURNS void
LANGUAGE sql AS $$
    SELECT set_config('escrow.actor', p_user_id::text, true);   -- true = this transaction only
$$;

CREATE OR REPLACE FUNCTION current_actor() RETURNS bigint
LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('escrow.actor', true), '')::bigint;
$$;

-- Role of any user in the hierarchy (searches parent + children).
CREATE OR REPLACE FUNCTION user_role_of(p_user_id bigint) RETURNS user_role
LANGUAGE sql STABLE AS $$
    SELECT role FROM users WHERE user_id = p_user_id;
$$;

-- ---------------------------------------------------------------------
-- Wallet top-up (money entering the platform from outside)
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_top_up(p_user_id bigint, p_amount numeric)
LANGUAGE plpgsql AS $$
BEGIN
    IF p_amount IS NULL OR p_amount <= 0 THEN
        RAISE EXCEPTION 'Top-up amount must be positive';
    END IF;
    PERFORM set_actor(p_user_id);
    UPDATE users SET wallet_balance = wallet_balance + p_amount WHERE user_id = p_user_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'User % does not exist', p_user_id;
    END IF;
END;
$$;

-- ---------------------------------------------------------------------
-- Jobs and bids
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_post_job(
    p_client_id   bigint,
    p_title       text,
    p_description text,
    p_skills      text[],
    p_budget      numeric,
    p_category    text,
    INOUT p_job_id bigint DEFAULT NULL)
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM set_actor(p_client_id);
    IF NOT EXISTS (SELECT 1 FROM client WHERE user_id = p_client_id) THEN
        RAISE EXCEPTION 'Only clients can post jobs';
    END IF;
    IF coalesce(trim(p_title), '') = '' THEN
        RAISE EXCEPTION 'Job title is required';
    END IF;

    INSERT INTO job (client_id, title, description, required_skills, budget, category)
    VALUES (p_client_id, trim(p_title), p_description, coalesce(p_skills, '{}'),
            p_budget, coalesce(nullif(p_category, ''), 'General'))
    RETURNING job_id INTO p_job_id;

    UPDATE client SET jobs_posted = jobs_posted + 1 WHERE user_id = p_client_id;
END;
$$;

CREATE OR REPLACE PROCEDURE sp_place_bid(
    p_freelancer_id bigint,
    p_job_id        bigint,
    p_amount        numeric,
    p_proposal      text,
    INOUT p_bid_id  bigint DEFAULT NULL)
LANGUAGE plpgsql AS $$
DECLARE
    v_status job_status;
BEGIN
    PERFORM set_actor(p_freelancer_id);
    IF NOT EXISTS (SELECT 1 FROM freelancer WHERE user_id = p_freelancer_id) THEN
        RAISE EXCEPTION 'Only freelancers can place bids';
    END IF;
    SELECT status INTO v_status FROM job WHERE job_id = p_job_id;
    IF v_status IS NULL THEN
        RAISE EXCEPTION 'Job % does not exist', p_job_id;
    ELSIF v_status <> 'open' THEN
        RAISE EXCEPTION 'Job % is no longer open for bids', p_job_id;
    END IF;

    INSERT INTO bid (job_id, freelancer_id, amount, proposal)
    VALUES (p_job_id, p_freelancer_id, p_amount, p_proposal)
    RETURNING bid_id INTO p_bid_id;
EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'You have already bid on this job';
END;
$$;

-- Accepting a bid: lock the job so two acceptances cannot race.
CREATE OR REPLACE PROCEDURE sp_accept_bid(p_client_id bigint, p_bid_id bigint)
LANGUAGE plpgsql AS $$
DECLARE
    v_bid bid%ROWTYPE;
    v_job job%ROWTYPE;
BEGIN
    PERFORM set_actor(p_client_id);
    SELECT * INTO v_bid FROM bid WHERE bid_id = p_bid_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Bid % does not exist', p_bid_id;
    END IF;

    SELECT * INTO v_job FROM job WHERE job_id = v_bid.job_id FOR UPDATE;
    IF v_job.client_id <> p_client_id THEN
        RAISE EXCEPTION 'You can only accept bids on your own jobs';
    ELSIF v_job.status <> 'open' THEN
        RAISE EXCEPTION 'This job already has a freelancer';
    ELSIF v_bid.status <> 'pending' THEN
        RAISE EXCEPTION 'This bid is %', v_bid.status;
    END IF;

    UPDATE bid SET status = 'accepted' WHERE bid_id = p_bid_id;
    UPDATE bid SET status = 'rejected' WHERE job_id = v_job.job_id AND bid_id <> p_bid_id AND status = 'pending';
    UPDATE job SET status = 'in_progress', freelancer_id = v_bid.freelancer_id WHERE job_id = v_job.job_id;
END;
$$;

CREATE OR REPLACE PROCEDURE sp_add_milestone(
    p_client_id bigint,
    p_job_id    bigint,
    p_title     text,
    p_amount    numeric,
    p_due_date  date,
    INOUT p_milestone_id bigint DEFAULT NULL)
LANGUAGE plpgsql AS $$
DECLARE
    v_job job%ROWTYPE;
BEGIN
    PERFORM set_actor(p_client_id);
    SELECT * INTO v_job FROM job WHERE job_id = p_job_id;
    IF NOT FOUND OR v_job.client_id <> p_client_id THEN
        RAISE EXCEPTION 'You can only add milestones to your own jobs';
    ELSIF v_job.status = 'cancelled' THEN
        RAISE EXCEPTION 'Job % was cancelled', p_job_id;
    END IF;

    -- Adding work to a finished contract re-opens it.
    IF v_job.status = 'completed' THEN
        UPDATE job SET status = 'in_progress' WHERE job_id = p_job_id;
    END IF;

    INSERT INTO milestone (job_id, title, amount, due_date)
    VALUES (p_job_id, p_title, p_amount, p_due_date)
    RETURNING milestone_id INTO p_milestone_id;
END;
$$;

-- ---------------------------------------------------------------------
-- ESCROW: fund  (client wallet -> escrow)
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_fund_milestone(p_client_id bigint, p_milestone_id bigint)
LANGUAGE plpgsql AS $$
DECLARE
    v_ms      milestone%ROWTYPE;
    v_job     job%ROWTYPE;
    v_balance numeric;
BEGIN
    PERFORM set_actor(p_client_id);

    -- 1. Lock the milestone row. A second "fund" on the same milestone waits here.
    SELECT * INTO v_ms FROM milestone WHERE milestone_id = p_milestone_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Milestone % does not exist', p_milestone_id;
    END IF;
    SELECT * INTO v_job FROM job WHERE job_id = v_ms.job_id;
    IF v_job.client_id <> p_client_id THEN
        RAISE EXCEPTION 'Only the job owner can fund this milestone';
    ELSIF v_ms.status <> 'pending' THEN
        RAISE EXCEPTION 'Milestone % is already %', p_milestone_id, v_ms.status;
    END IF;

    -- 2. Lock the client's wallet and check the balance.
    SELECT wallet_balance INTO v_balance FROM client WHERE user_id = p_client_id FOR UPDATE;
    IF v_balance < v_ms.amount THEN
        RAISE EXCEPTION 'Insufficient balance: wallet has %, milestone needs %', v_balance, v_ms.amount;
    END IF;

    -- 3. Move the money. All three statements commit together or not at all.
    UPDATE client    SET wallet_balance = wallet_balance - v_ms.amount WHERE user_id = p_client_id;
    INSERT INTO deposit (milestone_id, amount, client_id) VALUES (p_milestone_id, v_ms.amount, p_client_id);
    UPDATE milestone SET status = 'funded', funded_at = now() WHERE milestone_id = p_milestone_id;
END;
$$;

-- Freelancer marks the work as delivered.
CREATE OR REPLACE PROCEDURE sp_submit_work(p_freelancer_id bigint, p_milestone_id bigint, p_note text)
LANGUAGE plpgsql AS $$
DECLARE
    v_ms  milestone%ROWTYPE;
    v_job job%ROWTYPE;
BEGIN
    PERFORM set_actor(p_freelancer_id);
    SELECT * INTO v_ms FROM milestone WHERE milestone_id = p_milestone_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Milestone % does not exist', p_milestone_id;
    END IF;
    SELECT * INTO v_job FROM job WHERE job_id = v_ms.job_id;
    IF v_job.freelancer_id IS DISTINCT FROM p_freelancer_id THEN
        RAISE EXCEPTION 'You are not the freelancer on this job';
    ELSIF v_ms.status <> 'funded' THEN
        RAISE EXCEPTION 'Work can only be submitted on a funded milestone (this one is %)', v_ms.status;
    END IF;
    UPDATE milestone SET status = 'submitted', submitted_at = now(), work_note = p_note
    WHERE milestone_id = p_milestone_id;
END;
$$;

-- ---------------------------------------------------------------------
-- Internal money movers. They assume the caller already holds the
-- milestone row lock and has checked permissions.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION _escrow_release(p_milestone_id bigint, p_approved_by bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_ms  milestone%ROWTYPE;
    v_job job%ROWTYPE;
BEGIN
    SELECT * INTO v_ms  FROM milestone WHERE milestone_id = p_milestone_id;
    SELECT * INTO v_job FROM job       WHERE job_id = v_ms.job_id;

    PERFORM 1 FROM freelancer WHERE user_id = v_job.freelancer_id FOR UPDATE;
    UPDATE freelancer SET wallet_balance = wallet_balance + v_ms.amount WHERE user_id = v_job.freelancer_id;
    INSERT INTO release_payment (milestone_id, amount, freelancer_id, approved_by)
    VALUES (p_milestone_id, v_ms.amount, v_job.freelancer_id, p_approved_by);
    UPDATE milestone SET status = 'released', closed_at = now() WHERE milestone_id = p_milestone_id;

    -- Close the job when every milestone is settled.
    IF NOT EXISTS (SELECT 1 FROM milestone
                   WHERE job_id = v_job.job_id AND status NOT IN ('released', 'refunded')) THEN
        UPDATE job SET status = 'completed' WHERE job_id = v_job.job_id;
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION _escrow_refund(p_milestone_id bigint, p_reason text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_ms  milestone%ROWTYPE;
    v_job job%ROWTYPE;
BEGIN
    SELECT * INTO v_ms  FROM milestone WHERE milestone_id = p_milestone_id;
    SELECT * INTO v_job FROM job       WHERE job_id = v_ms.job_id;

    PERFORM 1 FROM client WHERE user_id = v_job.client_id FOR UPDATE;
    UPDATE client SET wallet_balance = wallet_balance + v_ms.amount WHERE user_id = v_job.client_id;
    INSERT INTO refund (milestone_id, amount, client_id, reason)
    VALUES (p_milestone_id, v_ms.amount, v_job.client_id, p_reason);
    UPDATE milestone SET status = 'refunded', closed_at = now() WHERE milestone_id = p_milestone_id;
END;
$$;

-- ---------------------------------------------------------------------
-- ESCROW: release  (escrow -> freelancer wallet)
-- 50 parallel calls on the same milestone => exactly one release.
-- The first caller takes the row lock; the other 49 wait, then see
-- status = 'released' and fail with a clear error. The unique index
-- release_one_per_milestone is a second safety net.
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_release_milestone(p_client_id bigint, p_milestone_id bigint)
LANGUAGE plpgsql AS $$
DECLARE
    v_ms  milestone%ROWTYPE;
    v_job job%ROWTYPE;
BEGIN
    PERFORM set_actor(p_client_id);
    SELECT * INTO v_ms FROM milestone WHERE milestone_id = p_milestone_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Milestone % does not exist', p_milestone_id;
    END IF;
    SELECT * INTO v_job FROM job WHERE job_id = v_ms.job_id;
    IF v_job.client_id <> p_client_id THEN
        RAISE EXCEPTION 'Only the job owner can release this milestone';
    ELSIF v_ms.status = 'released' THEN
        RAISE EXCEPTION 'Milestone % was already released', p_milestone_id
              USING ERRCODE = 'P0002';   -- distinct code so tests can count "blocked double release"
    ELSIF v_ms.status NOT IN ('funded', 'submitted') THEN
        RAISE EXCEPTION 'Milestone % cannot be released while %', p_milestone_id, v_ms.status;
    END IF;

    PERFORM _escrow_release(p_milestone_id, p_client_id);
END;
$$;

-- ---------------------------------------------------------------------
-- ESCROW: refund  (escrow -> client wallet)
-- A client can take money back only before work is submitted.
-- After submission, a disagreement must go to an arbitrator.
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_refund_milestone(p_client_id bigint, p_milestone_id bigint, p_reason text)
LANGUAGE plpgsql AS $$
DECLARE
    v_ms  milestone%ROWTYPE;
    v_job job%ROWTYPE;
BEGIN
    PERFORM set_actor(p_client_id);
    SELECT * INTO v_ms FROM milestone WHERE milestone_id = p_milestone_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Milestone % does not exist', p_milestone_id;
    END IF;
    SELECT * INTO v_job FROM job WHERE job_id = v_ms.job_id;
    IF v_job.client_id <> p_client_id THEN
        RAISE EXCEPTION 'Only the job owner can refund this milestone';
    ELSIF v_ms.status = 'submitted' THEN
        RAISE EXCEPTION 'Work was already submitted: open a dispute instead';
    ELSIF v_ms.status <> 'funded' THEN
        RAISE EXCEPTION 'Milestone % cannot be refunded while %', p_milestone_id, v_ms.status;
    END IF;

    PERFORM _escrow_refund(p_milestone_id, coalesce(nullif(p_reason, ''), 'Cancelled by client'));
END;
$$;

-- ---------------------------------------------------------------------
-- Disputes
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_open_dispute(
    p_user_id bigint, p_milestone_id bigint, p_reason text, p_evidence text[] DEFAULT '{}',
    INOUT p_dispute_id bigint DEFAULT NULL)
LANGUAGE plpgsql AS $$
DECLARE
    v_ms         milestone%ROWTYPE;
    v_job        job%ROWTYPE;
    v_arbitrator bigint;
BEGIN
    PERFORM set_actor(p_user_id);
    SELECT * INTO v_ms FROM milestone WHERE milestone_id = p_milestone_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Milestone % does not exist', p_milestone_id;
    END IF;
    SELECT * INTO v_job FROM job WHERE job_id = v_ms.job_id;
    IF p_user_id NOT IN (v_job.client_id, coalesce(v_job.freelancer_id, -1)) THEN
        RAISE EXCEPTION 'Only the client or freelancer on this job can open a dispute';
    ELSIF v_ms.status NOT IN ('funded', 'submitted') THEN
        RAISE EXCEPTION 'Only money held in escrow can be disputed (milestone is %)', v_ms.status;
    END IF;

    -- Assign the arbitrator with the fewest open disputes.
    SELECT u.user_id INTO v_arbitrator
    FROM ONLY users u
    LEFT JOIN dispute d ON d.arbitrator_id = u.user_id AND d.status = 'open'
    WHERE u.role = 'arbitrator'
    GROUP BY u.user_id
    ORDER BY count(d.dispute_id), u.user_id
    LIMIT 1;

    INSERT INTO dispute (milestone_id, raised_by, arbitrator_id, reason, evidence)
    VALUES (p_milestone_id, p_user_id, v_arbitrator, p_reason, coalesce(p_evidence, '{}'))
    RETURNING dispute_id INTO p_dispute_id;

    UPDATE milestone SET status = 'disputed' WHERE milestone_id = p_milestone_id;
END;
$$;

CREATE OR REPLACE PROCEDURE sp_resolve_dispute(
    p_arbitrator_id bigint, p_dispute_id bigint, p_decision dispute_decision, p_note text)
LANGUAGE plpgsql AS $$
DECLARE
    v_d dispute%ROWTYPE;
BEGIN
    PERFORM set_actor(p_arbitrator_id);
    IF user_role_of(p_arbitrator_id) NOT IN ('arbitrator', 'admin') THEN
        RAISE EXCEPTION 'Only arbitrators can resolve disputes';
    END IF;

    SELECT * INTO v_d FROM dispute WHERE dispute_id = p_dispute_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Dispute % does not exist', p_dispute_id;
    ELSIF v_d.status <> 'open' THEN
        RAISE EXCEPTION 'Dispute % is already resolved', p_dispute_id;
    END IF;

    -- Same lock order as everywhere else: milestone first.
    PERFORM 1 FROM milestone WHERE milestone_id = v_d.milestone_id FOR UPDATE;

    IF p_decision = 'release' THEN
        PERFORM _escrow_release(v_d.milestone_id, p_arbitrator_id);
    ELSE
        PERFORM _escrow_refund(v_d.milestone_id, 'Dispute #' || p_dispute_id || ': ' || coalesce(p_note, 'refunded by arbitrator'));
    END IF;

    UPDATE dispute
       SET status = 'resolved', decision = p_decision, decision_note = p_note,
           resolved_at = now(), arbitrator_id = p_arbitrator_id
     WHERE dispute_id = p_dispute_id;
END;
$$;

-- ---------------------------------------------------------------------
-- Integrity check: money is never created or lost inside escrow.
-- For every settled milestone: deposits = releases + refunds.
-- For every open milestone: one deposit, nothing paid out yet.
-- Returns the milestones that break the rule (should be zero rows).
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_escrow_integrity()
RETURNS TABLE (milestone_id bigint, status milestone_status, deposited numeric, released numeric, refunded numeric)
LANGUAGE sql STABLE AS $$
    SELECT m.milestone_id, m.status,
           coalesce(d.amount, 0), coalesce(r.amount, 0), coalesce(f.amount, 0)
    FROM milestone m
    LEFT JOIN deposit         d ON d.milestone_id = m.milestone_id
    LEFT JOIN release_payment r ON r.milestone_id = m.milestone_id
    LEFT JOIN refund          f ON f.milestone_id = m.milestone_id
    WHERE (m.status = 'pending'                          AND (d.amount IS NOT NULL OR r.amount IS NOT NULL OR f.amount IS NOT NULL))
       OR (m.status IN ('funded','submitted','disputed') AND (d.amount IS DISTINCT FROM m.amount OR r.amount IS NOT NULL OR f.amount IS NOT NULL))
       OR (m.status = 'released'                         AND (d.amount IS DISTINCT FROM m.amount OR r.amount IS DISTINCT FROM m.amount OR f.amount IS NOT NULL))
       OR (m.status = 'refunded'                         AND (d.amount IS DISTINCT FROM m.amount OR f.amount IS DISTINCT FROM m.amount OR r.amount IS NOT NULL));
$$;
