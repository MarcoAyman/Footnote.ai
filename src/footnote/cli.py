"""`footnote` command line (stdlib argparse). Spine-owned: builders fill the target functions, never this file.

Every command maps to `<module>:<function>(args: argparse.Namespace) -> int`, imported lazily. A target that does
not exist yet prints `not built yet (phase PX)` and exits 1. Import errors inside a built module are not hidden.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from footnote import __version__


@dataclass(frozen=True)
class Command:
    words: tuple[str, ...]
    module: str
    func: str
    phase: str
    help: str
    args: Callable[[argparse.ArgumentParser], None] = field(default=lambda p: None)


def _probe_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--full", action="store_true", help="full probe: one-token chat calls (7.2); loads the local model"
    )
    p.add_argument("--provider", choices=["ollama", "nvidia", "all"], default="all")
    p.add_argument("--json", action="store_true", help="print JSON instead of a table")


def _openapi_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--out", default="docs/api/openapi.json")


def _gpu_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--threshold-mb", type=int, default=None, help="default: settings gpu.busy_vram_mb")


def _worker_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--once", action="store_true", help="process at most one job, then exit")


_INGEST_STAGES = ["triage", "convert", "normalise", "tree", "chunk", "metadata", "embed", "store"]


def _ingest_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--index", choices=["all", "slice"], default="all")
    p.add_argument("--fresh", action="store_true", help="ignore finished documents and start over")
    p.add_argument("--only", default=None, help="comma list of manifest doc ids or file names")
    p.add_argument("--until", choices=_INGEST_STAGES, default="store", help="last stage to run")


def _ingest_doc_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("ref", help="manifest doc id (A01), file name, or a PDF path (never stored)")
    p.add_argument("--until", choices=_INGEST_STAGES, default="store", help="last stage to run")
    p.add_argument("--run", default=None, help="add to this ingest run instead of a new one")


def _ingest_status_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--run", default=None, help="run id (default: the latest ingest run)")
    p.add_argument("--json", action="store_true")


def _ask_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("question")
    p.add_argument(
        "--provider", default=None, help="auto|ollama|nvidia (also local|cloud); default: settings"
    )
    p.add_argument("--thinking", action="store_true")
    p.add_argument("--json", action="store_true")


def _eval_run_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--split", choices=["dev", "test"], required=True)
    p.add_argument(
        "--provider", choices=["ollama", "nvidia"], default=None, help="default: eval.headline_provider"
    )
    p.add_argument("--slice", action="store_true", help="redistributable slice index only")
    p.add_argument("--retrieval-only", action="store_true", help="stages 0-1 + metrics (P7 clean clone)")


def _rescore_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--run", required=True, help="run id or path to a run directory")


def _repro_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--level", choices=["ingest", "retrieval", "eval"], required=True)
    p.add_argument("--provider", choices=["ollama", "nvidia"], default=None)


COMMANDS: tuple[Command, ...] = (
    Command(("db", "migrate"), "footnote.db.migrate", "cli_migrate", "P1a", "apply DB migrations"),
    Command(
        ("db", "janitor"), "footnote.worker.janitor", "cli_janitor", "P1a", "finish sessions left in deleting"
    ),
    Command(("llm", "probe"), "footnote.llm.probe", "cli_probe", "P1b", "probe providers", _probe_args),
    Command(("serve",), "footnote.api.app", "cli_serve", "P1c", "run the API on 127.0.0.1:8040"),
    Command(
        ("api", "openapi"), "footnote.api.app", "cli_openapi", "P1c", "write the OpenAPI JSON", _openapi_args
    ),
    Command(
        ("gpu", "check"), "footnote.runs.gpulock", "cli_gpu_check", "P1c", "refuse if GPU busy", _gpu_args
    ),
    Command(
        ("worker",), "footnote.worker.loop", "cli_worker", "P2", "run the ingestion worker", _worker_args
    ),
    Command(
        ("ingest", "library"),
        "footnote.ingest.pipeline",
        "cli_ingest_library",
        "P2",
        "build the index",
        _ingest_args,
    ),
    Command(
        ("ingest", "doc"),
        "footnote.ingest.pipeline",
        "cli_ingest_doc",
        "P2",
        "ingest one document into a run",
        _ingest_doc_args,
    ),
    Command(
        ("ingest", "status"),
        "footnote.ingest.pipeline",
        "cli_ingest_status",
        "P2",
        "per-document stage status of an ingest run",
        _ingest_status_args,
    ),
    Command(
        ("ask",), "footnote.api.routes.ask", "cli_ask", "P4", "stateless ask over the library", _ask_args
    ),
    Command(("demo",), "footnote.worker.jobs", "cli_demo", "P4", "load BGB + lease into a fresh session"),
    Command(("eval", "run"), "footnote.evalrun.run", "cli_eval_run", "P4", "eval run", _eval_run_args),
    Command(("eval", "tune"), "footnote.evalrun.run", "cli_tune", "P4", "the pre-registered dev grid"),
    Command(
        ("eval", "rescore"), "footnote.evalrun.run", "cli_rescore", "P4", "recompute metrics", _rescore_args
    ),
    Command(
        ("eval", "hydrate"),
        "footnote.evalrun.run",
        "cli_hydrate",
        "P3",
        "refill eval/private from the corpus",
    ),
    Command(("eval", "repro"), "footnote.evalrun.repro", "cli_repro", "P6", "repro levels 2-4", _repro_args),
    Command(("export",), "footnote.export", "cli_export", "P5", "write web snapshot files"),
    Command(("readme",), "footnote.results", "cli_readme", "P6", "generate README numbers"),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="footnote", description="Footnote.ai command line")
    parser.add_argument("--version", action="version", version=f"footnote {__version__}")
    parser.add_argument("--settings", default=None, help="settings YAML (default: config/settings.yaml)")
    top = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)
    groups: dict[str, argparse._SubParsersAction] = {}
    for cmd in COMMANDS:
        if len(cmd.words) == 1:
            sub = top.add_parser(cmd.words[0], help=cmd.help)
        else:
            group, name = cmd.words
            if group not in groups:
                gp = top.add_parser(group, help=f"{group} commands")
                groups[group] = gp.add_subparsers(dest="subcommand", metavar="SUBCOMMAND", required=True)
            sub = groups[group].add_parser(name, help=cmd.help)
        cmd.args(sub)
        sub.set_defaults(_cmd=cmd)
    return parser


def _not_built(cmd: Command) -> int:
    print(f"footnote {' '.join(cmd.words)}: not built yet (phase {cmd.phase})", file=sys.stderr)
    return 1


def dispatch(cmd: Command, args: argparse.Namespace) -> int:
    try:
        spec = importlib.util.find_spec(cmd.module)
    except ModuleNotFoundError:
        spec = None
    if spec is None:
        return _not_built(cmd)
    fn = getattr(importlib.import_module(cmd.module), cmd.func, None)
    if fn is None:
        return _not_built(cmd)
    return int(fn(args) or 0)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.settings:
        os.environ["FOOTNOTE_SETTINGS"] = args.settings
        from footnote.settings import reset_settings

        reset_settings()
    return dispatch(args._cmd, args)
