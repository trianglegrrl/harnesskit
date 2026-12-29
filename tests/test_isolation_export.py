"""The export says, run by run, which kinds of command were cut from the
network, and never reads plain "isolated" when one was not."""

import json

import pytest
from test_isolation_everywhere import fake_isolation

from harnesskit import export

HAD = "isolated; prepare of subject had the network"


def preparing(network: bool, required: bool):
    """Give the subject a prepare, so that its runs' map differs from others'."""

    def lay(root):
        (root / "tools/fetch.py").write_text("print('fetched')\n", encoding="utf-8")
        bench = root / "harness/bench.toml"
        text = bench.read_text("utf-8")
        keys = 'prepare = ["python3", "tools/fetch.py"]\n'
        keys += "prepare_network = true\n" if network else ""
        listed = 'protocol_files = ["tools/fetch.py"]\n'
        for old, new in (
            ("[analysis.accuracy]\n", f"[analysis.accuracy]\n{listed}"),
            ('parser = "project_bench:parse"\n', f'parser = "project_bench:parse"\n{keys}'),
        ):  # fmt: skip
            text = text.replace(old, new, 1)
        if required:
            text = text.replace(
                "[project]\n", "[project]\nrequire_network_isolation = true\n"
            )
        bench.write_text(text, "utf-8")

    return lay


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def change(results, **fields):
    """The first run's record, altered: its map now differs from its twin's."""
    path = sorted(results.glob("runs/*/record.json"))[0]
    path.write_text(json.dumps(load(path) | fields), "utf-8")


@pytest.mark.parametrize("required", [False, True])
@pytest.mark.parametrize("network", [False, True])
def test_the_export_carries_each_run_s_isolation(
    benched, tmp_path, monkeypatch, network, required
):
    fake_isolation(tmp_path, monkeypatch)
    repo, results = benched(prepare=preparing(network, required))
    document = export.export(repo.root, "accuracy", results)
    line = HAD if network else "isolated"
    assert document["network"] == [line]
    assert load(results / "run.json")["network"] == line
    found = document["isolation"]
    assert sorted(found) == sorted(p.name for p in (results / "runs").iterdir())
    subject = {"run": True, "prepare": not network}
    assert found["001-subject-r1"] == {"isolated": subject, "prepare_network": network}
    other = {"run": True, "conversion": True}
    assert found["003-other-r1"] == {"isolated": other, "prepare_network": False}


@pytest.mark.parametrize("required", [False, True])
def test_broken_a_run_that_had_the_network_undeclared(
    benched, tmp_path, monkeypatch, required
):
    fake_isolation(tmp_path, monkeypatch)
    repo, results = benched(prepare=preparing(False, required))
    change(results, isolated={"run": True, "prepare": False})
    if required:
        with pytest.raises(export.ExportError, match="prepare had the network"):
            export.export(repo.root, "accuracy", results)
        return
    document = export.export(repo.root, "accuracy", results)
    assert document["network"] == [HAD]


def test_broken_a_run_with_no_isolation_map(benched, tmp_path, monkeypatch):
    fake_isolation(tmp_path, monkeypatch)
    repo, results = benched()
    change(results, isolated=None)
    with pytest.raises(export.ExportError, match="records no isolation"):
        export.export(repo.root, "accuracy", results)
