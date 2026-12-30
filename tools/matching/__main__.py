"""Labeled pairs for the candidate search.

`python -m tools.matching label` opens a page to say, one product at a time, which rows of another
supplier are the same. The answers go to `data/raw/`, which is not tracked by git, because they
hold the contents of real lists. Run it again to go on where it was left.

`python -m tools.matching evaluate` says how the search does on those answers, for several minimum
scores, for how many products of any kind it finds nothing, and how long it takes (over a minute
in all). The results are in `docs/candidate-search.md`.

`python -m tools.matching comments` sends the labeled products to a model through OpenRouter and
says how many wrong and right pairs its comments flag. It needs `PRICOR_OPENROUTER_API_KEY`, and it
writes every comment next to the labels so that a person can read them.

With `--confirm`, `label` and `comments` use other products, chosen after the comments were designed.
"""

import argparse
import json
import os
import statistics
import time
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from pricor.comparison.adapters.gemma_differences import GemmaDifferenceReader
from pricor.domain.candidate_search import MIN_SCORE, find_candidates
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.shared.adapters.openrouter_client import DEFAULT_MODEL, OpenRouterChatClient
from pricor.shared.adapters.openrouter_http import urllib_transport
from tools.laya.dataset import find_snapshot_file

from .comments import UsageMeter, found_pairs, judge, pairs_of, tally
from .evaluate import as_list, best_scores, rank, record_of, shown_cases, summarize
from .labels import Labels
from .pool import Case, build_cases
from .products import HARDWARE, STATIONERY, ListSource, Product, read_products
from .server import make_server

RAW = Path("data/raw")
LABELS = Path("matching/labels.json")  # inside the raw folder
CONFIRMATION = Path("matching/labels-confirmation.json")
PER_SUPPLIER = 20
CONFIRM_PER_SUPPLIER = 10
SEED = 252
RANDOM_PER_LIST = 100
MINIMUMS = tuple(n / 100 for n in range(40, 80, 5))


def read_lists(raw: Path, sources: Sequence[ListSource]) -> dict[str, list[Product]]:
    reader = FileSpreadsheetReader()
    return {s.id: read_products(s, find_snapshot_file(raw, s.id), reader) for s in sources}


def sample(raw: Path, seed: int) -> list[Case]:
    """Products of the only two real lists that share brands. Those of the hardware suppliers
    rarely do, so labeling them mostly yields "none"."""
    lists = read_lists(raw, STATIONERY)
    return build_cases(lists, dict.fromkeys(lists, PER_SUPPLIER), seed)


def label(raw: Path, seed: int, port: int, browser: bool, confirm: bool) -> None:
    path = raw / (CONFIRMATION if confirm else LABELS)
    if not path.exists():
        print("Choosing the products...")
        if confirm:
            labeled = Labels.load(raw / LABELS).cases
            lists = read_lists(raw, STATIONERY)
            Labels.create(path, shown_cases(lists, CONFIRM_PER_SUPPLIER, seed, labeled))
        else:
            Labels.create(path, sample(raw, seed))
    server = make_server(Labels.load(path), port)
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"{url} (answers in {path}; Ctrl+C to close)", flush=True)
    if browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def evaluate(raw: Path) -> None:
    labels = Labels.load(raw / LABELS)
    stationery = read_lists(raw, STATIONERY)
    results = rank(labels, stationery)
    print("minimum | right first | in 3 | found | none: empty | wrong first | first not judged")
    for minimum in MINIMUMS:
        s = summarize(results, minimum)
        print(
            f"{minimum:.2f}{'*' if minimum == MIN_SCORE else ' '}   | {s.first}/{s.with_match} | "
            f"{s.in_three}/{s.with_match} | {s.found}/{s.with_match} | {s.empty}/{s.without_match} | "
            f"{s.wrong_first} | {s.unseen_first}"
        )
    hardware = read_lists(raw, HARDWARE)
    print(f"\nProducts without candidates, of {RANDOM_PER_LIST} at random per list, in the same trade")
    for trade in (stationery, hardware):
        for source, scores in best_scores(trade, RANDOM_PER_LIST, MINIMUMS[0], SEED).items():
            empty = (f"{m:.2f}: {sum(s < m for s in scores) / len(scores):.0%}" for m in MINIMUMS)
            print(f"{source}: {', '.join(empty)}")
    print()
    lists = [as_list(products) for products in (*stationery.values(), *hardware.values())]
    queries = [record_of(case.query) for case in labels.cases]
    for group in (lists[1:2], lists[1:]):
        times = []
        for query in queries:
            start = time.perf_counter()
            find_candidates(query, group)
            times.append(time.perf_counter() - start)
        rows = sum(len(item.latest.rows) for item in group)
        print(
            f"{len(group)} lists, {rows} rows: median {statistics.median(times) * 1000:.0f} ms, "
            f"worst {max(times) * 1000:.0f} ms"
        )


def comments(raw: Path, model: str, repeats: int, confirm: bool) -> None:
    api_key = os.environ.get("PRICOR_OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("PRICOR_OPENROUTER_API_KEY is not set")
    path = raw / (CONFIRMATION if confirm else LABELS)
    labels = Labels.load(path)
    lists = read_lists(raw, STATIONERY)
    groups = {"found by the search": found_pairs(labels, rank(labels, lists), lists, MIN_SCORE)}
    if not confirm:  # there, what was offered is what the search finds
        groups["offered to the person"] = pairs_of(labels)
    meter = UsageMeter(urllib_transport)
    reader = GemmaDifferenceReader(OpenRouterChatClient(api_key, model, transport=meter))
    log, times = [], []
    print(f"{model}\npairs | run | wrong flagged: rules, model, both | right flagged | failed calls")
    for name, group in groups.items():
        for run in range(1, repeats + 1):
            verdicts = judge(reader, group)
            t = tally(group, verdicts)
            print(
                f"{name} | {run} | {t.rules_wrong}, {t.model_wrong}, {t.both_wrong} of {t.wrong} | "
                f"{t.rules_right}, {t.model_right}, {t.both_right} of {t.right} | "
                f"{t.failed}/{len(group)}",
                flush=True,
            )
            times += [verdict.seconds for verdict in verdicts]
            log += [
                {"pairs": name, "run": run, "error": verdict.error, "product": pairs[0].product}
                | {"candidates": [
                    {"text": pair.candidate, "right": pair.right, "rules": pair.rules, "model": flagged}
                    | {"differences": [[item.kind, item.product, item.candidate] for item in items]}
                    for pair, flagged, items in zip(
                        pairs, verdict.flagged, verdict.found, strict=True
                    )
                ]}
                for pairs, verdict in zip(group, verdicts, strict=True)
            ]
    report = json.dumps({"pairs": log, "odd answers": meter.odd}, ensure_ascii=False, indent=1)
    path.with_stem(f"{path.stem}-comments").write_text(report, encoding="utf-8")
    print(
        f"{meter.calls} calls, USD {meter.cost:.4f}; seconds: median {statistics.median(times):.1f}, "
        f"worst {max(times):.1f}; odd answers: {len(meter.odd)}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.matching", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    page = commands.add_parser("label", help="open the page to label products")
    page.add_argument("--seed", type=int, default=SEED)
    page.add_argument("--port", type=int, default=8252)
    page.add_argument("--no-browser", action="store_true")
    measure = commands.add_parser("evaluate", help="measure the search on the labels")
    ask = commands.add_parser("comments", help="measure the comments of a model on the labels")
    ask.add_argument("--model", default=DEFAULT_MODEL)
    ask.add_argument("--repeats", type=int, default=3)
    for command in (page, measure, ask):
        command.add_argument("--raw", type=Path, default=RAW)
    for command in (page, ask):
        command.add_argument("--confirm", action="store_true", help="use the other products")
    args = parser.parse_args()
    if args.command == "label":
        label(args.raw, args.seed, args.port, not args.no_browser, args.confirm)
    elif args.command == "comments":
        comments(args.raw, args.model, args.repeats, args.confirm)
    else:
        evaluate(args.raw)


if __name__ == "__main__":
    main()
