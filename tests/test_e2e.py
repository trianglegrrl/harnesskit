"""Declare, log, lock, push, run, score, export, through `hk`; then each real
failure put in, and the stage that stops it."""

import json
import shutil

import pytest
from conftest import TESTS, Repo

from harnesskit import cli, measure_linux

LAB = dict(truth="lab", tree="pt", repetition=1)


class Project:
    def __init__(self, tmp_path, *overlays):
        self.tmp = tmp_path
        root = tmp_path / "project"
        shutil.copytree(TESTS / "ok" / "score-project", root)
        for name in overlays:
            assert (TESTS / "broken" / name).is_dir()
            shutil.copytree(TESTS / "broken" / name, root, dirs_exist_ok=True)
        self.repo = Repo(root, tmp_path / "remote.git")
        self.repo.commit("declare")

    def hk(self, *words) -> int:
        return cli.main([*words, "--root", str(self.repo.root)])

    def stages(self, push=True, out="out", extra=()):
        """(name, step) in order; a step returns hk's exit status."""
        results, exported = self.tmp / "results", self.tmp / out

        def commit_lock():
            self.repo.commit("lock")
            if push:
                self.repo.push()
            return 0

        yield "bench check", lambda: self.hk("bench", "check", "--imports")
        yield "log check", lambda: self.hk("log", "check")
        yield "lock add", lambda: self.hk("lock", "add", "accuracy")
        yield "commit", commit_lock
        where = ["--results", str(results)]
        yield "bench run", lambda: self.hk("bench", "run", "accuracy", *where)
        yield "bench score", lambda: self.hk("bench", "score", "accuracy", *where)
        export = ["bench", "export", "accuracy", *where, "--out", str(exported), *extra]
        yield "bench export", lambda: self.hk(*export)

    def stopped_at(self, **options) -> str | None:
        for name, step in self.stages(**options):
            if step() != 0:
                return name
        return None

    def exported(self, out="out") -> dict:
        return json.loads((self.tmp / out / "export.json").read_text(encoding="utf-8"))


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(measure_linux, "available", lambda: False)
    return lambda *overlays: Project(tmp_path, *overlays)


def pick(rows, **wanted):
    (found,) = [r for r in rows if all(r[k] == v for k, v in wanted.items())]
    return found


def test_from_declaration_to_export(make):
    project = make()
    assert project.stopped_at() is None
    document = project.exported()
    rows = document["main"]["accuracy"]
    # truth H1a H1 H2 J1 J H1a H2 J1; subject says H1 for S6 and H2 for S8
    subject = pick(rows, config="subject", **LAB)
    assert [subject[k] for k in ("exact", "shallower", "conflict")] == [6, 1, 1]
    assert subject["detail"] == 16 / 8
    # other says H2 H1a J H J1 J "" X9
    other = pick(rows, config="other", **LAB)
    assert [other[k] for k in ("conflict", "deeper", "no_call", "unplaceable")] == [4, 2, 1, 1]
    assert other["conflict_share"] == 0.5
    pairs = pick(rows, config="subject", truth="relatives", tree="pt", repetition=1)
    assert (pairs["n"], pairs["conflict"]) == (4, 2)
    verdicts = [c["verdict"] for c in document["criteria"]]
    assert verdicts[0].startswith("not shown worse (p = ")
    # criterion 2's detail guard: over the pairs both sides placed it is deeper
    # for the other tool. It read "not shown worse" while each side's mean was
    # taken over its own placed units, which was the defect.
    assert verdicts[1] == "not met"
    assert verdicts[2:] == [
        "cannot be evaluated: too few samples for this test",  # few pairs
        "not met",
        "met",
        "cannot be evaluated",
    ]
    assert document["excluded"] == [{"tool": "webonly", "reason": "web only"}]


@pytest.mark.parametrize(
    "overlay, stage, why",
    [
        ("e2e-placeholder", "bench check", "TODO: say why"),
        ("e2e-docker", "bench check", "launcher docker is not one hk knows"),  # F3
        ("e2e-batch-no-calls", "bench export", "003-other-r1 is flagged"),  # F2
        ("score-tolerant-parser", "bench score", "still parses"),
        ("score-root-mapping", "bench score", "conflict share 0.00"),
        ("export-approval-pending", "bench export", "approval-pending"),
    ],
)
def test_an_injected_failure_is_stopped(make, capsys, overlay, stage, why):
    project = make(overlay)
    assert project.stopped_at() == stage
    said = capsys.readouterr()
    assert why in said.out + said.err
    assert not (project.tmp / "out").exists()


def test_a_secondary_run_cannot_be_the_headline(make, capsys):  # F1
    project = make()
    assert project.stopped_at(extra=["--main", "subject-2threads"]) == "bench export"
    assert "secondary configuration" in capsys.readouterr().err


def test_a_lock_that_was_not_pushed_runs_nothing(make, capsys):  # F4
    project = make()
    assert project.stopped_at(push=False) == "bench run"
    assert "run git fetch origin" in capsys.readouterr().err
    assert not (project.tmp / "results").exists()


def test_a_fix_to_the_subject_makes_results_stale_but_not_the_protocol(make, capsys):  # F5
    project = make()
    assert project.stopped_at() is None
    first = project.exported()
    project.repo.overlay("export-stale-subject")
    project.repo.commit("fix the subject")
    assert project.hk("lock", "add", "accuracy", "--subject") == 0
    project.repo.commit("subject lock")
    project.repo.push()
    steps = dict(project.stages(out="again"))
    assert steps["bench export"]() == 2
    assert "earlier subject" in capsys.readouterr().err
    fresh = str(project.tmp / "results-2")
    assert project.hk("bench", "run", "accuracy", "--results", fresh) == 0
    out = str(project.tmp / "new")
    assert project.hk("bench", "export", "accuracy", "--results", fresh, "--out", out) == 0
    second = project.exported("new")
    assert second["protocol_hash"] == first["protocol_hash"]
    assert second["subject_hash"] != first["subject_hash"]
    # F8: the calls that moved are listed
    old, new = (project.tmp / n / "runs/001-subject-r1/calls.tsv" for n in ("results", "results-2"))
    capsys.readouterr()
    assert cli.main(["calls", "diff", str(old), str(new), "--key", "sample"]) == 1
    assert "8 calls, 1 differ" in capsys.readouterr().out


def test_labels_made_by_a_tool_are_concordance_not_accuracy(make):  # F6
    project = make("e2e-tool-made")
    assert project.stopped_at() is None
    truths = {t["id"]: t["reported_as"] for t in project.exported()["truths"]}
    assert truths["lab"] == "concordance"
