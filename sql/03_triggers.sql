-- =====================================================================
-- 03_triggers.sql  --  Audit logging and safety triggers
-- Note: triggers are NOT inherited, so each child table gets its own.
-- =====================================================================
SET search_path = escrow, public;

-- ---------------------------------------------------------------------
-- Generic audit trigger: writes old/new row as JSON into audit_log.
-- The data generator sets escrow.bulk_load = 'on' to skip logging
-- while it loads 100,000+ historical rows.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_audit() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_old jsonb;
    v_new jsonb;
    v_id  bigint;
BEGIN
    IF current_setting('escrow.bulk_load', true) = 'on' THEN
        RETURN NULL;
    END IF;

    IF TG_OP IN ('UPDATE', 'DELETE') THEN v_old := to_jsonb(OLD); END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN v_new := to_jsonb(NEW); END IF;

    -- For updates keep only the columns that actually changed.
    IF TG_OP = 'UPDATE' THEN
        SELECT jsonb_object_agg(key, value) INTO v_old
        FROM jsonb_each(to_jsonb(OLD)) o WHERE o.value IS DISTINCT FROM v_new -> o.key;
        SELECT jsonb_object_agg(key, value) INTO v_new
        FROM jsonb_each(to_jsonb(NEW)) n WHERE n.value IS DISTINCT FROM to_jsonb(OLD) -> n.key;
        IF v_new IS NULL THEN
            RETURN NULL;          -- nothing changed, nothing to log
        END IF;
    END IF;

    v_id := (coalesce(to_jsonb(NEW), to_jsonb(OLD)) ->> TG_ARGV[0])::bigint;

    INSERT INTO audit_log (table_name, record_id, action, old_value, new_value, app_user_id)
    VALUES (TG_TABLE_NAME, v_id, TG_OP, v_old, v_new, current_actor());
    RETURN NULL;   -- AFTER trigger
END;
$$;

-- Wallet changes (users hierarchy)
CREATE TRIGGER audit_users      AFTER UPDATE OF wallet_balance ON users      FOR EACH ROW EXECUTE FUNCTION trg_audit('user_id');
CREATE TRIGGER audit_client     AFTER UPDATE OF wallet_balance ON client     FOR EACH ROW EXECUTE FUNCTION trg_audit('user_id');
CREATE TRIGGER audit_freelancer AFTER UPDATE OF wallet_balance ON freelancer FOR EACH ROW EXECUTE FUNCTION trg_audit('user_id');

-- Every money movement (payment hierarchy)
CREATE TRIGGER audit_deposit AFTER INSERT ON deposit         FOR EACH ROW EXECUTE FUNCTION trg_audit('payment_id');
CREATE TRIGGER audit_release AFTER INSERT ON release_payment FOR EACH ROW EXECUTE FUNCTION trg_audit('payment_id');
CREATE TRIGGER audit_refund  AFTER INSERT ON refund          FOR EACH ROW EXECUTE FUNCTION trg_audit('payment_id');

-- Status changes on the escrow workflow
CREATE TRIGGER audit_milestone AFTER INSERT OR UPDATE OR DELETE ON milestone FOR EACH ROW EXECUTE FUNCTION trg_audit('milestone_id');
CREATE TRIGGER audit_dispute   AFTER INSERT OR UPDATE OR DELETE ON dispute   FOR EACH ROW EXECUTE FUNCTION trg_audit('dispute_id');
CREATE TRIGGER audit_job       AFTER INSERT OR UPDATE OR DELETE ON job       FOR EACH ROW EXECUTE FUNCTION trg_audit('job_id');
CREATE TRIGGER audit_bid       AFTER UPDATE OF status ON bid                 FOR EACH ROW EXECUTE FUNCTION trg_audit('bid_id');

-- ---------------------------------------------------------------------
-- Payments are an append-only ledger: no UPDATE or DELETE, ever.
-- (TRUNCATE by the owner is still possible for rebuilding the demo.)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_payment_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Payments are append-only: % on % is not allowed', TG_OP, TG_TABLE_NAME;
END;
$$;

CREATE TRIGGER immutable_payment AFTER UPDATE OR DELETE ON payment         FOR EACH ROW EXECUTE FUNCTION trg_payment_immutable();
CREATE TRIGGER immutable_deposit AFTER UPDATE OR DELETE ON deposit         FOR EACH ROW EXECUTE FUNCTION trg_payment_immutable();
CREATE TRIGGER immutable_release AFTER UPDATE OR DELETE ON release_payment FOR EACH ROW EXECUTE FUNCTION trg_payment_immutable();
CREATE TRIGGER immutable_refund  AFTER UPDATE OR DELETE ON refund          FOR EACH ROW EXECUTE FUNCTION trg_payment_immutable();

-- The audit log itself cannot be edited either.
CREATE TRIGGER immutable_audit AFTER UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION trg_payment_immutable();

-- ---------------------------------------------------------------------
-- E-mail must be unique across the WHOLE user hierarchy.
-- (A UNIQUE constraint only covers one table, not its children.)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_unique_email() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF current_setting('escrow.bulk_load', true) = 'on' THEN
        RETURN NEW;           -- the generator creates unique e-mails itself
    END IF;
    -- Uses the per-table UNIQUE (email) indexes, so this stays fast.
    IF EXISTS (SELECT 1 FROM users WHERE email = NEW.email AND user_id <> NEW.user_id) THEN
        RAISE EXCEPTION 'E-mail % is already registered', NEW.email USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER unique_email_users      BEFORE INSERT OR UPDATE OF email ON users      FOR EACH ROW EXECUTE FUNCTION trg_unique_email();
CREATE TRIGGER unique_email_client     BEFORE INSERT OR UPDATE OF email ON client     FOR EACH ROW EXECUTE FUNCTION trg_unique_email();
CREATE TRIGGER unique_email_freelancer BEFORE INSERT OR UPDATE OF email ON freelancer FOR EACH ROW EXECUTE FUNCTION trg_unique_email();
