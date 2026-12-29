"""What is validated is what is executed; and ids nobody declared stay unseen."""

import dataclasses
import os
import random
import shutil
from pathlib import Path

import pytest
from test_runner import (  # noqa: F401
    commit_lock_push,
    edit,
    fresh,
    go,
    per_sample,
    plain,
    ran,
    use,
)

from harnesskit import cli, commands, declare, install, launch, lock, lockcompare, pipeline
from harnesskit import runner, runplan, templates, tokens

TESTS = Path(__file__).parent


def laid(plain, broken):
    root = plain()
    shutil.copytree(TESTS / "broken" / broken, root, dirs_exist_ok=True)
    return root


@pytest.mark.parametrize(
    "broken, why",
    [
        ("launcher-java-cp", "launcher java may not be given '-cp'"),
        ("launcher-python-m", "launcher python3 may not be given '-m'"),
        ("run-listed-option-then-unhashed", "'scorer2.py' after launcher python3"),
        ("value-template-traversal", "value 'x' contains template syntax"),
        ("value-template-nested", "value 'x' contains template syntax"),
        ("argv-python-w-takes-the-file", "launcher python3, neither an option"),
        ("argv-python-x-takes-the-file", "launcher python3, neither an option"),
        ("argv-bash-rcfile", "'--rcfile' after launcher bash"),
        ("argv-threads-as-program", "a first token '{threads}'"),
        ("argv-template-inside-a-path", "inside a path"),
        ("argv-separator-climbs-from-artefact-dir", "'..'"),
        ("argv-doubled-slash", "write the path in its plain form"),
        ("argv-dot-before-the-root", "write the path in its plain form"),
        ("argv-separator-climbs-from-resource", "'..'"),
        ("argv-java-main-without-jar", "launcher java needs -jar"),
        ("argv-value-climbs-out-of-work", "'..' after '{work}'"),
        ("argv-list-climbs-after-kit", "a list separator after '{work}'"),
        ("argv-list-hides-jar-after-kit", "a list separator after '{install}'"),
    ],
)
def test_broken_declaration_runs_nothing(plain, tmp_path, broken, why):
    root = laid(plain, broken)
    touch = "import os, pathlib\npathlib.Path(os.environ['HK_MARKER']).touch()\n"
    (root / "scorer2.py").write_text(touch, encoding="utf-8")
    assert any(why in p for p in declare.check(root))
    with pytest.raises(runner.RunError, match="bench check"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def declaring(root, name, option):
    text = (root / "harness/bench.toml").read_text(encoding="utf-8")
    old = {"python3": "python3 = []\n", "java": 'java = ["-jar"]\n'}.get(name, "")
    text = text.replace(old, "") if old else text
    line = f'[project.launchers]\n"{name}" = ["{option}"]\n'
    text = text.replace("[project.launchers]\n", line)
    (root / "harness/bench.toml").write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    "name, option",
    [
        ("sh", "-c"), ("sh", "-xc"), ("sh", "-eu"), ("sh", "-o"), ("bash", "-s"),
        ("bash", "--rcfile"), ("zsh", "-"), ("perl", "-w"), ("perl", "-I"),
        ("ruby", "-rjson"), ("node", "--no-warnings"), ("php", "-n"),
        ("python3", "-c"), ("python3", "-m"), ("python3", "-W"), ("python3", "-X"),
        ("python3", "-Im"), ("python3", "-I/tmp"), ("python3.11", "-Q"),
        ("java", "-cp"), ("java", "-javaagent:x.jar"), ("java", "-Dfile=x"),
        ("java", "-Xmx"), ("java", "-Xmx4gb"), ("java", "-XX:OnError=ls"),
        ("java", "-XX:Flags=/x"), ("java", "-Xbootclasspath/a:x"), ("Rscript", "-e"),
    ],
)  # fmt: skip
def test_broken_launcher_option(plain, name, option):
    root = plain()
    declaring(root, name, option)
    (found,) = [p for p in declare.check(root) if "may not be given" in p]
    assert f"launcher {name} may not be given '{option}'" in found
    assert "use a hashed wrapper script" in found


@pytest.mark.parametrize("name", ["env", "python", "dotnet", "docker", "make"])
def test_broken_unknown_launcher(plain, name):
    root = plain()
    edit(root, "[project.launchers]\n", f"[project.launchers]\n{name} = []\n")
    wanted = f"launcher {name} is not one hk knows: use a hashed wrapper script"
    assert any(wanted in p for p in declare.check(root))


@pytest.mark.parametrize(
    "name, option",
    [
        ("python3", "-I"), ("python3", "-E"), ("python3", "-s"), ("python3", "-S"),
        ("python3", "-u"), ("python3", "-B"), ("python3", "-O"), ("python3", "-OO"),
        ("python3.11", "-I"), ("pypy3", "-I"), ("java", "-jar"), ("java", "-Xmx4g"),
        ("java", "-Xms512M"), ("java", "-Xss1m"), ("java", "-XX:+UseSerialGC"),
        ("java", "-XX:-UseSerialGC"), ("java", "-XX:ActiveProcessorCount=4"),
        ("Rscript", "--vanilla"), ("Rscript", "--no-init-file"), ("bash", "--norc"),
        ("bash", "--noprofile"), ("sh", "-e"), ("zsh", "-u"),
    ],
)  # fmt: skip
def test_launcher_options_from_the_table(plain, name, option):
    root = plain()
    declaring(root, name, option)
    assert declare.check(root) == []


PIECES = [
    "-I", "-jar", "-x", "-c", "-W", "--name=1", "--name=scripts/x.py",
    "--name={work}/a", "--name=link-out", "-Iscripts/x.py", "4", "0.1", "name",
    "scripts/x.py", "x.py", "gone.py", "data.txt", "scripts", "link-in", "link-out",
    "../up", "a:scripts/x.py", "@data.txt", "file:///etc/hosts",
    "https://example.org/a", "{input}", "{output}.tsv", "{work}/sub", "{install}/bin",
    "{threads}", "{cpus}", "{artefact}", "{artefact_dir}", "{artefact_dir}/data.txt",
    "{tree}", "{resource:s}", "{nope}", "{x}", "{launcher}", "--{x}=scripts/x.py",
    "pre{input}", "scripts/{x}.py", "-o{output}", "{work}/../x", "",
    "{work}/{up}", "{install}/{up}", "{install}/{deep}", "{work}{up}", "{work}{x}",
    "--name={output}/{up}", "{artefact_dir}/{up}", "scripts/{up}", "{up}", "{out}",
    "chain-out", "scripts/deep-out", "{work}/a:../../x", "{work}/a;b", "{work}/{list}",
    "{install}/lib.jar:other/unhashed.jar", "{output}.x,scripts/x.py", "{input}:{up}",
    "--name={work}/a:b", "{resource:s}:scripts/x.py", "{artefact}:/etc/hosts",
    "{artefact_dir}/gone:{artefact}", "{tree};{up}", "{artefact_dir}/a:/../x",
    "{resource:s}:/../x", "{artefact}:/../../x", "{tree};/..", "{artefact_dir}/../x",
    "{artefact_dir},x/..", "/{artefact_dir}/a:b", "/.{artefact_dir}/a:b",
    "{artefact_dir}//x.py", "{artefact_dir}/./x.py", "{artefact_dir}/x.py/.",
    "{artefact_dir}/x.py/", "./scripts/x.py", "scripts//x.py", "scripts/./x.py",
    "{alias}/scripts/x.py", "{alias}/a:b", "--name={alias}/data.txt", "{alias}",
    "{work}//a", "{work}/./a", "{work}/a/.", "/etc//hosts", "/{tree}", "{artefact_dir}/a",
]  # fmt: skip


@pytest.fixture
def tree(tmp_path):
    top = tmp_path / "top"
    (top / "scripts").mkdir(parents=True)
    for rel in ("scripts/x.py", "data.txt", "4", "Main"):
        (top / rel).write_text("", encoding="utf-8")
    (tmp_path / "outside.py").write_text("", encoding="utf-8")
    (top / "link-in").symlink_to(top / "scripts/x.py")
    (top / "link-out").symlink_to(tmp_path / "outside.py")
    (top / "chain-out").symlink_to(top / "link-out")
    (top / "scripts/deep-out").symlink_to(tmp_path / "outside.py")
    (tmp_path / "alias").symlink_to(top)
    return top.resolve()


def values_at(root, kit):
    """The values of one job, with the kit's own places under `kit`."""
    found = {name: f"{kit}/{name}" for name in ("input", "output", "work", "install")}
    found |= {"artefact": root / "scripts/x.py", "artefact_dir": root / "scripts"}
    found |= {"tree": root / "data.txt", "resource:s": root / "link-in"}
    found |= {"up": "../x", "deep": "a/../../x", "out": "link-out", "list": "a:../b"}
    found["alias"] = root.parent / "alias"
    return found | {"threads": 4, "cpus": 2, "x": "x", "launcher": "python3"}


def stays_where_it_says(tree, raw, token, values):
    """A kit place is not left, and no accepted path leads out through a link."""
    value = token.partition("=")[2] if "=" in raw else token
    for name in ("input", "output", "work", "install"):
        if raw.partition("=")[2 if "=" in raw else 0].startswith(f"{{{name}}}"):
            base = str(values[name])
            if set(":;,") & set(value[len(base) :]):
                return False
            made = os.path.normpath(value)
            inside = made == base or made.startswith(f"{base}/")
            return inside or (name in ("input", "output") and made.startswith(base))
    listed = set(":;,") & set(value) and "://" not in value
    if listed and value.startswith(f"{tree}/"):
        return False  # no separator in a path that begins in the repository
    if value.startswith("/") and ".." in value.split("/"):
        return False  # no climb in an absolute path
    path = tree / value
    return not path.is_symlink() or path.resolve().is_relative_to(tree)


def canonical(tree, raw, token):
    """A path that was accepted is written the one way there is to write it."""
    value = token.partition("=")[2] if "=" in raw else token
    if not value.startswith("/") or "://" in value:
        return True
    if value != os.path.normpath(value) or value.startswith("//"):
        return False
    if any(f"{{{n}}}" in raw for n in ("input", "output", "work", "install")):
        return True
    real = os.path.realpath(value)
    ours = real == str(tree) or real.startswith(f"{tree}/")
    return not ours or real == value


def expected(root, raw, values):
    """What must run for one declared token, worked out apart from the kit."""
    token = templates.PATTERN.sub(lambda m: str(values[m[1]]), raw)
    if any(f"{{{name}}}" in raw for name in ("input", "output", "work", "install")):
        return token
    name, target = tokens.split_option(root, token)
    absolute_ = Path(target).is_absolute()
    if not absolute_ and target and (root / target).exists():
        if tokens.classify(root, token).path:
            return f"{name}{root / target}"
    return token


def lookup(name):
    """Stands for PATH: what is installed here must not matter."""
    return f"/stand-in/bin/{name}"


def test_what_is_accepted_is_what_runs_and_the_rest_is_refused(tree, monkeypatch):
    monkeypatch.setattr(commands, "launcher", lookup)
    hashed = frozenset({"scripts/x.py", "link-in", "Main"})
    rules = pipeline.Rules({"python3": ("-I",), "java": ("-jar",)}, hashed)
    values = values_at(tree, "/v")
    checking = values_at(tree, "/not-yet")
    made = random.Random(20261228)
    accepted = 0
    absolute = [str(tree / "data.txt"), "/etc/hosts", str(tree / "link-out")]
    heads = [["python3"], ["python3", "-I"], ["java", "-jar"], [], ["sh"]]
    heads += [["{launcher}"], ["{threads}"], ["python3", "-W"], ["java"]]
    for _ in range(30000):
        head = made.choice(heads)
        program = made.choice(["scripts/x.py", "link-in", "{artefact}", "Main", *PIECES])
        rest = made.choices(PIECES + absolute, k=made.randrange(3))
        argv = [*head, program, *rest]
        built = pipeline.build(tree, argv, values, rules, lookup)
        if built.problems:
            with pytest.raises(runner.RunError):
                launch.argv_for(tree, argv, values, rules)
            continue
        accepted += 1
        ran_ = launch.argv_for(tree, argv, values, rules)
        assert ran_ == list(built.argv), argv
        wanted = [expected(tree, t, values) for t in argv]
        argv_name, launched = wanted[0], wanted[0] in rules.launchers
        if launched:
            wanted[0] = lookup(wanted[0])
        assert ran_ == wanted, argv
        # checked with other places for the kit, it is the same command
        early = pipeline.build(tree, argv, checking, rules, lookup)
        assert early.problems == (), argv
        assert [a.replace("/not-yet/", "/v/") for a in early.argv] == ran_, argv
        at = 0
        if launched:
            at = 1
            while ran_[at] in rules.launchers[argv_name]:
                at += 1
        program_ = ran_[at]
        if launched and argv_name == "java":  # else it is a class name
            assert ran_[at - 1] == "-jar" or program_.endswith(".java"), argv
        assert program_.startswith("/v/install/") or (
            Path(program_).resolve() in (tree / "scripts/x.py", tree / "Main")
        ), argv
        for raw, token in zip(argv[launched:], ran_[launched:]):
            assert stays_where_it_says(tree, raw, token, values), argv
            assert canonical(tree, raw, token), argv
            if "{" not in raw and (tree / raw).is_symlink():
                assert (tree / raw).resolve().is_relative_to(tree), argv
            if not raw.startswith(("{input", "{output", "{work", "{install")):
                assert not tokens.classify(tree, token).problem, argv
    assert accepted > 300


@pytest.mark.parametrize("invocation", ["batch", "per-sample"])
def test_broken_tool_that_names_a_sample_nobody_declared(
    fresh, tmp_path, capfd, invocation
):
    use(fresh.root, "run-undeclared-ids")
    if invocation == "per-sample":
        per_sample(fresh.root)
    commit_lock_push(fresh)
    args = ["bench", "run", "speed", "--root", str(fresh.root), "--results"]
    assert cli.main([*args, str(tmp_path / "results")]) == 1
    printed = capfd.readouterr()
    assert "1 unknown id(s)" in printed.out
    everything = printed.out + printed.err
    for path in (tmp_path / "results").rglob("*"):
        everything += path.name
        if path.is_file():
            everything += path.read_text(encoding="utf-8", errors="replace")
    assert "ALIEN-9001" not in everything


def test_an_id_in_a_parsers_exception_is_not_kept(plain, tmp_path):
    root = plain()
    edit(root, "files = sorted", "raise KeyError('ALIEN-9001')\n    files = sorted", "project_bench.py")
    summary = go(root, tmp_path)
    assert summary.records[0]["reason"] == "parser raised KeyError"


def test_a_sample_with_no_output_is_a_failed_sample(plain, tmp_path):
    root = plain()
    edit(root, "timeout_s = 30", 'timeout_s = 30\ninvocation = "per-sample"')
    edit(root, 'manifest = "data/cohort.sha256"\n\n[[config]]', 'manifest = "data/per.sha256"\nsample_files = "data/files.tsv"\n\n[[config]]')
    edit(root, "public = true", "public = true\npilot_only = true")
    edit(root, "pathlib.Path(out[0]).write_text", "if samples != ['S2']:\n    pathlib.Path(out[0]).write_text", "tools/classifier.py")
    record = go(root, tmp_path).records[0]
    assert (record["failed_samples"], record["no_calls"], record["rows"]) == (1, 0, 3)


def loaded_job(root):
    loaded = declare.load(root)
    assert loaded.problems == ()
    (job,) = runplan.select(root, loaded, "speed", True)
    return job


def test_a_file_named_through_a_resource_is_part_of_the_install_key(plain):
    root = plain("key-resource-setup")
    job = loaded_job(root)
    assert "tools/lib/setup.py" in runplan._scripts(root, job)
    before = install.key(root, job, False)
    (root / "tools/lib/setup.py").write_text("changed", encoding="utf-8")
    assert install.key(root, job, False) != before


@pytest.mark.parametrize(
    "command",
    [
        ("python3", "{artefact_dir}/helper.py"),
        ("python3", "{resource:x}/../helper.py"),
    ],
)
def test_broken_version_cmd_file_named_by_template_is_not_locked(plain, command):
    root = plain("key-resource-setup")
    (root / "tools/helper.py").write_text("", encoding="utf-8")
    subject = loaded_job(root).tool
    subject = dataclasses.replace(subject, version_cmd=command)
    with pytest.raises(lock.LockError, match="version_cmd not run"):
        lockcompare._paths_are_locked(root, subject, {})


@pytest.mark.parametrize("token", ["{tree}", "{resource:nope}/a.py", "{cpus}"])
def test_broken_template_with_no_value_names_no_file_quietly(plain, token):
    root = plain()
    with pytest.raises(pipeline.UnresolvedError, match="no value for"):
        pipeline.paths(root, ("python3", token), {})


def test_a_directory_named_in_prepare_is_part_of_the_install_key(plain):
    root = plain("key-resource-directory")
    job = loaded_job(root)
    before = install.key(root, job, False)
    (root / "tools/lib/a.py").write_text("changed", encoding="utf-8")
    assert install.key(root, job, False) != before


def test_broken_install_key_for_a_directory_nothing_declares(plain):
    root = plain()
    shutil.copytree(TESTS / "broken/key-undeclared-directory", root, dirs_exist_ok=True)
    loaded = declare.load(root)
    (job,) = runplan.select(root, loaded, "speed", True)
    with pytest.raises(install.InstallError, match="tools/loose.*declared digest"):
        install.key(root, job, False)


@pytest.mark.parametrize(
    "token",
    ["{resource:s}:scripts/gone.py", "{artefact}:/etc/hosts", "{tree};scripts/x.py"],
)
def test_broken_list_that_begins_with_a_declared_path(tree, token):
    values = values_at(tree, "/v")
    built = pipeline.build(tree, ("scripts/x.py", token), values, pipeline.Rules({}, frozenset({"scripts/x.py"})))
    assert any("a list of paths" in p for p in built.problems)


@pytest.mark.parametrize(
    "token",
    ["{tree}:", "{artefact_dir}/a,b", "scripts/x.py:", "{artefact}/./../x"],
)
def test_broken_token_judged_as_it_is_written(tree, token):
    (tree / "scripts/x.py:").write_text("", encoding="utf-8")
    rules = pipeline.Rules({}, frozenset({"scripts/x.py", "scripts/x.py:"}))
    built = pipeline.build(tree, ("scripts/x.py", token), values_at(tree, "/v"), rules)
    assert built.problems
