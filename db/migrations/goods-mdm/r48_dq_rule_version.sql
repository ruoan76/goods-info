-- 旧检查保留历史记录。新记录标注实际执行的规则版本。
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.dq_check_run ADD COLUMN IF NOT EXISTS rule_version text;
COMMIT;
