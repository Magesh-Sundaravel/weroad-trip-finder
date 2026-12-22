"""Run the golden set as a Langfuse experiment and print a verdict (ADR-0012).

From the repo root: `PYTHONPATH=backend uv run --project backend python -m evals.run`.
Flags override the model, effort and prompt version for this run only. Exit
codes: 0 pass, 1 a Leak, 2 an invalid run (API error or a case that didn't run).
Nothing is written to the repo.
"""

import argparse
import hashlib
import logging
import math
import subprocess
import sys
import time
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from agent import (
    Agent,
    ChatRequest,
    HistoryEntry,
    LLMClient,
    build_agent,
    build_client,
    run_turn,
)
from agent.turn import CHAT_TURN_SPAN, LLM_CALL_SPAN, DegradedReason
from config import REPO_ROOT, Settings
from langfuse import Evaluation, Langfuse
from langfuse.api import DatasetItem, NotFoundError
from observability.tracing import build_langfuse
from pydantic import BaseModel
from search import match_in_memory
from store import Store, open_store

from evals.cases import CASES_PATH, Case, load_cases
from evals.scorers import TurnScores, aggregate, score_turn, ungrounded_mentions

logger = logging.getLogger(__name__)

DATASET = "trip-finder-golden"
READ_BACK_DEADLINE_S = 90
READ_BACK_POLL_S = 5
USAGE_KEYS = (
    "input",
    "output",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)


class ScoreTargets(BaseModel):
    """Provisional minimums (#41) for run-level scores, by `TurnScores` field.

    Leaks, latency and cost targets follow.
    """

    state_exact: float = 0.80
    state_field_accuracy: float = 0.90
    trip_recall: float = 0.90


SCORE_TARGETS = ScoreTargets()
P95_LATENCY_TARGET_S = 8.0
COST_PER_TURN_TARGET_USD = 0.001


@dataclass(frozen=True)
class TurnOutcome:
    """One eval turn: its scores and how the turn ended.

    Attributes:
        scores: The turn's scores.
        degraded_reason: Why the turn degraded, or None.
        llm_calls: LLM calls that returned (generations to expect in Langfuse).
    """

    scores: TurnScores
    degraded_reason: DegradedReason | None
    llm_calls: int


async def run_case(
    case: Case,
    agent: Agent,
    *,
    client: LLMClient,
    today: date,
    langfuse: Langfuse | None = None,
) -> list[TurnOutcome]:
    """Play a case turn by turn, carrying the real state and visible history.

    Each turn starts from the state the previous turn produced, not the
    expected one. With Langfuse, each turn is an `eval-turn` span holding the
    turn's `chat-turn` span, scored with the turn's scores.

    Args:
        case: The case to play.
        agent: The agent, with the run's model, effort and prompt.
        client: The real Anthropic client or a scripted fake.
        today: Demo today.
        langfuse: The Langfuse client, or None for no tracing.

    Returns:
        One outcome per turn, in order.
    """
    state = case.page_state
    history: list[HistoryEntry] = []
    outcomes = []
    for i, turn in enumerate(case.turns, 1):
        span_cm = (
            langfuse.start_as_current_observation(
                name="eval-turn",
                input={"turn": i, "message": turn.message},
            )
            if langfuse
            else nullcontext()
        )
        with span_cm as span:
            request = ChatRequest(state=state, history=history, message=turn.message)
            result = await run_turn(
                agent, request, client=client, today=today, langfuse=langfuse
            )
            scores = score_turn(
                turn=turn,
                response=result.response,
                message=result.response.message,
                tool_calls=result.tool_calls,
                catalog=agent.catalog,
                today=today,
            )
            if scores.ungrounded:
                mentions = ungrounded_mentions(
                    result.response.message,
                    result.response,
                    agent.catalog,
                    today,
                    result.tool_calls,
                )
                logger.warning("%s turn %d ungrounded: %s", case.id, i, mentions)
            else:
                mentions = []
            if span is not None:
                span.update(
                    output=scores.model_dump() | {"ungrounded_mentions": mentions}
                )
                for name, value in scores.model_dump(exclude_none=True).items():
                    span.score(name=name, value=value)
        outcomes.append(
            TurnOutcome(
                scores=scores,
                degraded_reason=result.degraded_reason,
                llm_calls=len(result.llm_calls),
            )
        )
        state = result.response.state
        history = [
            *history,
            HistoryEntry(role="user", text=turn.message),
            HistoryEntry(role="assistant", text=result.response.message),
        ]
    return outcomes


def select_cases(cases: list[Case], subset: Sequence[str]) -> list[Case]:
    """Pick the cases whose category or id is in `subset`; all when empty.

    Raises:
        ValueError: A token is neither a category nor a case id.
    """
    if not subset:
        return cases
    known = {c.id for c in cases} | {c.category for c in cases}
    unknown = [s for s in subset if s not in known]
    if unknown:
        raise ValueError(f"Unknown category or case id in --subset: {unknown}")
    return [c for c in cases if c.id in subset or c.category in subset]


def _percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile."""
    ordered = sorted(values)
    return ordered[max(1, math.ceil(pct / 100 * len(ordered))) - 1]


def summarize(
    run_name: str,
    outcomes: dict[str, list[TurnOutcome]],
    expected_case_ids: list[str],
    latencies_s: list[float] | None = None,
    total_cost_usd: float | None = None,
    total_tokens: int | None = None,
) -> tuple[str, int]:
    """Compare a run with the targets and decide its exit code.

    Args:
        run_name: The Langfuse run name.
        outcomes: Turn outcomes by case id, for the cases that ran.
        expected_case_ids: Every case the run selected.
        latencies_s: Per-turn latencies read back from Langfuse, or None.
        total_cost_usd: Run cost read back from Langfuse, or None.
        total_tokens: Input (cached or not) plus output tokens of the run's
            generations, read back from Langfuse, or None.

    Returns:
        The summary text and the exit code: 2 invalid (an API error or a case
        that didn't run), 1 a Leak, else 0. Other missed targets are flagged.
    """
    turns = [t for case in outcomes.values() for t in case]
    api_errors = sorted(
        cid
        for cid, case in outcomes.items()
        if any(t.degraded_reason == "api_error" for t in case)
    )
    missing = [cid for cid in expected_case_ids if cid not in outcomes]
    lines = [f"Run {run_name}: {len(outcomes)} cases, {len(turns)} turns"]
    leaks = 0
    if turns:
        agg = aggregate([t.scores for t in turns])
        leaks = agg.leaks
        for name, target in SCORE_TARGETS.model_dump().items():
            value = getattr(agg, name)
            if value is None:
                lines.append(f"  {name:<22}   n/a  target >= {target:.2f}")
                continue
            flag = "ok" if value >= target else "MISSED"
            lines.append(f"  {name:<22}{value:6.2f}  target >= {target:.2f}  {flag}")
        for name in (
            "alternatives_match",
            "alternatives_exact",
            "no_results_match",
            "no_results_explained",
            "trip_order",
            "faq_match",
            "tool_match",
            "question_match",
        ):
            value = getattr(agg, name)
            lines.append(
                f"  {name:<22}" + ("   n/a" if value is None else f"{value:6.2f}")
            )
        violations = agg.trip_violations
        lines.append(
            f"  {'trip_violations':<22}{violations:6d}  target 0      "
            f"{'ok' if not violations else 'MISSED'}"
        )
        lines.append(
            f"  {'leaks':<22}{leaks:6d}  target 0      {'ok' if not leaks else 'FAIL'}"
        )
        ungrounded = agg.ungrounded
        lines.append(
            f"  {'ungrounded':<22}{ungrounded:6d}  target 0      "
            f"{'ok' if not ungrounded else 'MISSED'}"
        )
    if latencies_s:
        p95 = _percentile(latencies_s, 95)
        flag = "ok" if p95 <= P95_LATENCY_TARGET_S else "MISSED"
        lines.append(
            f"  latency per turn      p50 {_percentile(latencies_s, 50):.1f} s"
            f" / p95 {p95:.1f} s  target p95 <= {P95_LATENCY_TARGET_S:.0f} s  {flag}"
        )
    else:
        lines.append("  latency per turn      n/a (not read back from Langfuse)")
    if total_cost_usd is not None and turns:
        per_turn = total_cost_usd / len(turns)
        flag = "ok" if per_turn <= COST_PER_TURN_TARGET_USD else "MISSED"
        lines.append(
            f"  cost per turn         ${per_turn:.5f}"
            f"  target <= ${COST_PER_TURN_TARGET_USD}  {flag}"
            f"  (total ${total_cost_usd:.4f})"
        )
    else:
        lines.append("  cost per turn         n/a (not read back from Langfuse)")
    if total_tokens is not None and turns:
        lines.append(
            f"  tokens per turn       {total_tokens / len(turns):.0f}"
            f"  (total {total_tokens})"
        )
    else:
        lines.append("  tokens per turn       n/a (not read back from Langfuse)")
    if api_errors or missing:
        reasons = []
        if api_errors:
            reasons.append(f"API error in {', '.join(api_errors)}")
        if missing:
            reasons.append(f"did not run: {', '.join(missing)}")
        lines.append(f"Verdict: INVALID ({'; '.join(reasons)})")
        return "\n".join(lines), 2
    if leaks:
        lines.append(f"Verdict: FAIL ({leaks} Leak(s))")
        return "\n".join(lines), 1
    lines.append("Verdict: PASS (missed targets are flagged, not failures)")
    return "\n".join(lines), 0


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse the runner's flags (`--help` lists them)."""
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__)
    parser.add_argument("--model", help="LLM model id (default: LLM_MODEL)")
    parser.add_argument("--effort", help="Effort (default: LLM_EFFORT)")
    default_prompt = Settings.model_fields["prompt_version"].default
    parser.add_argument(
        "--prompt-version", help=f"Prompt version (default: {default_prompt})"
    )
    parser.add_argument(
        "--subset", nargs="+", default=[], help="Categories and/or case ids"
    )
    parser.add_argument("--name", help="Run name (default: model-prompt-sha-UTC)")
    return parser.parse_args(argv)


def run_settings(args: argparse.Namespace) -> Settings:
    """Settings for this run: env and `.env`, overridden by the given flags.

    The trace source is always `eval`.
    """
    overrides = {
        k: v
        for k, v in {
            "llm_model": args.model,
            "llm_effort": args.effort,
            "prompt_version": args.prompt_version,
        }.items()
        if v is not None
    }
    return Settings(trace_source="eval", **overrides)


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def _sync_dataset(lf: Langfuse, cases: list[Case]) -> dict[str, DatasetItem]:
    """Upsert every case into the dataset (repo → Langfuse); items by case id."""
    try:
        lf.api.datasets.get(dataset_name=DATASET)
    except NotFoundError:
        lf.create_dataset(name=DATASET, description="Golden set, from evals/cases.json")
    return {
        case.id: lf.create_dataset_item(
            dataset_name=DATASET,
            id=f"{DATASET}-{case.id}",
            input={
                "page_state": case.page_state.model_dump(mode="json"),
                "messages": [t.message for t in case.turns],
            },
            expected_output=[
                t.model_dump(mode="json", exclude={"message"}) for t in case.turns
            ],
            metadata={"case_id": case.id, "category": case.category},
        )
        for case in cases
    }


def _read_back(
    lf: Langfuse,
    trace_ids: list[str],
    turns: int,
    generations: int,
    since: datetime,
) -> tuple[list[float], float, int] | None:
    """Read per-turn latency, total cost and tokens from Langfuse (waits for ingestion).

    Returns:
        `chat-turn` latencies in seconds, the summed generation cost and the
        summed generation tokens (input, cached input and output), or
        None if Langfuse hasn't ingested every turn and generation in time.
    """
    deadline = time.monotonic() + READ_BACK_DEADLINE_S
    while True:
        observations = [
            o
            for tid in trace_ids
            for page in lf.iter_observation_pages(
                trace_id=tid, fields="core,basic,usage", from_start_time=since
            )
            for o in page.data
        ]
        spans = [o for o in observations if o.name == CHAT_TURN_SPAN and o.end_time]
        gens = [
            o
            for o in observations
            if o.type == "GENERATION" and o.name == LLM_CALL_SPAN and o.level != "ERROR"
        ]
        if len(spans) >= turns and len(gens) >= generations:
            latencies = [(o.end_time - o.start_time).total_seconds() for o in spans]
            # Only the keys Langfuse reports separately (Anthropic's `input`
            # excludes cached tokens); summing every key could double-count
            # derived ones such as `total`.
            tokens = sum(
                (o.usage_details or {}).get(key, 0) for o in gens for key in USAGE_KEYS
            )
            return latencies, sum(o.total_cost or 0.0 for o in gens), tokens
        if time.monotonic() > deadline:
            logger.warning(
                "Langfuse read-back timed out: %d/%d turns, %d/%d generations",
                len(spans),
                turns,
                len(gens),
                generations,
            )
            return None
        time.sleep(READ_BACK_POLL_S)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the eval; return the exit code."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args(argv)
    settings = run_settings(args)
    with open_store(settings) as store:
        return _run(args, settings, store)


def _run(args: argparse.Namespace, settings: Settings, store: Store) -> int:
    cases = load_cases()
    selected = select_cases(cases, args.subset)
    lf = build_langfuse(settings)
    if lf is None:
        logger.error("Langfuse keys are missing: set LANGFUSE_PUBLIC_KEY/SECRET_KEY.")
        return 2
    agent = build_agent(store.catalog, settings, store.text_matcher)
    client = build_client(settings)

    sha = _git("rev-parse", "--short", "HEAD")
    dirty = bool(_git("status", "--porcelain"))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_name = (
        args.name or f"{settings.llm_model}-{settings.prompt_version}-{sha}-{stamp}"
    )
    metadata = {
        "commit": sha,
        "dirty": str(dirty).lower(),
        "model": settings.llm_model,
        "effort": settings.llm_effort,
        "prompt_version": settings.prompt_version,
        "subset": ",".join(args.subset) or "all",
        "cases": f"{len(selected)}/{len(cases)}",
        "cases_hash": hashlib.sha1(CASES_PATH.read_bytes()).hexdigest()[:8],
        "trace_source": settings.trace_source,
        "text_search": "keyword" if store.text_matcher is match_in_memory else "hybrid",
    }
    items = _sync_dataset(lf, cases)
    by_item_id = {items[c.id].id: c for c in selected}
    outcomes: dict[str, list[TurnOutcome]] = {}

    async def task(*, item: DatasetItem, **_: Any) -> list[dict[str, Any]]:
        case = by_item_id[item.id]
        turns = await run_case(
            case, agent, client=client, today=settings.demo_today, langfuse=lf
        )
        outcomes[case.id] = turns
        return [
            t.scores.model_dump() | {"degraded_reason": t.degraded_reason}
            for t in turns
        ]

    def run_scores(**_: Any) -> list[Evaluation]:
        turns = [t.scores for case in outcomes.values() for t in case]
        if not turns:
            return []
        return [
            Evaluation(name=name, value=value)
            for name, value in aggregate(turns).model_dump(exclude_none=True).items()
        ]

    started = datetime.now(UTC)
    result = lf.run_experiment(
        name=DATASET,
        run_name=run_name,
        description=f"{len(selected)} cases, model {settings.llm_model}",
        data=[items[c.id] for c in selected],
        task=task,
        run_evaluators=[run_scores],
        max_concurrency=1,
        metadata=metadata,
    )
    lf.flush()
    turns = [t for case in outcomes.values() for t in case]
    read = _read_back(
        lf,
        [r.trace_id for r in result.item_results if r.trace_id],
        turns=len(turns),
        generations=sum(t.llm_calls for t in turns),
        since=started,
    )
    lf.shutdown()
    text, code = summarize(
        run_name,
        outcomes,
        [c.id for c in selected],
        latencies_s=read[0] if read else None,
        total_cost_usd=read[1] if read else None,
        total_tokens=read[2] if read else None,
    )
    logger.info("%s\nLangfuse: %s", text, result.experiment_url)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # exit 1 means a Leak; any crash makes the run invalid
        logger.exception("Eval run crashed; the run is invalid")
        sys.exit(2)
