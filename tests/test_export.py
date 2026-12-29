"""The export (SPEC section 6); the fixture's numbers are in test_score.py."""

import json
import shutil

import pytest
from conftest import TESTS

from harnesskit import identity, cli, export, lock

BROKEN = TESTS / "broken"


@pytest.fixture
def made(benched):
    repo, results = benched()
    return repo, results, export.export(repo.root, "accuracy", results)


def pick(rows, **wanted):
    (found,) = [r for r in rows if all(r[k] == v for k, v in wanted.items())]
    return found


def refused(repo, results, why):
    with pytest.raises(export.ExportError, match=why):
        export.export(repo.root, "accuracy", results)


def test_broken_secondary_run_is_kept_out_of_the_main_table(made):
    _, _, document = made
    main = document["main"]
    assert {r["config"] for r in main["accuracy"]} == {"subject", "other"}
    assert {r["config"] for r in main["performance"]} == {"subject", "other"}
    assert {r["config"] for r in document["secondary"]["accuracy"]} == {"subject-2threads"}
    wanted = (BROKEN / "export-secondary-in-main/config.txt").read_text(encoding="utf-8")
    with pytest.raises(export.ExportError, match="secondary configuration"):
        export.main_rows(document, wanted.strip())
    with pytest.raises(export.ExportError, match="not in the export"):
        export.main_rows(document, "nobody")
    assert export.main_rows(document, "other")["performance"][0]["tool"] == "other"


def test_counts_and_intervals(made):
    _, _, document = made
    row = pick(document["main"]["accuracy"], config="subject", truth="lab", tree="pt", repetition=1)
    assert (row["n"], row["exact"], row["shallower"], row["conflict"]) == (8, 6, 1, 1)
    assert row["conflict_share"] == 0.125
    low, high = row["conflict_low"], row["conflict_high"]
    z = 1.959963984540054
    for bound in (low, high):  # roots of Wilson's score equation
        assert (0.125 - bound) ** 2 == pytest.approx(z**2 * bound * (1 - bound) / 8)


def test_criteria_and_their_numbers(made):
    _, _, document = made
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
    first = pick(document["criteria"][0]["comparisons"], tree="pt", repetition=1)
    assert (first["a_value"], first["b_value"]) == (1, 4)
    assert (first["a_only"], first["b_only"]) == (1, 4)
    assert first["p"] == 2 * (1 + 5) / 2**5
    exact = pick(document["criteria"][1]["comparisons"], tree="pt", repetition=1, measure="exact")
    assert exact["p"] == 2 / 2**6
    detail = pick(document["criteria"][1]["comparisons"], tree="pt", repetition=1, measure="detail", truth="lab")
    assert (detail["a_value"], detail["b_value"]) == (2.0, pytest.approx(10 / 6))
    guard = pick(document["criteria"][1]["comparisons"], tree="alt", repetition=1, measure="detail", truth="relatives")
    assert (guard["a_value"], guard["b_value"], guard["n"], guard["met"]) == (2.0, 2.25, 2, False)
    pairs = pick(document["criteria"][3]["comparisons"], tree="pt", repetition=1)
    assert (pairs["a_value"], pairs["b_value"], pairs["met"]) == (2, 1, False)
    assert "not publishable" in document["criteria"][5]["comparisons"][0]["reason"]


def test_memory_without_a_control_group_is_left_out(made):
    _, _, document = made
    for row in document["main"]["performance"]:
        assert row["peak_mb"] is None and row["wall_s"] > 0
    assert any("peak_mb" in note for note in document["not_published"])


def test_a_converted_input_has_both_totals(made):
    _, _, document = made
    rows = document["main"]["performance"]
    converted = pick(rows, config="other")
    assert converted["conversion_wall_s"] > 0
    total = converted["wall_s"] + converted["conversion_wall_s"]
    assert converted["whole_route_wall_s"] == pytest.approx(total)
    assert pick(rows, config="subject")["whole_route_wall_s"] is None


def test_what_else_it_carries(made):
    repo, _, document = made
    assert document["excluded"] == [{"tool": "webonly", "reason": "web only"}]
    tree = pick(document["trees"], tree="alt")
    assert tree["adapted_from"] == "pt" and "moved under H1" in tree["differences"]
    name, record, commit = lock.current(repo.root, "accuracy")
    assert document["lock_commit"] == commit
    assert document["protocol_hash"] == record["protocol"]["hash"]
    assert document["subject_hash"] == record["subject"]["hash"]


def test_cli_writes_the_tables_once(benched, tmp_path, capsys):
    repo, results = benched()
    args = ["bench", "export", "accuracy", "--root", str(repo.root), "--results", str(results)]
    wanted = (BROKEN / "export-secondary-in-main/config.txt").read_text("utf-8").strip()
    assert cli.main([*args, "--out", str(tmp_path / "no"), "--main", wanted]) == 2
    assert not (tmp_path / "no").exists()
    assert cli.main([*args, "--out", str(tmp_path / "out")]) == 0
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert names == [
        "accuracy.tsv", "cannot-read.tsv", "criteria.tsv", "excluded.tsv", "export.json",
        "performance.tsv", "secondary-accuracy.tsv", "secondary-performance.tsv", "trees.tsv",
    ]
    table = (tmp_path / "out/accuracy.tsv").read_text(encoding="utf-8")
    assert "subject-2threads" not in table
    assert json.loads((tmp_path / "out/export.json").read_text("utf-8"))["analysis"] == "accuracy"
    assert cli.main([*args, "--out", str(tmp_path / "out")]) == 2
    assert "never overwritten" in capsys.readouterr().err


def test_broken_mixed_protocol_hashes(benched):
    repo, results = benched()
    change = json.loads((BROKEN / "export-mixed-protocol/record.json").read_text("utf-8"))
    record = results / "runs/001-subject-r1/record.json"
    record.write_text(json.dumps(json.loads(record.read_text("utf-8")) | change), "utf-8")
    refused(repo, results, "mix protocol hashes")


def test_broken_stale_subject(benched):
    repo, results = benched()
    repo.overlay("export-stale-subject")
    repo.commit("fix the tool")
    lock.add(repo.root, "accuracy", subject_only=True)
    repo.commit("subject lock")
    refused(repo, results, "stale: .* earlier subject")


def test_broken_subject_changed_and_not_locked(benched):
    repo, results = benched()
    repo.overlay("export-stale-subject")
    refused(repo, results, "stale: the subject differs")


def test_broken_flagged_run_without_a_log_entry(benched):
    repo, results = benched("export-flagged")
    refused(
        repo,
        results,
        "flagged .* no METHOD_LOG.md entry for accuracy explains it: add one with "
        rf"'\*\*Explains:\*\* {results.name}/003-other-r1'",
    )


def test_broken_a_run_named_in_prose_is_not_explained(benched):
    """Only the Explains field is read."""
    repo, results = benched("export-flagged", "export-flagged-unrelated-entry")
    refused(repo, results, "flagged .* no METHOD_LOG.md entry for accuracy explains")


def test_broken_approval_pending_tree(benched):
    repo, results = benched("export-approval-pending")
    refused(repo, results, "tree alt, whose terms are approval-pending")


def test_failed_missing_undeclared_and_pilot_runs_are_refused(benched):
    repo, results = benched()
    record = results / "runs/001-subject-r1/record.json"
    good = record.read_text(encoding="utf-8")
    for change, why in [
        ({"status": "failed", "reason": "boom"}, "failed"),
        ({"config": "ghost"}, "undeclared run"),
        ({"repetition": 3}, "repetitions are missing"),
        ({"pilot": True}, "pilot"),
    ]:
        record.write_text(json.dumps(json.loads(good) | change), "utf-8")
        refused(repo, results, why)
    record.write_text(good, "utf-8")
    shutil.rmtree(results / "runs/001-subject-r1")
    refused(repo, results, "missing")


def test_a_margin_says_which_side_it_is_relative_to(benched):
    repo, results = benched()
    document = export.export(repo.root, "accuracy", results)
    (rule,) = [c for c in document["criteria"] if c["rule"] == "within-margin"]
    (found,) = rule["comparisons"]
    assert (found["margin"], found["margin_relative_to"]) == (1000, "subject-2threads")


def read(results, rel):
    return json.loads((results / rel).read_text(encoding="utf-8"))


def test_which_harnesskit_and_which_launchers_are_recorded(benched):
    repo, results = benched()
    made = read(results, "run.json")
    assert made["harnesskit"] == identity.of_this_package()
    assert set(made["harnesskit"]) == {"version", "source_sha256"}
    document = export.export(repo.root, "accuracy", results)
    assert document["harnesskit"] == made["harnesskit"]
    assert document["launchers"] == made["launchers"]
    assert set(document["launchers"]["python3"]) == {"path", "sha256"}


@pytest.mark.parametrize("change", ["other", None])
def test_broken_runs_of_two_harnesskits_are_not_combined(benched, change):
    repo, results = benched()
    path = results / "runs/001-subject-r1/record.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    if change:
        record["harnesskit"]["source_sha256"] = change
    else:
        del record["harnesskit"]
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(export.ExportError, match="different harnesskit"):
        export.export(repo.root, "accuracy", results)


def test_the_source_digest_follows_the_source(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "sub/b.py").write_text("B = 1\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    first = identity.source_digest(tmp_path)
    (tmp_path / "notes.txt").write_text("y", encoding="utf-8")
    assert identity.source_digest(tmp_path) == first
    (tmp_path / "sub/b.py").write_text("B = 2\n", encoding="utf-8")
    assert identity.source_digest(tmp_path) != first


def test_broken_a_log_entry_after_the_lock_adds_no_truth(benched):
    repo, results = benched("late-log-entry-declared")
    before = export.export(repo.root, "accuracy", results)
    repo.overlay("late-log-entry")
    after = export.export(repo.root, "accuracy", results)
    assert after["truths"] == before["truths"]
    assert after["main"] == before["main"]
    assert after["criteria"] == before["criteria"]
    rows = after["main"]["accuracy"] + after["secondary"]["accuracy"]
    assert {r["truth"] for r in rows} == {"lab", "relatives"}


def test_broken_a_run_tool_with_no_config_is_listed_as_not_run(benched, tmp_path, capsys):
    repo, results = benched("export-tool-not-run")
    args = ["bench", "export", "accuracy", "--root", str(repo.root), "--results", str(results)]
    assert cli.main([*args, "--out", str(tmp_path / "out")]) == 0
    document = json.loads((tmp_path / "out/export.json").read_text("utf-8"))
    assert document["not_run"] == ["rival"]
    lines = (tmp_path / "out/excluded.tsv").read_text("utf-8").splitlines()
    assert "rival\tnot run: no config in this analysis" in lines
    printed = capsys.readouterr().out.splitlines()
    assert "not run: rival (declared run, no config in accuracy)" in printed
    last = max(i for i, line in enumerate(printed) if line.startswith("criterion "))
    assert printed.index("not run: rival (declared run, no config in accuracy)") > last


def test_every_declared_run_tool_with_a_config_is_not_listed(made):
    _, _, document = made
    assert document["not_run"] == []


def test_it_says_what_each_truth_shares_and_who_made_it(benched):
    """A reader needs these to judge a truth set, and the rule for inclusion."""
    repo, results = benched()
    document = export.export(repo.root, "accuracy", results)
    assert document["inclusion_rule"] == "Runs offline."
    truths = {t["id"]: t for t in document["truths"]}
    empty = {"reference_data": [], "conventions": [], "code": [], "people": []}
    assert truths["lab"]["shares"] == empty | {"reference_data": ["ref-1"]}
    assert truths["lab"]["shares_reason"] == ""
    assert truths["relatives"]["shares"] == empty
    assert truths["relatives"]["shares_reason"] == "The pairing reads no tool."
    for truth in truths.values():
        assert truth["labels_made_by"], truth["id"]
