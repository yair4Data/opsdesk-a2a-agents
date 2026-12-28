"""`opsdesk-eval`: run the baseline on τ²-bench and store every episode in Postgres.

Wiring only: it reads `.env`, registers our agent with τ², and hands a `Tau2TaskSource`
and a `PostgresStore` to agent-evals' `run_eval`. All logic lives in those blocks.

    uv run opsdesk-eval --tasks 0,1,2 --trials 1
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
from pathlib import Path

import httpx
from agent_evals.core.scorers import Scores, score
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODEL = "ollama_chat/qwen3.8:27b-q4_K_M"  # ADR 0001: every role, every scored run


class EvalEnv(BaseSettings):
    """Machine-specific settings, from the environment or `.env` (see `.env.example`)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    tau2_data_dir: Path
    ollama_url: str = "http://localhost:11434"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="opsdesk-eval", description=__doc__)
    p.add_argument("--tasks", required=True, help="comma-separated τ² task ids, e.g. 0,1,2")
    p.add_argument("--trials", type=int, default=1, help="k")
    p.add_argument("--concurrency", type=int, default=1, help="episodes in flight")
    p.add_argument("--cost-cap", type=float, default=2.0, help="USD per run (section 10)")
    p.add_argument("--seed", type=int, default=300, help="base seed for the trials")
    p.add_argument("--model", default=DEFAULT_MODEL, help="LiteLLM model for every role")
    p.add_argument("--no-think", action="store_true", help="switch Ollama thinking off")
    p.add_argument("--config-name", default="baseline", help="ablation row name")
    p.add_argument("--domain", default="retail")
    p.add_argument(
        "--agent",
        choices=["baseline", "team"],
        default="baseline",
        help="one agent with every tool, or router + specialists (ADR 0012)",
    )
    p.add_argument(
        "--mode",
        choices=["benchmark", "platform"],
        default="benchmark",
        help="who runs the tools: τ² itself, or the deployed MCP servers (make up first)",
    )
    return p.parse_args(argv)


def git_sha() -> str:
    """HEAD, marked `-dirty` when the working tree has uncommitted changes."""
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], capture_output=True, text=True, check=True
    ).stdout.strip()
    return f"{sha}-dirty" if dirty else sha


def ollama_digests(ollama_url: str, models: set[str]) -> dict[str, str]:
    """model -> Ollama digest, so a silently re-pulled model can't pass for the same one.

    Fails fast (before a 2-hour run) if Ollama is down or a model isn't pulled.
    """
    local = {m.split("/", 1)[1] for m in models if m.startswith(("ollama/", "ollama_chat/"))}
    if not local:
        return {}
    tags = httpx.get(f"{ollama_url}/api/tags", timeout=10).raise_for_status().json()
    digests = {m["name"]: m["digest"] for m in tags["models"]}
    missing = local - digests.keys()
    if missing:
        raise SystemExit(f"not pulled in Ollama: {sorted(missing)} (ollama pull <tag>)")
    return {name: digests[name] for name in sorted(local)}


def main(argv: list[str] | None = None) -> None:
    # Returns nothing: the console script passes main()'s return value to sys.exit(),
    # so returning the summary object would print it and exit with status 1.
    args = parse_args(argv)
    env = EvalEnv()  # type: ignore[call-arg]  # filled from the environment / .env
    # τ² reads TAU2_DATA_DIR once, when first imported: set it before the imports below.
    os.environ["TAU2_DATA_DIR"] = str(env.tau2_data_dir)

    from agent_evals.adapters.postgres_store import PostgresStore
    from agent_evals.adapters.tau2_source import Tau2Settings, Tau2TaskSource
    from agent_evals.core.runner import RunSettings, run_eval
    from opsdesk_contracts.evals import EpisodeStatus, EvalRun

    from orchestrator.platform_tools import PlatformSettings, PlatformTools
    from orchestrator.tau2_agent import AGENT_NAME, TEAM_AGENT_NAME, register

    # Build the three settings objects the blocks take, all from CLI flags:
    # - Tau2Settings: how τ² plays one episode (models for every role, timeouts);
    # - RunSettings: which episodes to play and under what limits (tasks, k, cap);
    # - EvalRun: the run's identity row, recording everything that must match for two
    #   runs to be comparable (git SHA, models AND their exact Ollama builds, settings).
    # Temperature 0 in every role, as τ² intends for the user simulator and judges.
    llm_args: dict[str, object] = {"temperature": 0.0}
    if args.no_think:
        llm_args["think"] = False
    agent = TEAM_AGENT_NAME if args.agent == "team" else AGENT_NAME
    tau2 = Tau2Settings(
        domain=args.domain,
        agent=agent,
        agent_model=args.model,
        user_model=args.model,
        judge_model=args.model,
        llm_args=llm_args,
    )
    settings = RunSettings(
        task_ids=args.tasks.split(","),
        trials=args.trials,
        concurrency=args.concurrency,
        cost_cap_usd=args.cost_cap,
        base_seed=args.seed,
    )
    run = EvalRun(
        git_sha=git_sha(),
        config_name=args.config_name,
        domain=args.domain,
        agent_model=tau2.agent_model,
        user_model=tau2.user_model,
        judge_model=tau2.judge_model,
        model_digests=ollama_digests(env.ollama_url, {args.model}),
        settings={
            "llm_args": tau2.role_args,
            "episode_timeout_s": tau2.episode_timeout_s,
            "max_steps": tau2.max_steps,
            "agent": agent,
            "mode": args.mode,
            **settings.model_dump(exclude={"cost_cap_usd"}),
        },
        cost_cap_usd=settings.cost_cap_usd,
    )

    # Wiring: make our agent known to τ² by name, connect the store, and hand both blocks
    # to the runner. From here on everything happens inside run_eval (agent_evals.core).
    register()
    platform = None
    if args.mode == "platform":
        platform_settings = PlatformSettings()
        if platform_settings.client_secret is None:
            raise SystemExit("AGENT_ORCHESTRATOR_CLIENT_SECRET is required for platform mode")
        platform = PlatformTools(platform_settings)
    store = PostgresStore(env.database_url)
    try:
        store.create_schema()  # creates missing tables; a no-op on an existing database
        print(f"run {run.run_id}: {len(settings.task_ids)} tasks x {settings.trials} trials")
        # asyncio.run starts an event loop, runs the whole eval in it, and closes it.
        summary = asyncio.run(run_eval(Tau2TaskSource(tau2, platform), store, run, settings))
    finally:
        store.close()

    counts = {s.value: summary.count(s) for s in EpisodeStatus}
    print(f"run {summary.run_id}: {summary.status.value}  {counts}  cost ${summary.cost_usd}")
    if summary.not_started:
        print(f"  {summary.not_started} episodes not started: cost cap reached")
    for e in sorted(summary.episodes, key=lambda e: (e.trial, e.task_id)):
        print(
            f"  task {e.task_id} trial {e.trial}: {e.status.value} reward={e.reward} "
            f"{(e.latency_ms or 0) / 60000:.1f} min retries={e.reply_retries}"
            + (f"  [{e.error}]" if e.error else "")
        )
    print(format_scores(score(summary.episodes)))


def format_scores(s: Scores) -> str:
    def num(x: float | None, fmt: str) -> str:
        return "n/a" if x is None else format(x, fmt)

    pass_hat = "  ".join(f"pass^{k}={p:.3f}" for k, p in s.pass_hat_k.items()) or "pass^k=n/a"
    return (
        f"scores: success {s.successes}/{s.episodes - s.errors} "
        f"({num(s.success_rate, '.1%')})  {pass_hat}  errors={s.errors}\n"
        f"  tokens in={s.tokens_in} out={s.tokens_out}  cost=${num(s.cost_usd, '.4f')} "
        f"per success=${num(s.cost_per_success_usd, '.4f')}\n"
        f"  latency p50={num(s.latency_p50_ms and s.latency_p50_ms / 60000, '.1f')} min "
        f"p95={num(s.latency_p95_ms and s.latency_p95_ms / 60000, '.1f')} min"
    )
