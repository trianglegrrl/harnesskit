"""What a command token refers to; anything unclear is refused."""

import pytest

from harnesskit import pipeline, tokens


@pytest.fixture
def root(tmp_path):
    top = tmp_path / "repo"
    (top / "scripts").mkdir(parents=True)
    (top / "scripts/x.py").write_text("", encoding="utf-8")
    (top / "lib").mkdir()
    (top / "lib/run.sh").write_text("", encoding="utf-8")
    (top / "tool.jar").write_text("", encoding="utf-8")
    (tmp_path / "outside.py").write_text("", encoding="utf-8")
    (top / "scripts/out.py").symlink_to(tmp_path / "outside.py")
    (top / "scripts/in.py").symlink_to("x.py")
    (top / "scripts/dangling.py").symlink_to(tmp_path / "gone")
    (top / "scripts/dir").symlink_to(tmp_path)
    return top.resolve()


@pytest.mark.parametrize(
    "token, path",
    [
        ("scripts/x.py", "scripts/x.py"),
        ("--opt=scripts/x.py", "scripts/x.py"),
        ("INPUT=scripts/x.py", "scripts/x.py"),
        ("--opt=scripts/gone.py", "scripts/gone.py"),
        ("scripts", "scripts"),
        ("classify", None),
        ("--out", None),
        ("chr1:1-1000", None),
        ("https://example.org/a.py", None),
        ("/usr/bin/java", None),
        ("installed/bin/tool", None),
        (".", None),
    ],
)
def test_a_token_that_is_understood(root, token, path):
    assert tokens.classify(root, token) == tokens.Reference(path, "")


def test_an_absolute_path_into_the_repository(root):
    got = tokens.classify(root, str(root / "scripts/x.py"))
    assert got == tokens.Reference("scripts/x.py", "")


@pytest.mark.parametrize(
    "token, why",
    [
        ("scripts/out.py", "outside the repository"),
        ("scripts/dangling.py", "outside the repository"),
        ("scripts/dir/outside.py", "outside the repository"),
        ("--opt=scripts/out.py", "outside the repository"),
        ("-Iscripts/x.py", "attached to a short option"),
        ("-cp=a.jar:b.jar", "list of paths"),
        ("scripts/x.py:scripts/x.py", "list of paths"),
        ("a.py,b.py", "list of paths"),
        ("@scripts/args", "read from a file"),
        ("file:///etc/passwd", "file: URL"),
        ("../x.py", "leaves its directory"),
    ],
)
def test_a_token_that_is_refused(root, token, why):
    got = tokens.classify(root, token)
    assert why in got.problem


def VALUES(root):
    found = pipeline.unknown() | {"artefact": root / "tool.jar", "threads": 1}
    return found | {"resource:s": root / "scripts/x.py", "artefact_dir": root}


def refusals(root, command, rules_, **literal):
    built = pipeline.build(root, command, VALUES(root) | literal, rules_)
    return list(built.problems)


def rules(**launchers):
    hashed = frozenset({"scripts/x.py", "tool.jar", "lib"})
    return pipeline.Rules({k: tuple(v) for k, v in launchers.items()}, hashed)


LAUNCHERS = dict(python3=["-I"], java=["-jar", "-Xmx4g"], Rscript=["--vanilla"])
LAUNCHERS |= dict(sh=[], bash=[], perl=[], node=[], php=[], env=[], ruby=[])


@pytest.mark.parametrize(
    "command",
    [
        ("python3", "--name=scripts/x.py"),
        ("--name=scripts/x.py",),
        ("python3", "-c", "1"),
        ("python3", "-Ic", "1"),
        ("python3", "-m", "tool"),
        ("python3", "-W", "ignore", "scripts/x.py"),
        ("sh", "-xc", "x"),
        ("sh", "-o", "pipefail", "-c", "x"),
        ("bash", "-lc", "x"),
        ("perl", "-ne", "x"),
        ("perl", "-we", "x"),
        ("node", "--eval=x"),
        ("node", "--eval", "x"),
        ("php", "-r", "x"),
        ("ruby", "-ex"),
        ("env", "-S", "python3 -c 1"),
        ("env", "-iS", "python3 -c x"),
        ("java", "-Xmx8g", "-jar", "{artefact}"),
        ("python3",),
        ("python3", "-I"),
        ("python3", "scripts/gone.py"),
        ("python3", "{work}/made.py"),
        ("python3", "{input}"),
        ("python3", "/usr/lib/x.py"),
        ("python", "scripts/x.py"),
        ("/usr/bin/python3", "scripts/x.py"),
        ("installed/bin/tool",),
        ("{work}/tool",),
        ("{install}",),
    ],
)
def test_what_may_not_be_executed(root, command):
    assert refusals(root, command, rules(**LAUNCHERS))


@pytest.mark.parametrize(
    "command",
    [
        ("python3", "scripts/x.py", "-c", "4", "-m", "0.1"),
        ("python3", "-I", "scripts/x.py"),
        ("java", "-Xmx4g", "-jar", "{artefact}", "--eval=1"),
        ("java", "-jar", "tool.jar"),
        ("Rscript", "--vanilla", "{resource:s}", "-e"),
        ("bash", "lib/run.sh"),
        ("scripts/x.py", "-c"),
        ("{artefact}", "-e", "x"),
        ("{artefact}/bin/tool",),
        ("{install}/bin/tool", "--run"),
    ],
)
def test_a_hashed_program_keeps_its_own_arguments(root, command):
    assert refusals(root, command, rules(**LAUNCHERS)) == []


def test_config_values_are_put_in_before_classifying(root):
    command = ("scripts/x.py", "{script}")
    found = refusals(root, command, rules(), script="scripts/out.py")
    assert "outside the repository" in found[0]
    command = ("scripts/x.py", "{seed}.{fraction}")
    assert refusals(root, command, rules(), seed=1, fraction=5) == []


@pytest.mark.parametrize(
    "token, why",
    [
        ("scripts/{input}", "inside a path"),
        ("-o{output}", "inside a path"),
        ("x{work}", "inside a path"),
        ("{work}/../x", "'..'"),
        ("scripts/x.py={input}", "name of an option"),
        ("{unknown}", "no value for 'unknown'"),
        ("{cpus}", "no value for 'cpus'"),
    ],
)
def test_a_template_that_is_refused(root, token, why):
    found = refusals(root, ("scripts/x.py", token), rules())
    assert any(why in problem for problem in found)


@pytest.mark.parametrize(
    "token",
    ["--in={input}", "{output}.vcf", "{work}/made/x.txt", "-Xmx{threads}g", "-@{threads}"],
)
def test_a_template_that_is_understood(root, token):
    assert refusals(root, ("scripts/x.py", token), rules()) == []


def test_the_argv_is_what_was_classified(root):
    values = VALUES(root)
    command = ("scripts/x.py", "--in={artefact}", "{input}", "{threads}", "lib")
    built = pipeline.build(root, command, values, rules())
    assert built.problems == ()
    assert built.argv == (
        f"{root}/scripts/x.py",
        f"--in={root}/tool.jar",
        str(values["input"]),
        "1",
        f"{root}/lib",
    )
    assert set(built.paths) == {"scripts/x.py", "tool.jar", "lib"}


@pytest.mark.parametrize(
    "token, why",
    [
        ("./scripts/x.py", "plain form"),
        ("scripts//x.py", "plain form"),
        ("scripts/x.py/.", "plain form"),
        ("scripts/", "plain form"),
        ("//{root}/scripts/x.py", "plain form"),
        ("/.{root}/scripts/x.py", "plain form"),
        ("{root}/scripts/x.py/", "plain form"),
        ("/etc//hosts", "plain form"),
        ("{alias}/scripts/x.py", "another name for a path of the repository"),
        ("{alias}/a:b", "another name for a path of the repository"),
        ("{alias}", "another name"),
        ("scripts/in.py", "name the file the link points to"),
        ("{root}/scripts/in.py", "name the file the link points to"),
    ],
)
def test_broken_path_that_is_not_written_plainly(root, token, why):
    (root.parent / "alias").symlink_to(root)
    token = token.replace("//{root}", f"/{root}").replace("/.{root}", f"/.{root}")
    token = token.format(root=root, alias=root.parent / "alias")
    assert why in tokens.classify(root, token).problem


@pytest.mark.parametrize("token", ["{root}/scripts/a", "{root}/scripts", "/usr/lib"])
def test_a_path_written_plainly(root, token):
    assert tokens.classify(root, token.format(root=root)).problem == ""
