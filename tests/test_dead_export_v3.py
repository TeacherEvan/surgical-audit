"""v3.0.0 barrel-aware dead-export regression tests.

Pins the P0 defects from the v2.4 self-audit: barrel re-exports must not mask
dead exports, duplicate dead export names must not mask each other, and unused
pure barrels are reported in a first-class dead_barrels bucket.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import jsonschema

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
SCHEMAS_DIR = SKILL_ROOT / "schemas"


def _sweep(tmp_path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(SCRIPTS_DIR / "dead_export_sweep.py"),
            str(tmp_path),
            "--src",
            "src",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data: dict[str, Any] = json.loads(proc.stdout)
    schema = json.loads(
        (SCHEMAS_DIR / "dead-export-sweep.schema.json").read_text(encoding="utf-8")
    )
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(data)
    return data


def test_barrel_reexport_does_not_mask_dead_export(tmp_path: Path) -> None:
    """An unused index.ts re-export must not make a dead export look live."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "feature.ts").write_text(
        "export function foo() { return 1; }\n", encoding="utf-8"
    )
    (src / "index.ts").write_text(
        "export { foo } from './feature';\n", encoding="utf-8"
    )
    data = _sweep(tmp_path)
    dead = {(r["path"], r["name"]) for r in data["dead_value_exports"]}
    assert ("src/feature.ts", "foo") in dead
    assert "src/index.ts" in data["dead_barrels"]


def test_live_export_through_barrel_chain(tmp_path: Path) -> None:
    """A production import via a barrel keeps the export live and barrel used."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "feature.ts").write_text(
        "export function used() { return 1; }\n", encoding="utf-8"
    )
    (src / "index.ts").write_text(
        "export { used } from './feature';\n", encoding="utf-8"
    )
    (src / "app.ts").write_text(
        "import { used } from './index';\nconsole.log(used());\n", encoding="utf-8"
    )
    data = _sweep(tmp_path)
    dead = {r["name"] for r in data["dead_value_exports"]}
    assert "used" not in dead
    assert "src/index.ts" not in data["dead_barrels"]


def test_duplicate_dead_names_do_not_mask_each_other(tmp_path: Path) -> None:
    """Two files declaring the same dead export must both be reported dead."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.ts").write_text("export const dup = 1;\n", encoding="utf-8")
    (src / "b.ts").write_text("export const dup = 2;\n", encoding="utf-8")
    data = _sweep(tmp_path)
    dead = {(r["path"], r["name"]) for r in data["dead_value_exports"]}
    assert ("src/a.ts", "dup") in dead
    assert ("src/b.ts", "dup") in dead
    assert data["duplicate_export_names"]["dup"] == ["src/a.ts", "src/b.ts"]


def test_wildcard_barrel_and_namespace_import(tmp_path: Path) -> None:
    """export * from + import * as ns resolves liveness through the barrel."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "feature.ts").write_text(
        "export function wild() { return 1; }\n", encoding="utf-8"
    )
    (src / "index.ts").write_text("export * from './feature';\n", encoding="utf-8")
    (src / "app.ts").write_text(
        "import * as ns from './index';\nns.wild();\n", encoding="utf-8"
    )
    data = _sweep(tmp_path)
    dead = {r["name"] for r in data["dead_value_exports"]}
    assert "wild" not in dead
    assert "src/index.ts" not in data["dead_barrels"]


def test_explicit_mjs_and_ts_nodenext_extensions(tmp_path: Path) -> None:
    """Explicit .mjs and TS NodeNext .js->.ts specifiers resolve barrel graphs."""
    mjs_root = tmp_path / "mjs_case"
    mjs_src = mjs_root / "src"
    mjs_src.mkdir(parents=True)
    (mjs_src / "feature.mjs").write_text(
        "export function foo() { return 1; }\n", encoding="utf-8"
    )
    (mjs_src / "index.mjs").write_text(
        "export { foo } from './feature.mjs';\n", encoding="utf-8"
    )
    dead_mjs = _sweep(mjs_root)
    assert ("src/feature.mjs", "foo") in {
        (r["path"], r["name"]) for r in dead_mjs["dead_value_exports"]
    }
    assert "src/index.mjs" in dead_mjs["dead_barrels"]

    (mjs_src / "app.mjs").write_text(
        "import * as ns from './index.mjs';\nconsole.log(ns);\n", encoding="utf-8"
    )
    live_mjs = _sweep(mjs_root)
    assert "foo" not in {r["name"] for r in live_mjs["dead_value_exports"]}
    assert "src/index.mjs" not in live_mjs["dead_barrels"]

    ts_root = tmp_path / "ts_case"
    ts_src = ts_root / "src"
    ts_src.mkdir(parents=True)
    (ts_src / "feature.ts").write_text(
        "export function bar() { return 2; }\n", encoding="utf-8"
    )
    (ts_src / "index.ts").write_text(
        "export { bar } from './feature.js';\n", encoding="utf-8"
    )
    dead_ts = _sweep(ts_root)
    assert ("src/feature.ts", "bar") in {
        (r["path"], r["name"]) for r in dead_ts["dead_value_exports"]
    }
    assert "src/index.ts" in dead_ts["dead_barrels"]

    (ts_src / "app.ts").write_text(
        "import * as ns from './index.js';\nconsole.log(ns);\n", encoding="utf-8"
    )
    live_ts = _sweep(ts_root)
    assert "bar" not in {r["name"] for r in live_ts["dead_value_exports"]}
    assert "src/index.ts" not in live_ts["dead_barrels"]


def test_multihop_wildcard_barrel_and_selective_named_import(tmp_path: Path) -> None:
    """Two-hop export * stays live; named import leaves sibling export dead."""
    chain_root = tmp_path / "chain"
    sub = chain_root / "src" / "sub"
    sub.mkdir(parents=True)
    (chain_root / "src" / "leaf.ts").write_text(
        "export function liveFn() { return 1; }\n", encoding="utf-8"
    )
    (sub / "index.ts").write_text("export * from '../leaf';\n", encoding="utf-8")
    (chain_root / "src" / "index.ts").write_text(
        "export * from './sub';\n", encoding="utf-8"
    )
    (chain_root / "src" / "app.ts").write_text(
        "import * as ns from './index';\nconsole.log(ns);\n", encoding="utf-8"
    )
    chain_data = _sweep(chain_root)
    assert "liveFn" not in {r["name"] for r in chain_data["dead_value_exports"]}
    assert chain_data["dead_barrels"] == []

    named_root = tmp_path / "named"
    named_src = named_root / "src"
    named_src.mkdir(parents=True)
    (named_src / "leaf.ts").write_text(
        "export function liveFn() { return 1; }\n"
        "export function deadFn() { return 2; }\n",
        encoding="utf-8",
    )
    (named_src / "index.ts").write_text("export * from './leaf';\n", encoding="utf-8")
    (named_src / "app.ts").write_text(
        "import { liveFn } from './index';\nconsole.log(liveFn());\n", encoding="utf-8"
    )
    named_data = _sweep(named_root)
    dead_names = {r["name"] for r in named_data["dead_value_exports"]}
    assert "liveFn" not in dead_names
    assert "deadFn" in dead_names


def test_src_filter_scopes_dead_barrels(tmp_path: Path) -> None:
    """--src src excludes unused barrels outside src/."""
    src = tmp_path / "src"
    examples = tmp_path / "examples"
    src.mkdir()
    examples.mkdir()
    (src / "app.ts").write_text("export const x = 1;\n", encoding="utf-8")
    (examples / "index.ts").write_text(
        "export { x } from '../src/app';\n", encoding="utf-8"
    )
    data = _sweep(tmp_path)
    assert "examples/index.ts" not in data["dead_barrels"]


def test_regex_and_svelte_markup_do_not_hide_exports(tmp_path: Path) -> None:
    """Regex literals with quotes and Svelte apostrophes do not desync exports."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "re.ts").write_text(
        "const r = /['\"]/;\nexport function realDead() { return 1; }\n",
        encoding="utf-8",
    )
    (src / "Comp.svelte").write_text(
        "<p>don't panic</p>\n<script>\n"
        "export function deadHelper() { return 1; }\n"
        "</script>\n",
        encoding="utf-8",
    )
    data = _sweep(tmp_path)
    dead = {(r["path"], r["name"]) for r in data["dead_value_exports"]}
    assert ("src/re.ts", "realDead") in dead
    assert ("src/Comp.svelte", "deadHelper") in dead


def test_text_report_includes_dead_barrels_and_updated_footer(tmp_path: Path) -> None:
    """Text mode prints DEAD BARRELS and replaces the stale barrel disclaimer."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "feature.ts").write_text(
        "export function foo() { return 1; }\n", encoding="utf-8"
    )
    (src / "index.ts").write_text(
        "export { foo } from './feature';\n", encoding="utf-8"
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(SCRIPTS_DIR / "dead_export_sweep.py"),
            str(tmp_path),
            "--src",
            "src",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "DEAD BARRELS (1)" in proc.stdout
    assert "src/index.ts" in proc.stdout
    assert "barrels and dynamic access are not followed" not in proc.stdout


def test_regex_can_start_after_single_operator() -> None:
    """`a + /['"]/` is a regex division disambiguator, not a `++` operator."""
    import importlib.util
    from types import ModuleType

    path = SCRIPTS_DIR / "dead_export_sweep.py"
    spec = importlib.util.spec_from_file_location("sa_dead_export_sweep_t", path)
    assert spec is not None and spec.loader is not None
    mod: ModuleType = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod._regex_can_start("+", "a + /['\"]/", 4) is True
    assert mod._regex_can_start("-", "a - /x/", 4) is True
    assert mod._regex_can_start("+", "a ++ /x/", 5) is False
