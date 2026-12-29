"""The directories and the once-only steps of one run."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping
from pathlib import Path

from harnesskit import hashing, install, parsed, protocol, runexec, runplan
from harnesskit import runprepare, stamps, workdir
from harnesskit.launch import Machine
from harnesskit.runplan import Job, RunError


def _measured(done: runexec.Repetition) -> dict:
    outcomes = done.outcomes
    peaks = [o.peak_bytes for o in outcomes if o.peak_bytes is not None]
    statuses = [o.exit_status for o in outcomes]
    return {
        "command": done.commands[0],
        "processes": len(outcomes),
        "exit_status": next((s for s in statuses if s != 0), 0),
        "wall_s": sum(o.wall_s for o in outcomes),
        "cpu_s": sum(o.cpu_s for o in outcomes),
        "peak_bytes": max(peaks, default=None),
        "publishable": all(o.publishable for o in outcomes),
        "memory_method": outcomes[0].method,
    }


def _judged(job: Job, done: runexec.Repetition) -> dict:
    """Status, counts by status, and flags. A run that may not keep calls
    keeps all of these: they say nothing of any call."""
    reason = done.reason
    status = "cannot-read" if done.cannot_read else "failed" if reason else "ok"
    found = {"status": status, "reason": reason}
    found["rows"] = len(done.rows)
    if done.rows:
        no_calls, failed = parsed.counts(done.rows)
        found["calls"] = len(done.rows) - no_calls - failed
        found |= {"no_calls": no_calls, "failed_samples": failed}
        found["flags"] = parsed.flags(done.rows, job.max_no_call, job.max_failed)
    return found


def _write_calls(path: Path, rows: tuple[parsed.Row, ...]) -> None:
    lines = ["sample\tstatus\tcall"]
    lines += [f"{r.sample}\t{r.status}\t{r.call or ''}" for r in rows]
    with open(path, "x", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


class State:
    def __init__(
        self,
        machine: Machine,
        results: Path,
        scratch: Path,
        install_root: Path,
        locked: Mapping | None = None,
        watch: Callable[[], None] | None = None,
    ):
        self.machine, self.results, self.scratch = machine, results, scratch
        self.install_root = install_root
        self.locked = locked  # the lock's record, for a scored run
        self.watch = watch  # what a scored run requires of the tree
        self.preparation: list[dict] = []
        self._work: dict[Path, tuple[str, dict]] = {}
        self._prepared: dict[Path, workdir.Snapshot] = {}
        self._converted: dict[str, Path] = {}

    def _base(self, job: Job) -> Path:
        """Where outputs go: results if calls may be kept, else scratch."""
        return self.results if job.keep else self.scratch

    def directory(self, job: Job) -> Path | None:
        if not install.uses(job):
            return None
        return self.install_root / install.key(
            self.machine.root, job, bool(self.machine.prefix)
        )

    def _install(self, job: Job, folder: Path, directory: Path) -> tuple[str, dict]:
        record = runprepare.installed(self.machine, job, folder, directory)
        text = record.pop("manifest")
        self.preparation.append(record)
        if record["failed"]:
            return record["failed"], {}
        kept = self.results / "install" / f"{directory.name}.sha256"
        kept.parent.mkdir(exist_ok=True)
        if not kept.exists():
            kept.write_text(text, encoding="utf-8")
        return "", {"manifest": text, "path": kept}

    def work(self, job: Job) -> tuple[Path, str, dict]:
        """The job's work directory, prepared; why preparing failed; and what
        was installed."""
        folder = self._base(job) / "work" / runprepare.work_key(job.config)
        if folder not in self._work:
            folder.mkdir(parents=True)
            directory = self.directory(job)
            if directory:
                self._work[folder] = self._install(job, folder, directory)
            else:
                step = runprepare.prepare(self.machine, job, folder)
                if step:
                    self.preparation.append(step)
                self._work[folder] = (step["failed"] if step else "", {})
            self._prepared[folder] = workdir.taken(folder)
        return folder, *self._work[folder]

    def _unwritten(self, name: str, work: Path, outputs: Path) -> None:
        """Refuse a run that changed what every other run of the tool reads."""
        if moved := workdir.changed(work, self._prepared[work]):
            shutil.rmtree(outputs, ignore_errors=True)
            raise RunError(
                f"{name} changed {{work}}: {', '.join(moved[:5])}. A run may not "
                "write there; build indexes in prepare (each run starts in a "
                "new, empty working directory)"
            )

    def checker(
        self, job: Job, before: dict[str, str], installed: dict
    ) -> Callable[[], None]:
        """Whether everything hashed is still as it was; raises naming the file."""
        root = self.machine.root

        def check() -> None:
            runplan.unchanged(root, job, before)
            if installed:
                install.verify(self.directory(job), installed["manifest"])
            if self.locked:
                code = self.locked["subject"]["repository_code"]
                files = self.locked["protocol"]["files"] | code
                subject = self.locked["subject"]["id"]
                if moved := protocol.moved(root, files, subject):
                    raise RunError(f"{', '.join(moved)} changed since the run began")
            if self.watch:
                self.watch()

        return check

    def _between(
        self, job: Job, check: Callable[[], None], installed: dict
    ) -> Callable[[], None]:
        """For a tool started once per sample, where hashing everything each
        time is too slow: stat what is hashed and the folders that hold it, and
        search for stray files as the full check does."""
        root = self.machine.root
        files = runplan.hashed_files(root, job)
        if self.locked:
            files |= {root / path for path in self.locked["protocol"]["files"]}
            files |= {root / path for path in self.locked["subject"]["repository_code"]}
        folders = {file.parent for file in files} | {root, root / "src"}
        if installed:
            files |= set(self.directory(job).rglob("*"))
        watch = self.watch or (lambda: None)
        return stamps.between(check, watch, sorted(files | folders))

    def _convert(self, job: Job, check: Callable[[], None]) -> Path:
        """Each step of the chain, once; returns the folder of the last."""
        source = runprepare.published(self.machine.root, job)
        folder = None
        for item in job.chain[1:]:
            folder = self._base(job) / "inputs" / item.id
            if item.id not in self._converted:
                folder.mkdir(parents=True)
                record, result = runprepare.convert(
                    self.machine, job, item, source, folder, check
                )
                self.preparation.append(record)
                self._converted[item.id] = result
            source = self._converted[item.id]
        return folder

    def source(self, job: Job, check: Callable[[], None]) -> runexec.Source:
        converted = self._convert(job, check) if runprepare.converts(job) else None
        return runprepare.source_of(self.machine.root, job, converted)

    def one(
        self, job: Job, name: str, before: dict[str, str]
    ) -> tuple[dict, tuple[parsed.Row, ...]]:
        work, broken, installed = self.work(job)
        # prepare, above, and conversion, below, may have touched what is run
        check = self.checker(job, before, installed)
        check()
        source = self.source(job, check)
        record_dir = self.results / "runs" / name
        record_dir.mkdir(parents=True)
        if broken:
            reason = f"prepare failed: {broken}"
            return {"status": "failed", "reason": reason, "rows": 0}, ()
        check()
        folder = self._base(job) / "runs" / name / "out"
        directory = self.directory(job)
        each = job.tool.invocation == "per-sample"
        after = self._between(job, check, installed) if each else check
        parser = runplan.parser_file(self.machine.root, job)
        done = runexec.repetition(
            self.machine,
            job,
            source,
            work,
            folder,
            after,
            directory,
            (parser, before.get(parser, "")),
        )
        if each:
            check()  # in full, before anything of the repetition is recorded
        self._unwritten(name, work, folder)
        if job.keep and done.rows:
            _write_calls(record_dir / "calls.tsv", done.rows)
        found = _measured(done) | _judged(job, done)
        if job.keep and done.rows:
            found["calls_sha256"] = hashing.sha256_file(record_dir / "calls.tsv")
        if directory:
            found["install"] = directory.name
            found["install_sha256"] = hashing.sha256_file(installed["path"])
        return found, done.rows
