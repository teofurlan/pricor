"""Replay the labeled held-out sheets through the real, traced import flow.

It drives the production HTTP app in process (the same wiring `uvicorn` uses) over the sheets of
the distributors Laya never saw in training, and plays the person with the reference labels, so
Sentry Agent Tracing gets realistic data in bulk: the cascade stages, the model calls and the
`ask_person` span with its escalated and settled-but-corrected columns.

Nothing is made up. The tables and the JSON report only what the API answered; a sheet that fails
is recorded with its error and the run goes on. Run from the repository root:

    uv run python -m tools.tracing.replay --limit 3 --assistant

Set `PRICOR_SENTRY_DSN` to send the traces; without it the replay still runs, and says nothing was sent.
"""

import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tools.benchmark.datasets import SheetCase, held_out_cases
from tools.laya.dataset import find_snapshot_file
from tools.laya.labels import load_labels

RAW = Path("data/raw")
LABELS = Path("tools/laya/labels.json")
# the person asks the assistant about the columns that needed them (Spanish: the store owner's language)
ASSISTANT_QUESTION = "¿Qué columnas de esta lista tuve que confirmar yo porque el sistema no las resolvió bien?"


class ReplayError(RuntimeError):
    """A call of the replay was answered with an error."""


@dataclass(frozen=True)
class ReplayOptions:
    language: str = "es"
    assistant: bool = False
    think_seconds: float = 0.0


@dataclass(frozen=True)
class Edits:
    roles: dict[int, str]
    unmapped: list[int]  # labeled indexes the session has no column for


@dataclass(frozen=True)
class Tally:
    settled_by_stage: dict[str, int]
    escalated: int
    settled_wrong: int
    unlabeled_escalated: int = 0


@dataclass
class SheetResult:
    source_id: str
    sheet: str
    columns: int = 0
    settled_by_stage: dict[str, int] = field(default_factory=dict)
    escalated: int = 0
    settled_wrong: int = 0
    unlabeled_escalated: int = 0
    roles_sent: int = 0
    roles_calls_skipped: int = 0
    unmapped: list[int] = field(default_factory=list)
    header_changed: bool = False
    assistant_asked: bool = False
    think_seconds_simulated: float = 0.0
    wall_seconds: float = 0.0
    notices: list[str] = field(default_factory=list)
    error: str | None = None


def person_edits(expected: Mapping[int, str], columns: Sequence[Mapping[str, Any]]) -> Edits:
    """The roles the web UI would send: only labeled columns the cascade left open or got wrong.

    Label indexes and session column indexes are the same numbering: both come from
    `profile_sheet` over the same rows with the same header row, and the session state reports
    each column under that index. A labeled index with no session column is reported, never guessed.
    """
    by_index = {column["index"]: column for column in columns}
    roles: dict[int, str] = {}
    unmapped: list[int] = []
    for index, role in sorted(expected.items()):
        column = by_index.get(index)
        if column is None:
            unmapped.append(index)
        elif column["role"] != role:  # undecided (None) or settled on another role
            roles[index] = role
    return Edits(roles, unmapped)


def stage_tally(expected: Mapping[int, str], columns: Sequence[Mapping[str, Any]]) -> Tally:
    settled = Counter(column["decided_by"] for column in columns if column["role"] is not None)
    escalated = [column for column in columns if column["role"] is None]
    wrong = [
        column for column in columns
        if column["role"] is not None and column["index"] in expected and column["role"] != expected[column["index"]]
    ]
    return Tally(
        dict(settled),
        escalated=sum(1 for column in escalated if column["index"] in expected),
        settled_wrong=len(wrong),
        unlabeled_escalated=sum(1 for column in escalated if column["index"] not in expected),
    )


def _body(response: Any, step: str) -> dict[str, Any]:
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except Exception:  # an error that is not JSON still gets reported
            detail = None
        raise ReplayError(f"{step}: HTTP {response.status_code}" + (f" {detail}" if detail else ""))
    return response.json()


def replay_sheet(
    client: Any,
    case: SheetCase,
    path: Path,
    header_row: int | None,
    options: ReplayOptions,
    sleep: Callable[[float], None] = time.sleep,
) -> SheetResult:
    """One sheet: upload, fix the header, let the cascade run, then play the person."""
    result = SheetResult(case.source_id, case.sheet)
    started = time.monotonic()
    try:
        state = _body(
            client.post(
                "/imports",
                files={"file": (path.name, path.read_bytes(), "application/octet-stream")},
                data={"supplier_name": case.source_id, "sheet": case.sheet, "language": options.language},
            ),
            "upload",
        )
        session_id = state["id"]
        if state["header"]["row_index"] != header_row:
            state = _body(
                client.put(f"/imports/{session_id}/header", json={"row_index": header_row}), "header"
            )
            result.header_changed = True
        tally = stage_tally(case.expected, state["columns"])
        edits = person_edits(case.expected, state["columns"])
        result.columns = len(state["columns"])
        result.settled_by_stage = tally.settled_by_stage
        result.escalated = tally.escalated
        result.settled_wrong = tally.settled_wrong
        result.unlabeled_escalated = tally.unlabeled_escalated
        result.unmapped = edits.unmapped
        if edits.roles:
            if options.think_seconds > 0:
                sleep(options.think_seconds)  # simulated, and reported as such
                result.think_seconds_simulated = options.think_seconds
            state = _body(client.put(f"/imports/{session_id}/roles", json={"roles": edits.roles}), "roles")
            result.roles_sent = len(edits.roles)
        else:
            result.roles_calls_skipped = 1
        result.notices = [item["code"] for item in state.get("notices", [])]
        if options.assistant:
            _body(
                client.post(
                    "/assistant/ask",
                    json={
                        "message": ASSISTANT_QUESTION,
                        "screen": "roles",
                        "language": "es",
                        "session_id": session_id,
                        "supplier_name": case.source_id,
                    },
                ),
                "assistant",
            )
            result.assistant_asked = True
    except Exception as error:  # one failing sheet must not stop the run
        result.error = f"{type(error).__name__}: {error}" if not isinstance(error, ReplayError) else str(error)
    result.wall_seconds = round(time.monotonic() - started, 3)
    return result


def replay(
    client: Any,
    cases: Sequence[SheetCase],
    snapshot_of: Callable[[str], Path],
    header_row_of: Callable[[str, str], int | None],
    options: ReplayOptions,
    on_result: Callable[[SheetResult], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> list[SheetResult]:
    from sentry_sdk.traces import new_trace

    results = []
    for case in cases:
        new_trace()  # otherwise every sheet of the run lands in one trace
        try:
            result = replay_sheet(
                client, case, snapshot_of(case.source_id), header_row_of(case.source_id, case.sheet),
                options, sleep,
            )
        except Exception as error:  # a missing snapshot or label, before any call
            result = SheetResult(case.source_id, case.sheet, error=f"{type(error).__name__}: {error}")
        results.append(result)
        if on_result is not None:
            on_result(result)
    return results


def summarize(results: Sequence[SheetResult], tracing_active: bool, flushed: bool = False) -> dict[str, Any]:
    ok = [r for r in results if r.error is None]
    by_stage: Counter[str] = Counter()
    for result in ok:
        by_stage.update(result.settled_by_stage)
    return {
        "sheets": [asdict(result) for result in results],
        "totals": {
            "sheets": len(results),
            "failed": len(results) - len(ok),
            "columns": sum(r.columns for r in ok),
            "settled_by_stage": dict(by_stage),
            "escalated": sum(r.escalated for r in ok),
            "settled_wrong": sum(r.settled_wrong for r in ok),
            "roles_sent": sum(r.roles_sent for r in ok),
            "roles_calls_skipped": sum(r.roles_calls_skipped for r in ok),
            "assistant_questions": sum(1 for r in ok if r.assistant_asked),
            "think_seconds_simulated": sum(r.think_seconds_simulated for r in ok),
            "wall_seconds": round(sum(r.wall_seconds for r in results), 3),
        },
        "tracing": {"dsn_set": tracing_active, "flushed": flushed},
    }


def _stages(counts: Mapping[str, int]) -> str:
    return " ".join(f"{stage}:{count}" for stage, count in sorted(counts.items())) or "-"


def render_table(summary: Mapping[str, Any]) -> str:
    head = ("sheet", "cols", "settled per stage", "escalated", "wrong", "sent", "wall s", "model notices")
    rows = [head]
    for sheet in summary["sheets"]:
        label = f"{sheet['source_id']} / {sheet['sheet']}"
        if sheet["error"]:
            rows.append((label, "", f"ERROR: {sheet['error']}", "", "", "", f"{sheet['wall_seconds']:.1f}", ""))
            continue
        rows.append((
            label, str(sheet["columns"]), _stages(sheet["settled_by_stage"]), str(sheet["escalated"]),
            str(sheet["settled_wrong"]), str(sheet["roles_sent"]), f"{sheet['wall_seconds']:.1f}",
            ",".join(sheet["notices"]) or "-",
        ))
    totals = summary["totals"]
    rows.append((
        "TOTAL", str(totals["columns"]), _stages(totals["settled_by_stage"]), str(totals["escalated"]),
        str(totals["settled_wrong"]), str(totals["roles_sent"]), f"{totals['wall_seconds']:.1f}", "",
    ))
    widths = [max(len(row[i]) for row in rows) for i in range(len(head))]
    lines = ["  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows]
    lines.insert(1, "  ".join("-" * width for width in widths))
    lines.insert(-1, lines[1])
    lines.append("")
    lines.append(
        f"sheets: {totals['sheets']} ({totals['failed']} failed); "
        f"roles calls skipped (nothing to correct): {totals['roles_calls_skipped']}; "
        f"assistant questions: {totals['assistant_questions']}"
    )
    if totals["think_seconds_simulated"]:
        lines.append(
            f"simulated think time (slept on purpose, included in wall s): {totals['think_seconds_simulated']:.1f}s"
        )
    unmapped = sum(len(s["unmapped"]) for s in summary["sheets"])
    if unmapped:
        lines.append(f"labeled columns with no session column (not sent): {unmapped}")
    tracing = summary["tracing"]
    lines.append(
        "tracing: DSN set, traces flushed to Sentry"
        if tracing["dsn_set"] else "tracing: off (PRICOR_SENTRY_DSN not set), nothing was sent to Sentry"
    )
    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m tools.tracing.replay", description=__doc__.split("\n\n")[0])
    parser.add_argument("--limit", type=int, default=None, help="replay only the first N sheets")
    parser.add_argument("--raw", type=Path, default=RAW)
    parser.add_argument("--labels", type=Path, default=LABELS)
    parser.add_argument("--language", choices=("es", "en"), default="es")
    parser.add_argument("--assistant", action="store_true", help="ask the assistant once per session")
    parser.add_argument("--think-seconds", type=float, default=0.0,
                        help="simulated think time before the person's roles call (default 0: none)")
    parser.add_argument("--database-dir", type=Path, default=None,
                        help="folder for the replay's SQLite database (default: a fresh temporary one)")
    parser.add_argument("--json", type=Path, default=None, help="also write the summary here as JSON")
    return parser


def _run(args: argparse.Namespace, database_dir: Path) -> int:
    # imported here: building the real app pulls in the model stack
    import sentry_sdk
    from fastapi.testclient import TestClient

    from pricor.entrypoints.api import create_app
    from pricor.entrypoints.wiring import dependencies_from_env

    database_dir.mkdir(parents=True, exist_ok=True)
    # PRICOR_DB is set for this run only, so the replay never touches the local Pricor database
    env = {**os.environ, "PRICOR_DB": str(database_dir / "replay.db")}
    labels = load_labels(args.labels)
    cases = held_out_cases(args.raw, args.labels)
    if args.limit is not None:
        cases = cases[: args.limit]
    if not cases:
        print("no held-out sheets to replay", file=sys.stderr)
        return 1
    tracing_active = bool(env.get("PRICOR_SENTRY_DSN", "").strip())
    client = TestClient(create_app(dependencies_from_env(env)), raise_server_exceptions=False)
    options = ReplayOptions(args.language, args.assistant, args.think_seconds)

    def progress(result: SheetResult) -> None:
        state = f"ERROR {result.error}" if result.error else f"{result.columns} columns, {result.wall_seconds:.1f}s"
        print(f"  {result.source_id} / {result.sheet}: {state}", file=sys.stderr, flush=True)

    results = replay(
        client, cases, lambda source_id: find_snapshot_file(args.raw, source_id),
        labels.header_row, options, on_result=progress,
    )
    flushed = False
    if tracing_active and sentry_sdk.get_client().is_active():
        sentry_sdk.flush()
        flushed = True
    summary = summarize(results, tracing_active, flushed)
    print(render_table(summary))
    if args.json is not None:
        args.json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if summary["totals"]["failed"] == len(results) else 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.database_dir is not None:
        return _run(args, args.database_dir)
    with tempfile.TemporaryDirectory(prefix="pricor-replay-", ignore_cleanup_errors=True) as directory:
        return _run(args, Path(directory))


if __name__ == "__main__":
    raise SystemExit(main())
