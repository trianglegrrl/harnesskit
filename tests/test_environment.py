"""The child's environment is what the declarations say, and no more."""

import json
import os
import shutil
import sys

import pytest
from conftest import TESTS
from test_runner import (  # noqa: F401
    commit_lock_push,
    edit,
    fake,
    fresh,
    go,
    plain,
    use,
)

from harnesskit import cli, declare, environment, hashing, launch, measure, runner

REMOTE = 'remote = "origin"'
LOADING = "BASH_ENV ENV PYTHONPATH PYTHONSTARTUP PYTHONHOME PERL5OPT PERL5LIB"
LOADING += " RUBYOPT RUBYLIB NODE_OPTIONS NODE_PATH JAVA_TOOL_OPTIONS _JAVA_OPTIONS"
LOADING += " JDK_JAVA_OPTIONS R_PROFILE R_PROFILE_USER R_ENVIRON R_ENVIRON_USER"
LOADING += " LD_PRELOAD DYLD_INSERT_LIBRARIES LD_AUDIT PYTHONUSERBASE R_LIBS"
LOADING += " R_LIBS_USER R_LIBS_SITE CLASSPATH PERL5DB LUA_INIT LUA_INIT_5_4"
LOADING += " LD_BIND_NOW DYLD_FRAMEWORK_PATH"
RUN = 'run = ["python3", "tools/classifier.py", "{artefact}", "{input}", "{output}"]'


def overlay(root, name):
    shutil.copytree(TESTS / "broken" / name, root, dirs_exist_ok=True)
    return root


@pytest.fixture
def planted(plain, tmp_path, monkeypatch):
    root = overlay(plain(), "env-planted")
    marker = tmp_path / "planted-ran"
    for planted_ in (root / "planted.sh", root / "site/sitecustomize.py"):
        text = planted_.read_text(encoding="utf-8")
        planted_.write_text(text.replace("@MARKER@", str(marker)), encoding="utf-8")
    return root, marker


def test_broken_bash_env_of_the_caller_has_no_effect(planted, tmp_path, monkeypatch):
    root, marker = planted
    overlay(root, "env-bash-wrapper")
    edit(root, RUN, 'run = ["bash", "tools/run.sh", "{artefact}", "{input}", "{output}"]')
    edit(root, "python3 = []", "python3 = []\nbash = []")
    edit(root, 'wrapper = "tools/classifier.py"', 'wrapper = "tools/run.sh"')
    listed = 'inclusion_rule = "Runs offline."'
    edit(root, listed, listed + '\nprotocol_files = ["tools/classifier.py"]')
    # a real bash, which BASH_ENV would reach, found whatever PATH holds
    (tmp_path / "shell").mkdir()
    (tmp_path / "shell/bash").symlink_to("/bin/bash")
    monkeypatch.setenv("PATH", f"{tmp_path / 'shell'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("BASH_ENV", str(root / "planted.sh"))
    assert go(root, tmp_path).failed == 0
    assert not marker.exists()


def test_broken_pythonpath_of_the_caller_has_no_effect(planted, tmp_path, monkeypatch):
    root, marker = planted
    monkeypatch.setenv("PYTHONPATH", str(root / "site"))
    assert go(root, tmp_path).failed == 0
    assert not marker.exists()


class Seen(dict):
    """The child's environment; a failed assert must not print the values."""

    def __repr__(self):
        return f"Seen({sorted(self)})"


@pytest.fixture
def shown(plain, tmp_path, monkeypatch):
    root = plain()
    fake(root, "shows_env")
    log = tmp_path / "env.json"
    monkeypatch.setenv("HK_LOG", str(log))
    monkeypatch.setenv("JAVA_HOME", "/opt/jvm")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/lib")
    monkeypatch.setenv("SECRET_TOKEN", "s")

    def run(expect=0):
        assert declare.check(root) == []
        assert go(root, tmp_path).failed == expect
        return Seen(json.loads(log.read_text(encoding="utf-8")))

    return root, run


def recorded(tmp_path):
    meta = json.loads((tmp_path / "results/run.json").read_text(encoding="utf-8"))
    return meta["environment"]["main"]


def test_an_undeclared_variable_is_not_passed(shown, tmp_path):
    seen = shown[1]()
    assert not {"JAVA_HOME", "LD_LIBRARY_PATH", "SECRET_TOKEN"} & set(seen)
    assert "PATH" in seen and seen["PYTHONDONTWRITEBYTECODE"] == "1"
    record = recorded(tmp_path)
    assert "JAVA_HOME" not in record["names"] and "PATH" in record["names"]
    assert record["values"]["PATH"] == seen["PATH"]


@pytest.mark.parametrize("where", ["project", "tool"])
def test_a_declared_variable_is_passed_and_recorded(shown, tmp_path, where):
    root, run = shown
    if where == "project":
        edit(root, '"HK_REPO"]', '"HK_PLANT", "JAVA_HOME", "LD_LIBRARY_PATH"]')
    else:
        edit(root, "timeout_s = 30", 'timeout_s = 30\nenv_pass = ["JAVA_HOME", "LD_LIBRARY_PATH"]')
    seen = run()
    assert seen["JAVA_HOME"] == "/opt/jvm" and "SECRET_TOKEN" not in seen
    record = recorded(tmp_path)
    assert "JAVA_HOME" in record["names"]
    assert record["values"]["LD_LIBRARY_PATH"] == "/opt/lib"
    assert record["values"]["JAVA_HOME"] == "/opt/jvm"


def test_broken_env_table_is_not_a_key(plain):
    root = plain()
    edit(root, "timeout_s = 30", 'timeout_s = 30\nenv = { MODE = "a" }')
    found = declare.check(root)
    assert any("'env': set it in a hashed wrapper script" in p for p in found)


def declared_name(root, key, name):
    if key == "project":
        edit(root, '"HK_REPO"]', f'"HK_PLANT", "{name}"]')
    else:
        edit(root, "timeout_s = 30", f'timeout_s = 30\nenv_pass = ["{name}"]')
    return declare.check(root)


@pytest.mark.parametrize("name", LOADING.split())
@pytest.mark.parametrize("key", ["project", "tool"])
def test_broken_code_loading_name(plain, name, key):
    wanted = f"'{name}' can load code: put this in a hashed wrapper script"
    assert any(wanted in p for p in declared_name(plain(), key, name))


@pytest.mark.parametrize("name", ["PATH", "HOME", "TMPDIR"])
def test_broken_name_that_is_passed_already(plain, name):
    wanted = f"'{name}' is passed already: do not declare it"
    assert any(wanted in p for p in declared_name(plain(), "tool", name))


@pytest.mark.parametrize(
    "name", ["LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "JAVA_HOME", "CONDA_PREFIX"]
)
def test_a_library_path_or_a_home_may_be_declared_and_shows_its_value(
    plain, monkeypatch, name
):
    assert declared_name(plain(), "tool", name) == []
    monkeypatch.setenv(name, "/opt/shown")
    assert environment.record((name,))["values"][name] == "/opt/shown"


class Spy:
    def measure(self, argv, cwd, env, stdout, stderr, timeout_s):
        self.argv, self.env = argv, env


def test_values_never_reach_a_command_line(tmp_path, monkeypatch):
    monkeypatch.setenv("SECRET_TOKEN", "s3cr3t-value")
    spy = Spy()
    machine = launch.Machine(tmp_path, spy, (), "")
    env = {"HK_KEPT": "k3pt-value", "LC_CTYPE": "C"}
    launch.launch(machine, ["/bin/true"], tmp_path, tmp_path, tmp_path, 1, env)
    line = " ".join(spy.argv)
    assert "HK_KEPT" in spy.argv and "value" not in line
    assert spy.env["HK_KEPT"] == "k3pt-value" and "SECRET_TOKEN" in spy.env


def child_of(tmp_path, env):
    """What a program started by launch() with `env` finds."""
    out, err = tmp_path / "out", tmp_path / "err"
    machine = launch.Machine(tmp_path, measure.PortableMeasurer(), (), "")
    # env and not Python, which rewrites a C locale in what it then reports
    done = launch.launch(machine, ["/usr/bin/env"], tmp_path, out, err, 30, env)
    assert done.exit_status == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    return Seen(line.split("=", 1) for line in lines)


def test_the_child_gets_the_kept_names_as_given(tmp_path, monkeypatch):
    monkeypatch.setenv("SECRET_TOKEN", "s")
    seen = child_of(tmp_path, {"HK_KEPT": "a b=c", "LANG": "en_US.UTF-8"})
    assert seen["HK_KEPT"] == "a b=c" and "SECRET_TOKEN" not in seen
    assert not any(name.startswith("_HK_") for name in seen)


def test_the_shim_does_not_change_the_locale_it_is_given(tmp_path):
    seen = child_of(tmp_path, {"LANG": "en_US.UTF-8", "LC_CTYPE": "C"})
    assert seen["LC_CTYPE"] == "C"


def test_broken_program_that_cannot_be_started(tmp_path):
    out, err = tmp_path / "out", tmp_path / "err"
    machine = launch.Machine(tmp_path, measure.PortableMeasurer(), (), "")
    done = launch.launch(machine, ["/no/such"], tmp_path, out, err, 30, {})
    assert done.exit_status == 127
    assert "/no/such" in err.read_text(encoding="utf-8")


def test_version_cmd_and_prepare_get_the_same(shown, tmp_path):
    root, run = shown
    names = "import os\nprint(' '.join(sorted(os.environ)))\n"
    (root / "tools/names.py").write_text(names, encoding="utf-8")
    edit(root, 'version = "1.0"', 'version_cmd = ["python3", "tools/names.py"]')
    edit(root, "timeout_s = 30", 'timeout_s = 30\nprepare = ["python3", "tools/names.py"]')
    listed = 'inclusion_rule = "Runs offline."'
    edit(root, listed, listed + '\nprotocol_files = ["tools/names.py"]')
    edit(root, "public = true", "public = true\npilot_only = true")  # keeps logs
    run()
    version = json.loads((tmp_path / "results/runs/001-main-r1/record.json").read_text("utf-8"))
    for text in (version["tool_version"], (tmp_path / "results/work/tool-subject.log").read_text("utf-8")):
        assert "PATH" in text.split() and "SECRET_TOKEN" not in text.split()


def test_a_converter_gets_only_what_the_project_passes(benched, monkeypatch):
    monkeypatch.setenv("SECRET_TOKEN", "s")

    def lay(root):
        script = root / "tools/convert.py"
        before = hashing.sha256_file(script)
        check = "import os\nassert 'SECRET_TOKEN' not in os.environ\n"
        script.write_text(check + script.read_text(encoding="utf-8"), encoding="utf-8")
        edit(root, before, hashing.sha256_file(script))

    benched(prepare=lay)


def test_broken_env_pass_changed_after_the_lock(fresh, capsys):
    edit(fresh.root, "timeout_s = 30", 'timeout_s = 30\nenv_pass = ["HK_A"]')
    commit_lock_push(fresh)
    edit(fresh.root, '"HK_A"', '"HK_B"')
    code = cli.main(["lock", "verify", "speed", "--root", str(fresh.root)])
    assert code == 1 and "bench.toml" in capsys.readouterr().out
