"""Temporary tool-use benchmark: behaviour, cost and latency, no correctness.

Runs `evals/baseline_cases.json` on the real model (LLM_MODEL), one turn at a
time, and writes `evals/results/<label>-<timestamp>/traces.jsonl` and
`summary.json`. Phase 4 moves the cases to a Langfuse dataset.

    PYTHONPATH=backend uv run --project backend python -m evals.run_baseline --label 4-tools
"""

import argparse
import asyncio
import json
import logging
import math
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent import ChatRequest, HistoryEntry, build_agent, build_client, run_turn
from agent.trace import TraceRecord
from catalog import load_catalog
from config import Settings
from search import SearchState

EVALS_DIR = Path(__file__).resolve().parent
CASES_PATH = EVALS_DIR / "baseline_cases.json"
SEARCH = "search_trips"
UPDATE = "update_search_state"
logger = logging.getLogger("evals.run_baseline")

DEFINITIONS = {
    "search_after_update": f"a {SEARCH} call whose previous tool call in the "
    f"turn is {UPDATE}; split by whether that update succeeded",
    "state_changed_no_search": f"state_before != state_after and no {SEARCH} call",
    "search_alone": f"{SEARCH} is the only tool name called in the turn",
    "percentiles": "nearest-rank over turns",
}


def _percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


async def run_cases(cases: list[dict[str, Any]], traces_path: Path) -> list[dict]:
    """Run every case in order; return one entry per turn (ids plus trace)."""
    settings = Settings(trace_source="eval")
    catalog = load_catalog(settings.data_dir)
    agent = build_agent(catalog, settings)
    client = build_client(settings)
    turns = []
    with traces_path.open("w", encoding="utf-8") as f:
        for case in cases:
            state = SearchState.model_validate(case["initial_state"])
            state.check_against(catalog)
            history: list[HistoryEntry] = []
            for i, message in enumerate(case["messages"]):
                request = ChatRequest(state=state, history=history, message=message)
                result = await run_turn(
                    agent, request, client=client, today=settings.demo_today
                )
                f.write(result.trace.model_dump_json() + "\n")
                f.flush()
                logger.info(
                    f"{case['id']}[{i}] {result.trace.totals.latency_ms:.0f} ms "
                    f"tools={[c.name for c in result.trace.tool_calls]}"
                    + (
                        f" DEGRADED={result.degraded_reason}"
                        if result.degraded_reason
                        else ""
                    )
                )
                turns.append(
                    {"case_id": case["id"], "turn_index": i, "trace": result.trace}
                )
                state = result.response.state
                history += [
                    HistoryEntry(role="user", text=message),
                    HistoryEntry(role="assistant", text=result.response.message),
                ]
    return turns


def summarize(turns: list[dict]) -> dict[str, Any]:
    """Aggregate the per-turn traces into the benchmark summary."""
    traces: list[TraceRecord] = [t["trace"] for t in turns]
    llm_calls = [len(t.llm_calls) for t in traces]
    latencies = [t.totals.latency_ms for t in traces]
    total_cost = sum(t.totals.cost_usd for t in traces)

    def ref(turn: dict) -> dict[str, Any]:
        return {"case_id": turn["case_id"], "turn_index": turn["turn_index"]}

    after_ok, after_failed, changed_no_search, alone = [], [], [], []
    search_calls = 0
    for turn in turns:
        tr: TraceRecord = turn["trace"]
        names = [c.name for c in tr.tool_calls]
        search_calls += names.count(SEARCH)
        for prev, call in zip(tr.tool_calls, tr.tool_calls[1:], strict=False):
            if call.name == SEARCH and prev.name == UPDATE:
                (after_failed if prev.is_error else after_ok).append(ref(turn))
        if tr.state_before != tr.state_after and SEARCH not in names:
            changed_no_search.append(ref(turn))
        if names and set(names) == {SEARCH}:
            alone.append(ref(turn))

    degraded = [
        ref(t) | {"reason": t["trace"].degraded_reason}
        for t in turns
        if t["trace"].degraded
    ]
    first = traces[0]
    return {
        "model": {
            "requested": first.requested_model,
            "answered": sorted({t.answered_model for t in traces if t.answered_model}),
        },
        "effort": first.effort,
        "prompt_version": first.prompt_version,
        "run_id": first.run_id,
        "turns": len(traces),
        "llm_calls_per_turn": {
            "mean": sum(llm_calls) / len(llm_calls),
            "max": max(llm_calls),
        },
        "latency_ms_per_turn": {
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
        },
        "cost_usd": {"per_turn_mean": total_cost / len(traces), "total": total_cost},
        "tool_calls_by_name": dict(
            Counter(c.name for t in traces for c in t.tool_calls).most_common()
        ),
        "search_trips": {
            "calls": search_calls,
            "turns_with_call": sum(
                1 for t in traces if any(c.name == SEARCH for c in t.tool_calls)
            ),
            "right_after_successful_update": after_ok,
            "right_after_rejected_update": after_failed,
            "called_alone": alone,
        },
        "state_changed_without_search_trips": changed_no_search,
        "cap_hits": sum(1 for t in traces if t.degraded_reason == "loop_cap"),
        "degraded": degraded,
        "per_turn": [
            ref(t)
            | {
                "turn_id": t["trace"].turn_id,
                "tools": [
                    c.name + ("!" if c.is_error else "") for c in t["trace"].tool_calls
                ],
                "llm_calls": len(t["trace"].llm_calls),
                "latency_ms": round(t["trace"].totals.latency_ms),
                "cost_usd": t["trace"].totals.cost_usd,
            }
            for t in turns
        ],
        "definitions": DEFINITIONS,
    }


def main() -> None:
    """Run the cases under `--label` and write traces and summary."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label", required=True, help="e.g. 4-tools or 3-tools")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logger.setLevel(logging.INFO)

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = EVALS_DIR / "results" / f"{args.label}-{stamp}"
    out_dir.mkdir(parents=True)
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))["cases"]

    turns = asyncio.run(run_cases(cases, out_dir / "traces.jsonl"))
    summary = {"label": args.label, **summarize(turns)}
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    logger.info(
        json.dumps({k: v for k, v in summary.items() if k != "per_turn"}, indent=2)
    )
    logger.info("\nWrote %s", out_dir)

    api_errors = [d for d in summary["degraded"] if d["reason"] == "api_error"]
    if api_errors:
        raise SystemExit(
            f"{len(api_errors)} turn(s) hit API errors; the run is not valid."
        )


if __name__ == "__main__":
    main()
