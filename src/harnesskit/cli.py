"""The `hk` command. Exit 0: passed. 1: a check failed. 2: it could not run."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

from harnesskit import callsdiff, codecheck, commands, declare, export, lock
from harnesskit import declare_checks
from harnesskit import measure, methodlog, pairing
from harnesskit import runner, score

_EXPECTED_ERRORS = (
    callsdiff.CallsDiffError,
    declare.DeclareError,
    lock.LockError,
    methodlog.MethodLogError,
    runner.RunError,
    score.ScoreError,
    export.ExportError,
    OSError,
    UnicodeDecodeError,
)


def _report_problems(label: str, problems: list[str]) -> int:
    for problem in problems:
        print(problem)
    verdict = f"{len(problems)} problem(s)" if problems else "ok"
    print(f"{label}: {verdict}")
    return 1 if problems else 0


def _never_evaluated(loaded: declare.Declarations) -> list[str]:
    """Criteria no declared truth could give a verdict; `lock add` refuses them
    on the truths the method log names."""
    truths = pairing.declared_datasets(loaded.bench, loaded.truths)
    return [
        f"analysis {analysis.id}: {line}"
        for analysis in loaded.bench.analyses
        for line in pairing.unevaluable(loaded.bench, analysis, truths, "declared ")
    ]


def _bench_check(args: argparse.Namespace) -> int:
    loaded = declare.load(args.root)
    problems = list(loaded.problems)
    skipped = args.imports and bool(problems)
    if args.imports and not skipped:  # runs the project's parser modules
        problems = codecheck.bench_problems(args.root, loaded)
    for problem in problems:
        print(problem)
    missing = commands.missing_launchers(loaded.bench)
    never = [] if loaded.problems else _never_evaluated(loaded)
    for warning in (*missing, *declare_checks.no_effect(loaded.bench), *never):
        print(f"warning: {warning}")
    if skipped:
        print("imports not checked: fix the problems above first")
    if loaded.placeholders:
        print("placeholders:")
        for item in loaded.placeholders:
            print(f"  {item}")
    unfilled, wrong = len(loaded.placeholders), len(problems)
    failed = bool(unfilled or wrong)
    verdict = f"{unfilled} placeholders, {wrong} problems" if failed else "ok"
    print(f"bench check: {verdict}")
    return 1 if failed else 0


def _beside_the_timing(record: dict) -> str:
    """A time is never shown without how much was not called in it."""
    share = "-"
    if record.get("rows") and "no_calls" in record:
        share = f"{record['no_calls'] / record['rows']:.2f}"
    wall = f"{record['wall_s']:.2f} s" if "wall_s" in record else "-"
    return f"no-call share {share}, wall {wall}"


def _beside_hashed(found: dict) -> Iterator[str]:
    """Files in no hash that a tool may have read or left."""
    why = "a tool may read it: a first run and a later one are then not alike"
    if found.get("at_start"):
        names = ", ".join(found["at_start"])
        yield f"beside hashed files when the run began, and in no hash: {names} ({why})"
    if found.get("appeared"):
        names = ", ".join(f"{a['path']} (after {a['after_run']})" for a in found["appeared"])
        yield f"appeared beside hashed files during the run: {names}"


def _bench_run(args: argparse.Namespace) -> int:
    summary = runner.run(args.root, args.analysis, args.results, pilot=args.pilot)
    for record in summary.records:
        verdict = record["status"]
        if record["reason"]:
            verdict += f": {record['reason']}"
        elif record.get("flags"):
            verdict = f"flagged: {'; '.join(record['flags'])}"
        print(
            f"{record['config']} r{record['repetition']}: {verdict}; "
            f"{_beside_the_timing(record)}"
        )
    if any(r["network"] == measure.NOT_ISOLATED for r in summary.records):
        print(f"{measure.NOT_ISOLATED}: {measure.isolation_reason()}")
    if summary.ignored:
        print(f"ignored by git, not checked: {', '.join(summary.ignored)}")
    for line in _beside_hashed(summary.beside or {}):
        print(f"warning: {line}")
    for config, count in summary.stochastic.items():
        print(f"{config}: {count} sample(s) differ between repetitions")
    if summary.no_limit:
        print(
            "no max_no_call is declared: no run is flagged for no-calls "
            f"({', '.join(summary.no_limit)})"
        )
    tail = ""
    if summary.unreadable:
        tail = f", {summary.unreadable} could not read their input"
    print(
        f"{len(summary.records)} run(s), {summary.failed} failed, "
        f"{summary.flagged} flagged{tail}"
    )
    return 1 if summary.failed else 0


def _bench_score(args: argparse.Namespace) -> int:
    found = score.score(args.root, args.analysis, args.results)
    for line in score.lines(found.report()):
        print(line)
    return 0


def verdict_lines(found: dict) -> Iterator[str]:
    """A criterion's verdict, the one for each of several variants of the
    subject, and the one against each of several rivals."""
    yield f"criterion {found['criterion']} ({found['measure']}): {found['verdict']}"
    variants = found.get("by_variant", [])
    if len(variants) < 2:
        yield from _against(found["by_competitor"], "  ")
    for each in variants if len(variants) > 1 else ():
        yield f"  {each['variant'] or 'unnamed variant'}: {each['verdict']}"
        yield from _against(each["by_competitor"], "    ")


def _against(rivals: list[dict], indent: str) -> Iterator[str]:
    if len(rivals) > 1:
        for each in rivals:
            yield f"{indent}against {each['b']}: {each['verdict']}"


def _bench_export(args: argparse.Namespace) -> int:
    document = export.export(args.root, args.analysis, args.results)
    for config in args.main:
        export.main_rows(document, config)
    export.write(document, args.out)
    for found in document["criteria"]:
        for line in verdict_lines(found):
            print(line)
    for tool in document["not_run"]:
        print(f"not run: {tool} (declared run, no config in {args.analysis})")
    if changed := document["changed_since_lock"]:
        print(
            "warning: these tracked files changed after the lock and are in "
            "neither hash: if any shapes a result, add it to protocol_files: "
            f"{export.named(changed)}"
        )
    if others := document["other_runs_under_this_lock"]:
        listed = ", ".join(f"{r['results']} ({r['started']})" for r in others)
        print(f"warning: other scored runs under this lock: {listed}")
    print(f"wrote {args.out}")
    return 0


def _log_check(args: argparse.Namespace) -> int:
    return _report_problems("log check", methodlog.check(args.root))


def _lock_add(args: argparse.Namespace) -> int:
    path = lock.add(args.root, args.analysis, subject_only=args.subject)
    print(f"wrote {path.relative_to(args.root.resolve()).as_posix()}")
    if left := lock.left_out(path):
        print(
            f"in neither hash, by not_subject_code: {len(left)} tracked code "
            "file(s), named in the lock"
        )
    never = lock.criterion_warnings(args.root, args.analysis)
    for warning in (*lock.scoring_warnings(path), *never):
        print(f"warning: {warning}")
    print("Commit it and push before a scored run.")
    return 0


def _lock_verify(args: argparse.Namespace) -> int:
    result = lock.verify(
        args.root,
        args.analysis,
        rehash=args.rehash,
        run_version_cmd=args.run_version_cmd,
    )
    verdict = f"differs: {result.summary}" if result.changes else "ok"
    print(f"lock {result.name}: {verdict}")
    for change in result.changes:
        print(f"  {change}")
    if result.version == "checked":
        print("version: checked")
    elif result.version == "not checked":
        print("version: not checked (--run-version-cmd runs the checkout's command)")
    print(f"pushed: {'yes' if result.pushed else 'no'}")
    return 1 if result.changes else 0


def _calls_diff(args: argparse.Namespace) -> int:
    ignore = [name for group in args.ignore for name in group.split(",") if name]
    result = callsdiff.diff(args.old, args.new, key=args.key, ignore=ignore)
    lines, passed = callsdiff.report(result), not result.changes
    if args.expect:
        expected = callsdiff.read_expected(args.expect)
        outcome = callsdiff.compare_expected(result, expected)
        lines += callsdiff.expected_report(outcome)
        passed = outcome.ok
    for line in lines:
        print(line)
    return 0 if passed else 1


def _group(commands: argparse._SubParsersAction, name: str, text: str):
    group = commands.add_parser(name, help=text)
    return group.add_subparsers(required=True, metavar="action")


def _bench_commands(commands, rooted: argparse.ArgumentParser) -> None:
    bench = _group(commands, "bench", "the declarations")
    check = bench.add_parser("check", parents=[rooted], help="validate them")
    check.add_argument(
        "--imports", action="store_true", help="import the parsers too: runs them"
    )
    check.set_defaults(handler=_bench_check)
    run = bench.add_parser("run", parents=[rooted], help="run an analysis")
    run.add_argument("analysis")
    run.add_argument("--results", type=Path, required=True, help="a new directory")
    run.add_argument(
        "--pilot", action="store_true", help="without a lock; never scored"
    )
    run.set_defaults(handler=_bench_run)
    scoring = bench.add_parser("score", parents=[rooted], help="score its results")
    scoring.add_argument("analysis")
    scoring.add_argument("--results", type=Path, required=True)
    scoring.set_defaults(handler=_bench_score)
    out = bench.add_parser("export", parents=[rooted], help="write what may be used")
    out.add_argument("analysis")
    out.add_argument("--results", type=Path, required=True)
    out.add_argument("--out", type=Path, required=True, help="a new directory")
    out.add_argument(
        "--main",
        action="append",
        default=[],
        help="config that must be in the main table",
    )
    out.set_defaults(handler=_bench_export)


def _parser() -> argparse.ArgumentParser:
    rooted = argparse.ArgumentParser(add_help=False)
    rooted.add_argument(
        "--root", type=Path, default=Path("."), help="the project (default: .)"
    )
    parser = argparse.ArgumentParser(prog="hk", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")

    _bench_commands(commands, rooted)

    log = _group(commands, "log", "the method log")
    log_check = log.add_parser("check", parents=[rooted], help="validate it")
    log_check.set_defaults(handler=_log_check)

    locks = _group(commands, "lock", "protocol and subject hashes")
    actions = {}
    for name, handler in (("add", _lock_add), ("verify", _lock_verify)):
        action = actions[name] = locks.add_parser(name, parents=[rooted])
        action.add_argument("analysis", help="<analysis> or <analysis>.<n>")
        action.set_defaults(handler=handler)
    actions["add"].add_argument(
        "--subject",
        action="store_true",
        help="successor for a change to the tool under test only",
    )
    action.add_argument(
        "--rehash", action="store_true", help="recompute the files in each manifest"
    )
    action.add_argument(
        "--run-version-cmd",
        action="store_true",
        help="run the subject's version_cmd, if it and the artefact match the lock",
    )

    calls = _group(commands, "calls", "tables of calls")
    diff = calls.add_parser("diff", help="list the calls that moved")
    diff.add_argument("old", type=Path)
    diff.add_argument("new", type=Path)
    diff.add_argument("--key", required=True, help="the sample column")
    diff.add_argument(
        "--ignore", action="append", default=[], help="columns, comma-separated"
    )
    diff.add_argument(
        "--expect", type=Path, help="keys of the rows meant to move, one per line"
    )
    diff.set_defaults(handler=_calls_diff)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except _EXPECTED_ERRORS as error:
        print(f"hk: error: {' '.join(str(error).split())}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
