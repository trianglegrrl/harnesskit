"""An `{install}` is reused only by a run whose prepare would have had the same
network, so the export's map stays true of what filled it."""

import pytest
from test_isolation_everywhere import fake_isolation

from harnesskit import export, lock, measure, runner
from harnesskit.measure import PortableMeasurer

PARSER = 'parser = "project_bench:parse"\n'
PREPARE = 'prepare = ["python3", "tools/fetch.py", "{install}"]\n'
NETWORK = "prepare_network = true\n"
FETCH = "import pathlib, sys\npathlib.Path(sys.argv[1], 'fetched').write_text('x')\n"
OTHER = (
    'path = "tools/other.txt", sha256 = '
    '"2a9cc5243b9448512177efb2894dfb9c8ac2245d332b6fb658b8d4c085047b23"'
)
SUBJECT = (
    'path = "tools/model.txt", sha256 = '
    '"5d235ab95a278e4fa40a59342a6f45035789ab8e002b1adeba12d09c8ccd3339"'
)


@pytest.fixture(autouse=True)
def own_cache(tmp_path, monkeypatch):
    """Installs are kept in the user's cache: these are kept here instead."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def installing(keys: str = "", shared: bool = False):
    """The subject installs with a prepare, and isolation is required. With
    `shared`, the other tool has the same artefact and prepare, without keys."""

    def lay(root):
        (root / "tools/fetch.py").write_text(FETCH, encoding="utf-8")
        bench = root / "harness/bench.toml"
        text = bench.read_text("utf-8")
        text = text.replace(
            "[project]\n", "[project]\nrequire_network_isolation = true\n"
        )
        listed = 'protocol_files = ["tools/fetch.py"]\n'
        text = text.replace("[analysis.accuracy]\n", f"[analysis.accuracy]\n{listed}")
        subject, cut, other = text.partition('id = "other"\nstatus')
        subject = subject.replace(PARSER, PARSER + PREPARE + keys)
        if shared:
            other = other.replace(PARSER, PARSER + PREPARE).replace(OTHER, SUBJECT)
        bench.write_text(subject + cut + other, "utf-8")

    return lay


def prepares(log) -> int:
    """How many prepares were run behind the isolating prefix."""
    lines = log.read_text("utf-8").splitlines() if log.exists() else []
    return sum("tools/fetch.py" in line for line in lines)


def true_map(repo, results, run: str) -> dict:
    document = export.export(repo.root, "accuracy", results)
    return document["isolation"][run]["isolated"]


def again(repo, results):
    runner.run(repo.root, "accuracy", results, measurer=PortableMeasurer())
    return results


def test_broken_an_install_made_where_isolation_was_unavailable(
    benched, tmp_path, monkeypatch
):
    with monkeypatch.context() as without:
        found = ([], measure.NOT_ISOLATED)
        without.setattr(measure, "network_isolation", lambda: found)
        # required isolation refuses a scored run here, not a pilot
        repo, _ = benched(prepare=installing(), pilot=True)
    log = fake_isolation(tmp_path, monkeypatch)
    results = again(repo, tmp_path / "scored")
    assert prepares(log) == 1
    assert true_map(repo, results, "001-subject-r1")["prepare"] is True


def test_broken_an_install_made_with_prepare_network_then_without(
    benched, tmp_path, monkeypatch
):
    log = fake_isolation(tmp_path, monkeypatch)
    repo, _ = benched(prepare=installing(NETWORK))
    assert prepares(log) == 0
    bench = repo.root / "harness/bench.toml"
    bench.write_text(bench.read_text("utf-8").replace(NETWORK, ""), "utf-8")
    logged = repo.root / "METHOD_LOG.md"
    text = logged.read_text("utf-8")
    second = text[text.index("## 1.") :].replace("## 1.", "## 2.")
    logged.write_text(f"{text.rstrip()}\n\n{second}", "utf-8")
    repo.commit("cut the prepare too")
    lock.add(repo.root, "accuracy.2")
    repo.commit("second lock")
    repo.push()
    results = again(repo, tmp_path / "scored")
    assert prepares(log) == 1
    assert true_map(repo, results, "001-subject-r1")["prepare"] is True


def test_broken_two_tools_sharing_an_install_one_with_prepare_network(
    benched, tmp_path, monkeypatch
):
    log = fake_isolation(tmp_path, monkeypatch)
    repo, results = benched(prepare=installing(NETWORK, shared=True))
    assert prepares(log) == 1  # the other tool's own
    assert true_map(repo, results, "001-subject-r1")["prepare"] is False
    assert true_map(repo, results, "003-other-r1")["prepare"] is True


def test_an_install_is_reused_when_the_network_is_cut_alike(
    benched, tmp_path, monkeypatch
):
    log = fake_isolation(tmp_path, monkeypatch)
    repo, _ = benched(prepare=installing())
    results = again(repo, tmp_path / "scored")
    assert prepares(log) == 1
    assert true_map(repo, results, "001-subject-r1")["prepare"] is True
