-- Trajectory schema v1 (plan section 9), plus what ADRs 0001-0002 require:
-- every role's model and digest, run status for the cost cap, error episodes kept apart.
-- Idempotent: safe to apply on every start. A change to an existing table needs a
-- migration, not an edit here (see docs/components/agent-evals.md).

CREATE TABLE IF NOT EXISTS eval_run (
  run_id        uuid PRIMARY KEY,
  git_sha       text NOT NULL,
  config_name   text NOT NULL,          -- matches an ablation row
  domain        text NOT NULL,
  agent_model   text NOT NULL,
  user_model    text NOT NULL,
  judge_model   text NOT NULL,          -- the NL-assertion and COMMUNICATE judge
  model_digests jsonb NOT NULL DEFAULT '{}',  -- model -> exact build (ADR 0001)
  settings      jsonb NOT NULL DEFAULT '{}',  -- sampling args, k, task ids, timeouts
  cost_cap_usd  numeric(10,5) NOT NULL,
  status        text NOT NULL
                CHECK (status IN ('running', 'completed', 'stopped_on_budget', 'failed')),
  cost_usd      numeric(10,5),          -- NULL: some model call had no known price
  started_at    timestamptz NOT NULL DEFAULT now(),
  finished_at   timestamptz
);

CREATE TABLE IF NOT EXISTS episode (
  episode_id    uuid PRIMARY KEY,
  run_id        uuid NOT NULL REFERENCES eval_run,
  task_id       text NOT NULL,
  trial         int  NOT NULL,
  seed          int  NOT NULL,
  status        text NOT NULL CHECK (status IN ('success', 'failure', 'error')),
  -- derived, so it can never disagree with status; NULL for errors (no verdict)
  success       boolean GENERATED ALWAYS AS (
                  CASE status WHEN 'success' THEN true WHEN 'failure' THEN false END
                ) STORED,
  reward        double precision,
  termination_reason text,
  error         text,
  cost_usd      numeric(10,5),
  latency_ms    int,
  tokens_in     int NOT NULL DEFAULT 0,
  tokens_out    int NOT NULL DEFAULT 0,
  reply_retries int NOT NULL DEFAULT 0,
  trace_id      text,
  UNIQUE (run_id, task_id, trial)
);

CREATE TABLE IF NOT EXISTS turn (
  episode_id    uuid NOT NULL REFERENCES episode,
  turn_idx      int  NOT NULL,
  role          text NOT NULL CHECK (role IN ('user', 'agent', 'tool')),
  agent_name    text,
  content       jsonb NOT NULL,
  tokens_in     int,
  tokens_out    int,
  PRIMARY KEY (episode_id, turn_idx)
);

CREATE TABLE IF NOT EXISTS tool_call (
  episode_id      uuid NOT NULL,
  turn_idx        int  NOT NULL,
  tool_name       text NOT NULL,
  args            jsonb NOT NULL,
  idempotency_key text,
  status          text NOT NULL CHECK (status IN ('ok', 'error', 'blocked_by_guardrail')),
  latency_ms      int,
  FOREIGN KEY (episode_id, turn_idx) REFERENCES turn
);

CREATE INDEX IF NOT EXISTS episode_run_success_idx ON episode (run_id, success);
CREATE INDEX IF NOT EXISTS tool_call_name_status_idx ON tool_call (tool_name, status);
