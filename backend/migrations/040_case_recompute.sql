-- Draft-paragraph correction driven clue recomputation.
-- insert_cases.state stays the editorial workflow (mining -> review -> issued);
-- clue_state is the four-way calculation status surfaced by the case API:
--   pending             待算: a generation-tagged calculation is queued/running
--   failed              失败: the latest calculation errored and may be retried
--   insufficient_sample 样本不足: evidence edition has fewer than four passages
--   updated             已更新: the current generation's clues are stored
ALTER TABLE insert_cases
    ADD COLUMN IF NOT EXISTS clue_state text NOT NULL DEFAULT 'pending',
    ADD COLUMN IF NOT EXISTS clue_generation bigint NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS clue_error text,
    ADD COLUMN IF NOT EXISTS current_job_id bigint REFERENCES jobs(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS clue_updated_at timestamptz NOT NULL DEFAULT now();

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'insert_cases_clue_state_check') THEN
        ALTER TABLE insert_cases
            ADD CONSTRAINT insert_cases_clue_state_check
            CHECK (clue_state IN ('pending', 'failed', 'insufficient_sample', 'updated'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS insert_cases_evidence_edition_idx
    ON insert_cases(evidence_edition);

-- Cases whose first mining run already persisted clues are already updated.
UPDATE insert_cases c
SET clue_state = 'updated',
    clue_updated_at = now()
WHERE c.clue_state = 'pending'
  AND EXISTS (SELECT 1 FROM mined_rules m WHERE m.case_code = c.code);
