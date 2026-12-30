"""Labeled pairs for the candidate search.

`python -m tools.matching label` opens a page to say, one product at a time, which rows of another
supplier are the same. The answers go to `data/raw/`, which is not tracked by git, because they
hold the contents of real lists. Run it again to go on where it was left.

`python -m tools.matching evaluate` says how the search does on those answers, for several minimum
scores, for how many products of any kind it finds nothing, and how long it takes (over a minute
in all). The results are in `docs/candidate-search.md`.
"""

import argparse
import statistics
import time
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from pricor.domain.candidate_search import MIN_SCORE, find_candidates
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from tools.laya.dataset import find_snapshot_file

from .evaluate import as_list, best_scores, rank, record_of, summarize
from .labels import Labels
from .pool import Case, build_cases
from .products import HARDWARE, STATIONERY, ListSource, Product, read_products
from .server import make_server

RAW = Path("data/raw")
LABELS = Path("matching/labels.json")  # inside the raw folder
PER_SUPPLIER = 20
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


def label(raw: Path, seed: int, port: int, browser: bool) -> None:
    path = raw / LABELS
    if not path.exists():
        print("Choosing the products...")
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


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.matching", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    page = commands.add_parser("label", help="open the page to label products")
    page.add_argument("--seed", type=int, default=SEED)
    page.add_argument("--port", type=int, default=8252)
    page.add_argument("--no-browser", action="store_true")
    measure = commands.add_parser("evaluate", help="measure the search on the labels")
    for command in (page, measure):
        command.add_argument("--raw", type=Path, default=RAW)
    args = parser.parse_args()
    if args.command == "label":
        label(args.raw, args.seed, args.port, not args.no_browser)
    else:
        evaluate(args.raw)


if __name__ == "__main__":
    main()
