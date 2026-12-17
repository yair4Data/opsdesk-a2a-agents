# Evaluating agents

## In one sentence

Run the agent many times over a fixed task set against a simulated user, score each
episode by its end state, and report reliability (pass^k) with its margin of error, keeping
everything fixed except the one variable under test.

## How it works

**One τ²-bench episode.** A task is a customer-service situation in a domain (here
`retail`): a policy, a database, and agent tools. Two LLMs talk: our agent, and a user
simulator playing a hidden scenario. When the user simulator ends the conversation, τ²
scores it.

**How success is judged.** τ² replays the task's reference actions on a fresh database to
get the target state, then replays the agent's recorded tool calls on another fresh
database (strict replay: each re-run result must match the recorded one) and compares the
two by hash. The path doesn't matter, only the end state. A task's `reward_basis` lists the
checks; the reward is their product, so it's 0 or 1. In retail, 112 of 114 tasks use
`["DB", "NL_ASSERTION"]`, and the NL-assertion judge (an LLM) decides 40 of them. Refusing
is often the right answer: if policy forbids the change, the target is the unchanged DB.

**Our runner.**

```
opsdesk-eval (app) -> run_eval (core)
   create_run (models, digests, settings, cost cap)
   for each job, trial-major, up to `concurrency` at once (semaphore):
       check budget -> run_episode in a worker thread (τ² simulation)
       -> Episode: success | failure | error
       -> save_episode (episode + turns + tool calls, one transaction)
   finish_run (completed | stopped_on_budget | failed)
   score(episodes) -> success, pass^1..pass^k, tokens, cost, latency p50/p95
```

**pass^k.** For a task with n verdicts and c successes, pass^k = C(c,k) / C(n,k): the share
of k-sized subsets of its trials that all succeeded. The run's pass^k is the mean over
tasks. Example, 3 of 4 solved: pass^1 = 0.75, pass^2 = 0.5, pass^3 = 0.25, pass^4 = 0.

**Noise.** Each task is roughly a coin flip with probability p. Standard error
SE = sqrt(p(1-p)/n); the 95% interval is about p ± 1.96·SE.

## What surprised me / what I got wrong at first

- **Error is not failure.** A timeout or a crash gives no verdict on the agent. Counting it
  as a failed task would make a flaky Ollama look like an unreliable agent. Errors are
  reported next to pass^k, not inside it.
- **The judge override has to hit the evaluator module.** τ²'s evaluator copies the
  judge's model constant at import, so patching `tau2.config` afterwards silently keeps the
  paid default judge.
- **The user simulator is part of the measurement.** Changing its model changes the scores.
- **10 tasks prove almost nothing.** The smoke run catches breakage; it can't rank configs.
- **pass^k can cover fewer tasks than pass^1.** A task with fewer than k verdicts (because
  of errors) is left out of pass^k, not counted as failed.

## Trade-offs and alternatives

- **pass@k vs pass^k.** pass@k (at least one of k succeeds) suits code generation, where
  you can check and keep the best answer. A support agent gets one shot per customer, so
  reliability, pass^k, is what matters.
- **Unbiased estimator vs "first k trials".** Averaging over every k-subset uses all n
  trials and is less noisy.
- **Benchmark mode (Option A) vs platform mode (Option B).** A gives leaderboard-comparable
  scores now; B tests our real services in phase 2. Both stay, and must agree.
- **Local models vs hosted.** Free and private, but scores are lower and not comparable to
  the public leaderboard (ADR 0001).
- **Fail-closed cost cap.** An unknown cost stops the run rather than letting spend
  through unseen.
- **Trial-major order.** All tasks once, then again, so a run stopped on budget still
  covers every task.

## How it shows up in this repo

- [`core/runner.py`](../../packages/agent-evals/src/agent_evals/core/runner.py): `run_eval`,
  semaphore, budget, error episodes.
- [`core/scorers.py`](../../packages/agent-evals/src/agent_evals/core/scorers.py): `score`,
  `pass_hat_k`.
- [`adapters/tau2_source.py`](../../packages/agent-evals/src/agent_evals/adapters/tau2_source.py):
  τ² as a `TaskSource`, judge override, `to_episode`.
- [`postgres_schema.sql`](../../packages/agent-evals/src/agent_evals/adapters/postgres_schema.sql):
  `eval_run`, episodes, turns, tool calls.
- `make eval`, `make eval-smoke` in the [Makefile](../../Makefile).
- [agent-evals component doc](../components/agent-evals.md),
  [ADR 0004](../adr/0004-eval-runner.md), [ADR 0002](../adr/0002-tau2-integration.md),
  [ADR 0001](../adr/0001-local-models-and-tau-bench-2.md),
  [phase 1 primer §2–3](primers/01-phase-1.md).

## Interview questions I can now answer

- **What exactly does τ²-bench compare to decide success?** The final database state after
  replaying the agent's tool calls, against the state after replaying the reference
  actions, by hash; plus whatever else the task's `reward_basis` lists (in retail, the
  NL-assertion judge). The reward is the product of the checks: all must pass.
- **Why is pass^4 lower than pass^1? What does a big gap tell you?** pass^4 needs all four
  trials of a task to succeed, so any inconsistency pulls it down. A big gap means the
  agent *can* solve the tasks but doesn't do it reliably: sampling noise, fragile tool
  sequences, or policy edge cases it gets right only sometimes.
- **With 50 tasks, what's the margin of error on 70%?** SE = sqrt(0.7·0.3/50) ≈ 0.065, so
  95% ≈ ±13 points: roughly 57–83%.
- **How do you know your agent got better?** Fixed task set, end-state checks, pass^k over
  repeated trials, everything fixed but one variable (recorded in `eval_run`), a paired
  task-by-task comparison (McNemar), and a CI gate.
- **Why separate errors from failures?** Errors are infrastructure, failures are agent
  quality. Mixing them blames the agent for a timeout.
