"""Keys 0.1 reads and does nothing with: said, not refused."""

import shutil

from conftest import TESTS

from harnesskit import cli, hashing


def check(tmp_path, capsys, broken=None):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "run-project", root)
    if broken:
        shutil.copytree(TESTS / "broken" / broken, root, dirs_exist_ok=True)
    code = cli.main(["bench", "check", "--root", str(root)])
    return code, capsys.readouterr().out.splitlines()


def test_broken_each_key_without_effect_is_warned_of(tmp_path, capsys):
    code, lines = check(tmp_path, capsys, "keys-without-effect")
    said = "is recorded but has no effect in 0.1"
    assert [line for line in lines if said in line] == [
        f"warning: tool subject: 'runtime' {said}",
        f"warning: tool subject: 'ranked_output' {said}",
        f"warning: dataset cohort: 'depths' {said}",
        f"warning: dataset cohort: 'seeds' {said}",
    ]
    assert code == 0 and lines[-1] == "bench check: ok"


def test_nothing_is_said_of_keys_not_declared(tmp_path, capsys):
    code, lines = check(tmp_path, capsys)
    assert code == 0 and not [line for line in lines if "no effect" in line]


def test_a_converter_runtime_is_warned_of_too(tmp_path, capsys):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "run-project", root)
    bench = root / "harness/bench.toml"
    digest = bench.read_text("utf-8").split('path = "tools/model.txt", sha256 = "')[1]
    bench.write_text(
        bench.read_text("utf-8")
        + '\n[[converter]]\nid = "made"\nruntime = "java 17"\nterms = "MIT"\n'
        'settings_source = "docs"\nrun = ["python3", "tools/classifier.py"]\n'
        f'artefact = {{ path = "tools/model.txt", sha256 = "{digest[:64]}" }}\n'
        'resources = [{ id = "s", path = "tools/classifier.py", sha256 = "'
        f'{hashing.sha256_file(root / "tools/classifier.py")}" }}]\n',
        encoding="utf-8",
    )
    cli.main(["bench", "check", "--root", str(root)])
    out = capsys.readouterr().out
    assert "warning: converter made: 'runtime' is recorded but has no effect" in out
