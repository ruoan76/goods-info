BEGIN;
SET LOCAL lock_timeout = '5s';
CREATE TABLE IF NOT EXISTS public.sys_export_task (
    task_id text PRIMARY KEY,
    account text NOT NULL,
    filters jsonb NOT NULL DEFAULT '{}'::jsonb,
    total_rows bigint,
    status text NOT NULL DEFAULT 'QUEUED',
    file_name text,
    file_path text,
    file_size bigint,
    error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
ALTER TABLE public.sys_export_task
    ADD COLUMN IF NOT EXISTS started_at timestamptz,
    ADD COLUMN IF NOT EXISTS attempts integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS available_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE public.sys_export_task
    DROP CONSTRAINT IF EXISTS sys_export_task_status_check,
    ADD CONSTRAINT sys_export_task_status_check
        CHECK (status IN ('QUEUED', 'RUNNING', 'DONE', 'FAILED')),
    ALTER COLUMN status SET DEFAULT 'QUEUED';
CREATE INDEX IF NOT EXISTS idx_export_account_created
    ON public.sys_export_task (account, created_at DESC, task_id DESC);
CREATE INDEX IF NOT EXISTS idx_export_queue
    ON public.sys_export_task (available_at, created_at, task_id) WHERE status='QUEUED';
GRANT SELECT, INSERT, UPDATE, DELETE ON public.sys_export_task TO goods_app;
COMMIT;
