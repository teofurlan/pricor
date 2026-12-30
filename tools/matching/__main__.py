"""Labeled pairs for the candidate search.

`python -m tools.matching label` opens a page to say, one product at a time, which rows of another
supplier are the same. The answers go to `data/raw/`, which is not tracked by git, because they
hold the contents of real lists. Run it again to go on where it was left.
"""

import argparse
import webbrowser
from pathlib import Path

from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from tools.laya.dataset import find_snapshot_file

from .labels import Labels
from .pool import Case, build_cases
from .products import STATIONERY, read_products
from .server import make_server

RAW = Path("data/raw")
LABELS = Path("matching/labels.json")  # inside the raw folder
PER_SUPPLIER = 20


def sample(raw: Path, seed: int) -> list[Case]:
    """Products of the only two real lists that share brands. Those of the hardware suppliers
    rarely do, so labeling them mostly yields "none"."""
    reader = FileSpreadsheetReader()
    lists = {s.id: read_products(s, find_snapshot_file(raw, s.id), reader) for s in STATIONERY}
    return build_cases(lists, dict.fromkeys(lists, PER_SUPPLIER), seed)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.matching", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("label", help="open the page to label products")
    command.add_argument("--raw", type=Path, default=RAW)
    command.add_argument("--seed", type=int, default=252)
    command.add_argument("--port", type=int, default=8252)
    command.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    path = args.raw / LABELS
    if not path.exists():
        print("Choosing the products...")
        Labels.create(path, sample(args.raw, args.seed))
    server = make_server(Labels.load(path), args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"{url} (answers in {path}; Ctrl+C to close)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
