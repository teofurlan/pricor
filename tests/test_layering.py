"""Enforce the backend dependency rules described in CONTRIBUTING.md.

The backend is hexagonal and sliced by feature. A module's position is read
from its path under ``src/pricor``:

- ``domain/...`` and ``entrypoints/...`` are single top-level layers.
- ``application/``, ``ports/`` and ``adapters/`` live inside a feature slice
  (for example ``importing/adapters/...``) or under ``shared/`` for code used
  by several features. Flat top-level ``application/``, ``ports/`` or
  ``adapters/`` packages are forbidden.

Every ``*.py`` file is checked recursively, and relative imports are resolved,
so a subpackage cannot hide a violation.
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "pricor"

PACKAGE = "pricor"
TOP_LEVEL_LAYERS = {"domain", "entrypoints"}
SLICE_LAYERS = {"application", "ports", "adapters"}
SHARED = "shared"

FORBIDDEN_LAYERS = {
    "ports": {"application", "adapters", "entrypoints"},
    "application": {"adapters", "entrypoints"},
    "adapters": {"application", "entrypoints"},
}


def locate(parts: tuple[str, ...]) -> tuple[str | None, str | None]:
    """Return (slice, layer) for a module path relative to the package root."""
    if not parts:
        return None, None  # the package root itself
    first = parts[0]
    if first in TOP_LEVEL_LAYERS or first in SLICE_LAYERS:
        return None, first
    layer = parts[1] if len(parts) > 1 and parts[1] in SLICE_LAYERS else None
    return first, layer


def module_parts(path: Path, root: Path) -> tuple[str, ...]:
    parts = path.relative_to(root).with_suffix("").parts
    return parts[:-1] if parts[-1] == "__init__" else parts


def is_module(root: Path, parts: tuple[str, ...]) -> bool:
    target = root.joinpath(*parts)
    return target.is_dir() or target.with_suffix(".py").is_file()


def imported_modules(path: Path, root: Path) -> set[tuple[str, ...]]:
    """Every ``pricor`` module the file imports, as parts below the package root."""
    own = module_parts(path, root)
    package = own if path.name == "__init__.py" else own[:-1]
    found: set[tuple[str, ...]] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(tuple(alias.name.split(".")) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = (PACKAGE, *package[: len(package) - (node.level - 1)])
            else:
                base = ()
            module = (*base, *(node.module.split(".") if node.module else ()))
            found.add(module)
            # `from pricor.importing import adapters` imports a subpackage, so a
            # name counts on its own when it is a module on disk. Any other name
            # is a symbol of `module`, e.g. `from pricor import __version__`.
            for alias in node.names:
                candidate = (*module, alias.name)
                if is_module(root, candidate[1:]):
                    found.add(candidate)
    return {parts[1:] for parts in found if parts and parts[0] == PACKAGE}


def broken_rule(source: tuple[str | None, str | None], target: tuple[str | None, str | None]) -> str | None:
    source_slice, source_layer = source
    target_slice, target_layer = target
    if source_layer == "entrypoints":
        return None
    if source_layer == "domain":
        package_root = (None, None)
        if target_layer == "domain" or target == package_root:
            return None
        return "domain depends only on domain"
    if target_layer in FORBIDDEN_LAYERS.get(source_layer, set()):
        return f"{source_layer} must not depend on {target_layer}"
    if source_slice == SHARED and target_slice not in (None, SHARED):
        return "shared must not depend on a feature slice"
    if (
        source_slice is not None
        and target_layer == "adapters"
        and target_slice not in (None, SHARED, source_slice)
    ):
        return "a slice must not use another slice's adapters"
    return None


def layering_violations(root: Path) -> list[str]:
    offenders = []
    for path in sorted(root.rglob("*.py")):
        parts = module_parts(path, root)
        if parts and parts[0] in SLICE_LAYERS:
            offenders.append(
                f"{path.relative_to(root).as_posix()} lives in flat top-level {parts[0]}/ "
                "(must live inside a feature slice or shared/)"
            )
            continue
        source = locate(parts)
        for target in sorted(imported_modules(path, root)):
            reason = broken_rule(source, locate(target))
            if reason:
                name = ".".join((PACKAGE, *target))
                offenders.append(f"{path.relative_to(root).as_posix()} imports {name} ({reason})")
    return offenders


def test_backend_respects_layering():
    assert layering_violations(SRC) == []


def write_module(root: Path, relative: str, source: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


@pytest.mark.parametrize(
    ("relative", "source", "reason"),
    [
        ("importing/ports/port.py", "import pricor.importing.application.use_case\n", "ports must not depend on application"),
        ("importing/adapters/store.py", "from pricor.entrypoints import wiring\n", "adapters must not depend on entrypoints"),
        ("domain/price.py", "from pricor.importing.ports.reader import Reader\n", "domain depends only on domain"),
        ("domain/price.py", "import pricor._helpers\n", "domain depends only on domain"),
        (
            "export/adapters/writer.py",
            "from pricor._internal.adapters import client\n",
            "a slice must not use another slice's adapters",
        ),
        (
            "importing/application/use_case.py",
            "from pricor.importing.adapters.reader import Reader\n",
            "application must not depend on adapters",
        ),
        ("importing/application/use_case.py", "from ..adapters import reader\n", "application must not depend on adapters"),
        ("importing/application/use_case.py", "from pricor.importing import adapters\n", "application must not depend on adapters"),
        (
            "export/adapters/deep/writer.py",
            "from pricor.importing.adapters.reader import Reader\n",
            "a slice must not use another slice's adapters",
        ),
        (
            "shared/adapters/client.py",
            "from pricor.memory.ports.store import Store\n",
            "shared must not depend on a feature slice",
        ),
    ],
)
def test_layering_check_reports_violations_in_any_subpackage(tmp_path, relative, source, reason):
    write_module(tmp_path, "importing/adapters/__init__.py", "")
    write_module(tmp_path, relative, source)

    offenders = layering_violations(tmp_path)

    assert len(offenders) == 1
    assert offenders[0].startswith(f"{relative} imports ")
    assert offenders[0].endswith(f"({reason})")


@pytest.mark.parametrize(
    ("relative", "layer"),
    [
        ("application/use_case.py", "application"),
        ("ports/port.py", "ports"),
        ("adapters/store.py", "adapters"),
        ("adapters/__init__.py", "adapters"),
    ],
)
def test_layering_check_rejects_flat_top_level_layers(tmp_path, relative, layer):
    write_module(tmp_path, relative, "")

    offenders = layering_violations(tmp_path)

    assert offenders == [
        f"{relative} lives in flat top-level {layer}/ (must live inside a feature slice or shared/)"
    ]


def test_layering_check_allows_inward_and_shared_dependencies(tmp_path):
    write_module(
        tmp_path,
        "importing/application/use_case.py",
        "from pricor.domain.plan import Plan\n"
        "from pricor.importing.ports.reader import Reader\n"
        "from pricor.shared.ports.chat import ChatClient\n"
        "from ..ports import reader\n",
    )
    write_module(
        tmp_path,
        "importing/adapters/reader.py",
        "from pricor.shared.adapters.chat import GeminiClient\nfrom .helpers import parse\n",
    )
    write_module(tmp_path, "domain/plan.py", "from .roles import Role\nfrom pricor import __version__\nimport json\n")
    write_module(tmp_path, "entrypoints/wiring.py", "from pricor.importing.adapters.reader import Reader\n")

    assert layering_violations(tmp_path) == []
