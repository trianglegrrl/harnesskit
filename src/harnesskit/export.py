"""`hk bench export` (SPEC section 6): what a paper may use, or a refusal."""

from __future__ import annotations

import json
from pathlib import Path

from harnesskit import (
    apart,
    gitrepo,
    hashing,
    held,
    criteria,
    figures,
    identity,
    isolation,
    lock,
    measure,
    methodlog,
    otherruns,
    score,
    sincelock,
    repocode,
    stats,
)

_PENDING = "approval-pending"


class ExportError(Exception):
    """Nothing is exported."""


def _failed(context: score.Context) -> None:
    for run in context.found.runs:
        if run.record["status"] not in ("ok", "cannot-read"):
            raise ExportError(f"{run.name} failed: {run.record['reason']}")


def _terms(context: score.Context) -> dict[str, dict[str, str]]:
    """The terms_state of everything the export touches, as bench.toml has it
    now (no lock holds it); refused while any is pending."""
    read: dict[str, dict[str, str]] = {}
    bench = context.loaded.bench
    tools = {t.id: t for t in bench.tools}
    trees = {t.id: t for t in bench.trees}
    inputs = {i.id: i for i in bench.inputs}
    converters = {c.id: c for c in bench.converters}
    for config in (*context.configs, *context.unreadable):
        touched = [("tool", tools[config.tool]), ("tree", trees[config.tree])]
        touched += [("tree", trees[n]) for n in context.analysis.scoring_trees]
        item = inputs[config.input]
        while item.from_input:
            touched.append(("converter", converters[item.made_by]))
            item = inputs[item.from_input]
        for kind, thing in touched:
            read.setdefault(kind, {})[thing.id] = thing.terms_state
            if thing.terms_state == _PENDING:
                raise ExportError(
                    f"config {config.id} touches {kind} {thing.id}, whose terms "
                    f"are {_PENDING}"
                )
    return read


def _flagged(root: Path, context: score.Context) -> list[dict]:
    """Each flagged run with the Explains entry that names it and its results."""
    flagged = [r for r in context.found.runs if r.record.get("flags")]
    if not flagged:
        return []
    # The whole current log: the entry that explains a flagged run can only be
    # written after that run, and no lock holds it. It adds no truth, criterion
    # or figure; its text is exported so that a reader sees what it says.
    if problems := methodlog.check(root):
        raise ExportError(f"hk log check finds: {problems[0]}")
    entries = [
        e
        for e in methodlog.parse(methodlog.read_log(root))
        if e.fields.get("Analysis") == context.analysis.id
    ]
    found = []
    for run in flagged:
        name = f"{context.found.path.name}/{run.name}"
        entry = next((e for e in entries if name in methodlog.explained(e)), None)
        if entry is None:
            raise ExportError(
                f"{run.name} is flagged ({'; '.join(run.record['flags'])}) and no "
                f"METHOD_LOG.md entry for {context.analysis.id} explains it: add "
                f"one with '**{methodlog.EXPLAINS}:** {name}'"
            )
        found.append({"run": run.name, "entry": entry.number, "text": entry.text})
    return found


def _one_harnesskit(context: score.Context) -> dict:
    """The harnesskit that made the runs; one, or nothing is exported."""
    made = context.found.meta.get("harnesskit")
    seen = [made, *(r.record.get("harnesskit") for r in context.found.runs)]
    if any(not m or m != made for m in seen):
        raise ExportError("the results were made by different harnesskit sources")
    return made


def _not_isolated(context: score.Context) -> None:
    """Every run says what was cut. A project may require what is otherwise
    only recorded: then nothing had the network but a declared `prepare`."""
    required = context.loaded.bench.require_network_isolation
    for run in context.found.runs:
        if not isinstance(run.record.get("isolated"), dict):
            raise ExportError(f"{run.name} records no isolation; run again")
        if not required:
            continue
        if run.record.get("network") != measure.ISOLATED:
            raise ExportError(
                f"{run.name}: the project requires network isolation and this "
                "run was not isolated"
            )
        if had := isolation.undeclared(run.record):
            raise ExportError(
                f"{run.name}: the project requires network isolation and its "
                f"{', '.join(had)} had the network"
            )


def _isolation(context: score.Context) -> dict:
    """The network state for a reader, and each run's own map."""
    keys = ("isolated", "prepare_network")
    return {
        "network": isolation.lines(run.record for run in context.found.runs),
        "isolation": {
            run.name: {key: run.record.get(key) for key in keys}
            for run in context.found.runs
        },
    }


def _rehashed(root: Path, context: score.Context) -> None:
    """The full verify, data and artefacts included, before anything is said
    of what changed."""
    name = context.standing.name
    found = lock.verify(root, name, rehash=True, locked_entries_only=True)
    if found.changes:
        raise ExportError(f"lock {name} does not verify: {', '.join(found.changes)}")


def _run_lock_commit(root: Path, context: score.Context) -> str:
    """The commit of the lock the run was made under, which a later lock does
    not replace."""
    commit = context.found.meta.get("lock_commit")
    if not gitrepo.has_commit(root, commit):
        raise ExportError(
            f"the run's lock commit {commit} is not in this repository (rebased, "
            "or not fetched): what changed since the run cannot be told"
        )
    return commit


def _changed(root: Path, context: score.Context) -> list[str]:
    """Files in neither hash that changed after the run's lock, when the run
    began or now: named, or refused under `strict_tree`."""
    held, bench = context.standing, context.loaded.bench
    # a later lock has equal hashes, or the results would be stale, but its
    # commit would hide what changed between the run's and it
    since = _run_lock_commit(root, context)
    now = sincelock.names(root, held.record, since, bench)
    found = sorted({*now, *(context.found.meta.get("changed_since_lock") or ())})
    # code declared to be no part of the subject is named, never refused
    protocol = held.record["protocol"]["files"]
    strict = [n for n in found if not repocode.is_left_out(bench, n, protocol)]
    if strict and bench.strict_tree:
        raise ExportError(
            "strict_tree: tracked files changed after the lock and are in neither "
            f"hash (add them to protocol_files and lock again): {named(strict)}"
        )
    return found


def named(changed: list[str]) -> str:
    """Up to ten of them, and how many more."""
    more = len(changed) - 10
    return ", ".join(changed[:10]) + (f" and {more} more" if more > 0 else "")


def _one_value(config: str, key: str, runs: dict[str, object]) -> None:
    """Refuse a configuration whose runs do not share this, naming each."""
    if len({json.dumps(value, sort_keys=True) for value in runs.values()}) > 1:
        listed = "; ".join(f"{run} {value}" for run, value in sorted(runs.items()))
        raise ExportError(f"{config}: its runs differ in {key}: {listed}")


def _configurations(context: score.Context) -> dict[str, dict]:
    """Per configuration, the platform and what each run had installed."""
    found = {}
    for config in context.configs:
        runs = context.runs(config.id)
        platforms = {r.name: r.record.get("platform") for r in runs}
        installs = {
            r.name: r.record["install_sha256"]
            for r in runs
            if "install_sha256" in r.record
        }
        _one_value(config.id, "platform", platforms)
        _one_value(config.id, "install_sha256", installs)
        found[config.id] = {
            "variant": config.variant,
            "platform": next(iter(platforms.values()), None),
            "install_sha256": installs,
        }
    return found


def _which_run(context: score.Context) -> dict:
    """This result set, and the others scored under the same lock."""
    locked = context.standing.record
    hashes = locked["protocol"]["hash"], locked["subject"]["hash"]
    return {
        "results": context.found.path.resolve().name,
        "started": min(str(r.record["started"]) for r in context.found.runs),
        "other_runs_under_this_lock": otherruns.beside(context.found.path, *hashes),
    }


def _untried(scored: score.Score) -> None:
    """No number of a truth leaves unless a shuffle of it was seen to fail."""
    scored_ = {(c.truth, c.tree) for c in scored.cells if c.units}
    if missing := sorted(scored_ - scored.canaried):
        truth, tree = missing[0]
        raise ExportError(f"no shuffle canary was tried for {truth} on {tree}")


def _accuracy_row(row: dict) -> dict:
    flat = {k: v for k, v in row.items() if k != "counts"}
    flat |= {name.replace(" ", "_"): count for name, count in row["counts"].items()}
    for name in ("conflict", "exact"):
        k, n = row["counts"][name], row["n"]
        low, high = stats.wilson(k, n) or (None, None)
        flat |= {f"{name}_share": k / n if n else None}
        flat |= {f"{name}_low": low, f"{name}_high": high}
    return flat


def _tables(scored: score.Score, per_config: dict) -> tuple[dict, dict]:
    primary = {c.id for c in scored.context.configs if c.primary}
    rows = [_accuracy_row(row) for row in scored.report()["rows"]]

    def table(wanted: bool) -> dict:
        return {
            "accuracy": [r for r in rows if (r["config"] in primary) == wanted],
            "performance": [
                v for k, v in per_config.items() if (k in primary) == wanted
            ],
        }

    return table(True), table(False)


def _dropped(root: Path, context: score.Context) -> list[dict]:
    """The truths a locked entry of the method log took away, with the entry
    and whether it was written after a result."""
    entries = methodlog.parse(methodlog.read_log(root))
    locked = context.standing.record["log_entries"]
    return list(methodlog.standing_truths(entries, context.analysis.id, locked)[1])


def _document(
    root: Path, scored: score.Score, flagged: list[dict], changed: list[str]
) -> dict:
    context = scored.context
    per_config, left_out = figures.of(context)
    main, secondary = _tables(scored, per_config)
    report = scored.report()
    held = context.standing
    return {
        "analysis": context.analysis.id,
        "inclusion_rule": context.analysis.inclusion_rule,
        "harnesskit": _one_harnesskit(context),
        **_which_run(context),
        "configurations": _configurations(context),
        **_isolation(context),
        "exported_by": identity.of_this_package(),
        "launchers": dict(context.found.meta.get("launchers", {})),
        "lock": context.found.meta["lock"],
        "lock_commit": context.found.meta["lock_commit"],
        "head": context.found.meta.get("head"),
        "changed_since_lock": changed,
        "not_subject_code": list(context.loaded.bench.not_subject_code),
        "unhashed_beside_hashed": context.found.meta.get("unhashed_beside_hashed"),
        "protocol_hash": held.record["protocol"]["hash"],
        "subject_hash": held.record["subject"]["hash"],
        "artefacts": {
            r.record["tool"]: r.record["artefact_sha256"] for r in context.found.runs
        },
        "main": main,
        "secondary": secondary,
        "criteria": criteria.evaluate(scored, per_config),
        "truths": report["truths"],
        "dropped_truths": _dropped(root, context),
        "shuffle_check": report["shuffle_check"],
        "relation_changes": report["relation_changes"],
        "disagreement": report["disagreement"],
        "excluded": [
            {"tool": t.id, "reason": t.reason}
            for t in context.loaded.bench.tools
            if t.status == "excluded"
        ],
        "not_run": apart.not_run(context),
        "trees": list(apart.trees(root, context)),
        "flagged": flagged,
        "cannot_read": apart.cannot_read(context),
        "not_published": left_out,
    }


def export(root: Path, analysis: str, results: Path) -> dict:
    """The export as one document; raises rather than export what it may not."""
    root = root.resolve()
    try:
        context = score.checked(root, analysis, results)
        _one_harnesskit(context)
        _failed(context)
        _not_isolated(context)
        terms = _terms(context)
        flagged = _flagged(root, context)
        _rehashed(root, context)
        changed = _changed(root, context)
        scored = score.scored(root, context)
        _untried(scored)
        with score.holding(root, context):  # the trees are mapped again
            document = _document(root, scored, flagged, changed)
        return document | {"terms_state": terms}
    except (
        score.ScoreError,
        methodlog.MethodLogError,
        held.UnheldImport,
        gitrepo.GitError,
        hashing.HashError,
    ) as error:
        raise ExportError(str(error)) from None


def main_rows(document: dict, config: str) -> dict:
    """A configuration's rows of the main tables; a secondary one is refused."""
    found = {
        name: [r for r in rows if r["config"] == config]
        for name, rows in document["main"].items()
    }
    if any(found.values()):
        return found
    if any(
        r["config"] == config for rows in document["secondary"].values() for r in rows
    ):
        raise ExportError(
            f"{config} is a secondary configuration, not in the main table"
        )
    raise ExportError(f"{config} is not in the export")


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        value = json.dumps(value, sort_keys=True)
    return str(value).replace("\t", " ").replace("\n", "\\n")


def _tsv(rows: list[dict]) -> str:
    header = list(dict.fromkeys(key for row in rows for key in row))
    lines = ["\t".join(header)]
    lines += ["\t".join(_cell(row.get(key)) for key in header) for row in rows]
    return "".join(f"{line}\n" for line in lines)


def write(document: dict, out: Path) -> None:
    """One JSON document and a TSV for each table; never over an old export."""
    if out.exists():
        raise ExportError(f"{out} already exists; an export is never overwritten")
    main, secondary = document["main"], document["secondary"]
    criteria_rows = [
        {"criterion": c["criterion"], "verdict": c["verdict"]} | comparison
        for c in document["criteria"]
        for comparison in c["comparisons"]
    ]
    tables = {
        "accuracy": main["accuracy"],
        "performance": main["performance"],
        "secondary-accuracy": secondary["accuracy"],
        "secondary-performance": secondary["performance"],
        "criteria": criteria_rows,
        "excluded": [
            *document["excluded"],
            *(
                {"tool": t, "reason": "not run: no config in this analysis"}
                for t in document["not_run"]
            ),
        ],
        "trees": document["trees"],
        "cannot-read": document["cannot_read"],
    }
    files = {f"{name}.tsv": _tsv(rows) for name, rows in tables.items()}
    files["export.json"] = json.dumps(document, indent=2, sort_keys=True) + "\n"
    out.mkdir(parents=True)
    for name, text in files.items():
        with open(out / name, "x", encoding="utf-8") as handle:
            handle.write(text)
