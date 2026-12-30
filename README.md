# harnesskit

A small Python package, with one command `hk`, that runs and guards a
multi-tool benchmark of scientific software. You declare the tools, data,
truths and pass marks; `hk` checks the declarations, locks them in git before
the first scored run, runs and measures each tool, scores the calls, and
exports only what the lock still covers. The design is in `SPEC.md`; choices
made where it was silent are in `SPEC-QUESTIONS.md`.

Status: 0.2.0; what changed since 0.1 is in `CHANGELOG.md`. Standard library only; Python 3.11 or later and `git`.

## Install

There is no published package. Install a pinned commit from a clone:

    python3 -m pip install "git+file:///path/to/harnesskit@<full commit hash>"

pip fetches the build tool (setuptools 68 or later) for this, so it needs the
network. That was done once for 0.2.0, on macOS with Python 3.11. From a
checkout of the commit, without installing:

    PYTHONPATH=src python3 -m harnesskit.cli bench check --root <project>

## Commands, in order

    hk bench check [--imports]            declarations; placeholders are listed
    hk log check                          the method log
    hk lock add <analysis>                commit everything first; then commit
                                          the lock and push it
    hk lock verify <analysis> [--rehash] [--run-version-cmd]
    hk bench run <analysis> --results <new dir> --pilot    before the lock too;
                                          needs no max_no_call, so run it
                                          to choose one
    hk bench run <analysis> --results <new dir>            the scored run
    hk bench score <analysis> --results <dir>
    hk bench export <analysis> --results <dir> --out <new dir> [--main <config>]

Later: `hk lock add <analysis> --subject` when only the subject has changed, and
`hk calls diff <old> <new> --key <column> [--ignore <columns>] [--expect <file>]`.
A tool declared `status = "run"` with no config in an analysis is in none of its
tables and comparisons. `export` lists it as `not_run` in `export.json`, in
`excluded.tsv`, and after the criteria on the terminal; the verdicts do not
count it.
`export.json` also records the analysis's `inclusion_rule` and, for each truth,
`labels_made_by`, `shares` and `shares_reason`, to judge the truth set by.
A flagged run stops the export until a method-log entry explains it. That entry
is an ordinary one with `Truth: none`, `Pass mark: none` and a ninth field,
`**Explains:** <results dir name>/<run>[, ...]`; no lock holds it, so it can be
written after the run without a new lock.
A scored run is refused when such an entry of its analysis already names its
results directory's name, so give it a new one.
Every command but `calls diff` takes `--root`, and exits 1 when a check fails
and 2 when it cannot run.

## A worked example

One tool, four samples, one truth. Save as `example.sh` and run `sh -e
example.sh` in an empty directory with `hk` on the path.

```sh
git init -q --bare remote.git
git init -q -b main bench && cd bench
git remote add origin ../remote.git
mkdir harness data tools trees

printf 'A\troot\nB\troot\n' > trees/tree.tsv
printf 'S1\tA\nS2\tA\nS3\tB\nS4\tB\n' > tools/model.tsv
printf 'S1 S2 S3 S4\n' > data/input.txt
printf 'S1\nS2\nS3\nS4\n' > data/samples.txt
printf 'S1\tA\nS2\tA\nS3\tB\nS4\tB\n' > data/truth.tsv
(cd data && shasum -a 256 input.txt > data.sha256)

cat > tools/classify.py <<'EOF'
import sys
model, source, out = sys.argv[1:]
calls = dict(line.split("\t") for line in open(model, encoding="utf-8").read().splitlines())
with open(out, "w", encoding="utf-8") as handle:
    for sample in open(source, encoding="utf-8").read().split():
        handle.write(f"{sample}\t{calls[sample]}\n")
    handle.write("# end\n")
EOF

cat > project.py <<'EOF'
def parse(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines[-1:] != ["# end"]:          # a parser must check completeness
        raise ValueError("incomplete output")
    return [(s, "call", c) for s, c in (line.split("\t") for line in lines[:-1])]

def tree(path):
    parent = dict(l.split("\t") for l in path.read_text(encoding="utf-8").splitlines())
    nodes = set(parent) | set(parent.values())
    return parent, lambda name: name if name in nodes else None
EOF

sha() { shasum -a 256 "$1" | cut -d' ' -f1; }
cat > harness/bench.toml <<EOF
[project]
remote = "origin"

[project.launchers]
python3 = ["-I"]

[analysis.accuracy]
scoring_trees = ["tree"]
inclusion_rule = "Runs offline."
max_no_call = 0.2
canary_conflict_floor = 0.2

[[tree]]
id = "tree"
artefact = { path = "trees/tree.tsv", sha256 = "$(sha trees/tree.tsv)" }
terms = "public"
mapping = "project:tree"

[[tool]]
id = "mine"
status = "run"
subject = true
version = "1.0"
artefact = { path = "tools/model.tsv", sha256 = "$(sha tools/model.tsv)" }
wrapper = "tools/classify.py"
terms = "MIT"
settings_source = "its README"
timeout_s = 60
run = ["python3", "-I", "tools/classify.py", "{artefact}", "{input}", "{output}"]
parser = "project:parse"

[[dataset]]
id = "set"
public = true
manifest = "data/data.sha256"
samples = "data/samples.txt"

[[input]]
id = "set-txt"
dataset = "set"
tools = ["mine"]
format = "txt"
made_by = "as published"
manifest = "data/data.sha256"

[[config]]
id = "mine"
analysis = ["accuracy"]
tool = "mine"
input = "set-txt"
tree = "tree"
threads = 1
repetitions = 3
primary = true
EOF

cat > harness/truth.toml <<'EOF'
[[truth]]
id = "lab"
kind = "independent-data"
labels_made_by = "an assay"
labels = "data/truth.tsv"
dataset = "set"
shares = { reference_data = ["ref-1"] }
cannot_show = "Behaviour outside these samples."
EOF

cat > METHOD_LOG.md <<'EOF'
# Method log

## 1. Compare accuracy (2026-12-28)
**Analysis:** accuracy
**Plan:** new
**Now:** Run every declared tool on the set.
**Reason:** The comparison has not been run.
**Known before the change:** no results
**Truth:** lab
**Pass mark:** none
**After a result:** no
EOF

hk bench check
hk log check
git add -A && git commit -qm "project"
hk lock add accuracy
git add -A && git commit -qm "lock" && git push -q origin main
hk lock verify accuracy
hk bench run accuracy --results ../pilot --pilot
hk bench run accuracy --results ../results
hk bench score accuracy --results ../results
hk bench export accuracy --results ../results --out ../export
```

It ends with `n=4 exact=4` for each of three repetitions and writes `../export`.

## What a project supplies

- **Commands** are argv lists. Every template is filled in first, the result is
  classified, and exactly that list is run. The templates are `{artefact}`,
  `{artefact_dir}`, `{tree}`, `{resource:<id>}`, `{input}`, `{output}`, `{work}`,
  `{install}`, `{threads}`, `{cpus}` and a config's `values`. `{input}`,
  `{output}`, `{work}` and `{install}` may only start a token or an option's
  value.
- **`prepare`**. A tool's own runs once for every config of the tool, so it may
  not name `{threads}`, `{cpus}`, `{tree}` or a value; put such a `prepare` on
  each config. Configs with their own `prepare` share an `{install}` only if
  they have the same tree and values, the same `{threads}` and `{cpus}` where
  it names them, and their `prepare` would run with the network cut alike. A
  config whose `run`, `prepare` or `version_cmd` names `{install}` may not have
  a `prepare` that names `{work}`: a reused install skips `prepare`, so
  `{work}` would be empty; write everything it makes under `{install}`.
  `prepare`'s working directory is the one `{work}` names, with an install too,
  so a file it writes by a relative path is also lost on reuse, and `bench
  check` cannot see that.
- **What may start** is a hashed file (artefact, resource, wrapper, protocol
  file), a program under `{install}`, or a launcher declared in
  `[project.launchers]` with the options it may take before its program, for
  example `java = ["-jar", "-Xmx4g"]`. Launchers and options come from a fixed
  table; anything else needs a hashed wrapper script.

  | launcher | options |
  |---|---|
  | `python3`, `python3.N`, `pypy3` | `-I -E -s -S -u -B -O -OO` |
  | `java` (needs `-jar`, or a `.java` file) | `-jar`, `-Xmx<n>`, `-Xms<n>`, `-Xss<n>`, `-XX:[+-]Name`, `-XX:Name=<n>` |
  | `Rscript` | `--vanilla --no-save --no-restore --no-environ --no-site-file --no-init-file` |
  | `bash`, `sh`, `zsh` | `--norc --noprofile -e -u` (use `set -o pipefail` in the script) |
  | `perl`, `ruby`, `node`, `php` | none |

- **Ids** of tools, configs, trees, datasets, inputs, truths, converters and
  analyses, and sample ids, become file names: 1 to 100 of letters, digits,
  `.`, `_` and `-`, not starting with `.` or `-`. An analysis id takes no `.`
  and starts with a letter or digit, since it names its lock. Two ids of one
  kind, or two sample ids of one dataset, may not differ only in case.
- **Variants**: a tool with more than one way of running (two engines, say)
  puts `variant = "<name>"` on its configs. Each variant has its own primary
  config, is compared with every other tool's primaries, and gets its own
  verdict (`by_variant` in the export); the criterion as a whole is met only
  where every variant meets it. A way of running that should not come under
  the pass marks stays a config that is not primary.
- **Pass mark rules**: `not-worse`, `within-margin` (with `margin`) and
  `better`. `better` needs `test = "mcnemar-exact"`, `alpha` and
  `correction = "holm"`: the subject must be observed better, and the tests of
  one criterion are judged together by Holm's method.
- **Keys with no effect** in 0.2: `runtime`, `ranked_output`, `depths` and
  `seeds` are recorded and nothing is done with them; `bench check` warns of
  each. `depths` and `seeds` are optional.
- **Parser**: `parser(output_path)` returns one
  `(sample id, "call" | "no-call" | "failed", call or None)` per sample.
  A parser must check that the output is complete (a footer, a final newline, a
  count). Scoring cuts a real batch output in half, or removes one sample's
  output, and stops if the parser still reads it as a result. A sample id or a
  call may hold no tab and no line break of any kind (`\n`, `\r`, vertical tab,
  form feed, U+0085, U+2028 and the rest `str.splitlines` breaks at): the run,
  a pilot too, is recorded as failed, naming the sample if it is a declared one.
- **Mapping**, for a scoring tree: `mapping(tree_path)` returns
  `(parent map, name -> node or None)` and may add `node -> number`.
- **Truth files**: every sample id a `labels` or `pairs` file names is in the
  sample list of the dataset it is compared on (the truth's; for
  self-consistency, that of the reduced and of the full config, which may be
  different datasets, and the truth's own `dataset` selects neither), and some
  config of the analysis uses every truth its log names. `lock add` refuses
  otherwise, naming the file and column. A reduced dataset that holds only some
  of the samples therefore needs a cut-down truth file of its own.
- **Column order in a self-consistency pairs file**: column 1 is the reduced
  side and column 2 the full side. A "mother, child" file used for "thinned
  child against mother" is accepted when both datasets hold both ids, and it
  compares the reverse: the thinned mother against the full-depth child. `hk`
  cannot tell, so write the file as `child<TAB>mother` for that.
- **`config_pairs`**: each pair is [reduced, full], and a config is the reduced
  one of at most one pair of a truth; put a second comparison of it in a second
  truth. `bench check`, and so `lock add`, refuses a pair written backwards
  where the datasets show it: the second config's dataset is `derived_from` the
  first's, directly or through others. Where neither dataset is derived from the
  other (or both configs are on one), this cannot be checked.
- A tool may set `cwd = "{artefact_dir}"` and `cannot_read_exit = [65]` (the
  exit codes by which it rejects an input outright); a config may set `cpus = 4`.
- **Working directory**: every repetition of every configuration starts in a
  new, empty directory, so nothing a tool caches there reaches another run.
  `{work}` names the directory `prepare` filled (the default `cwd = "{work}"`
  does not start a run in it). It is checked after every repetition, by stat
  stamp and digest, and a run that changed it is refused: build indexes, and
  anything else a tool would make on first use, in `prepare`.
- With `cwd = "{artefact_dir}"` the tool (and its `version_cmd`) starts in a new
  directory linking only to verified files: the artefact or what its manifest
  lists, declared resources, wrappers and protocol files. Anything else it needs
  from beside the artefact must be in a manifest or declared as a resource.

## Limits

- Network isolation cuts the network interfaces, not filesystem unix sockets,
  so a tool could still reach a local daemon that has network access. This
  follows from how network namespaces work and has not been tested.
- Prose in an `Explains` entry of the method log is held by no lock; it cannot
  change what `hk` does, and export carries its text.
- `terms_state` ("cleared" or "approval-pending", on a tool, tree or
  converter) is in no lock: clearing it leaves finished results valid, and
  setting it back to pending stops their export. Export reads it from
  `bench.toml` as it is then and records what it read. The other terms fields
  are locked.
- Results are not signed, and a deleted run leaves no trace. `export.json`
  records the results directory's name, the run's start, and as
  `other_runs_under_this_lock` every other scored result set beside it (in the
  same parent directory) with the same protocol and subject hashes; keep a
  project's results in one directory.
- To export later from the code the run had, add a worktree at the run's
  `head` (in `run.json`) and name it with `--root`; the lock is then the one
  that commit holds. Copy in any file git does not track (data, artefacts):

  ```sh
  git worktree add ../at-run <head>
  hk bench export <analysis> --root ../at-run --results <dir> --out <new dir>
  ```
- A `better` criterion is corrected for its own tests only (Holm), not for
  the other criteria of the analysis or for analyses run before: declare few
  pass marks, before the results. A `not-worse` criterion is not corrected at
  all, since a smaller alpha would make it easier to pass, and the more
  variants and rivals it covers the more comparisons it must survive.
- A `not-worse` criterion with a test is never reported as "met" or as
  equivalence. It reads "not shown worse (p = …, n = …)", with the smallest p
  of its comparisons: no difference was detected. A guard observed worse that
  passes on its test is named after the verdict, as in "met; conflicts not
  shown worse (p = 0.125, n = 12)". Where the subject is observed
  worse and even `n` disagreeing units of `n` could not reach `alpha`
  (`2 / 2**n >= alpha`), it reads "cannot be evaluated: too few samples for
  this test".
- A criterion on `detail` (as the measure or a guard) compares mean depth over
  the units both sides placed, pairs only where both calls of each side were.
  Its row has that `n`, and `a_only_placed` and `b_only_placed` for the units
  one side placed and the other did not. Declining a sample therefore neither
  helps nor hurts `detail`: guard on `no-call` to judge it. The `detail` of a
  single configuration in `accuracy.tsv` is over all it placed.
- A comparison on `conflicts` or `pair-conflicts` needs a unit that both sides
  placed on the scoring tree. Where there is none it reads "cannot be
  evaluated", and so does the criterion unless another comparison is not met:
  a tool with nothing placed has no conflicts, which is neither a win nor a
  loss. `by_competitor` gives the verdict against each tool alone.
- What `prepare` installs is hashed after it is made and recorded, not locked
  beforehand. `export.json` carries each run's `install_sha256` and the
  platform (operating system, kernel release, machine architecture; no
  hostname), and an export is refused when the runs of one configuration
  differ in either.
- `hk bench export` first hashes every declared artefact, resource and data
  file again and refuses one that differs. A file a manifest lists must be
  there; a single-file artefact or resource that is absent is not compared
  (a tracked one is listed as changed).
- Data files that project code or a wrapper reads are covered only if
  declared (`protocol_files`). `run.json` and `export.json` list, as
  `changed_since_lock`, the tracked files that differ from the commit of the
  lock the run was made under
  and are in neither hash, at the start of the run and at export, and
  `hk bench export` warns of them. `[project] strict_tree = true` refuses the
  export instead, other than for code left out by `not_subject_code`. An untracked or ignored data file is not listed.
- A tool may leave a file beside one that is hashed, a cache or an index, and
  read it on the next run, so that a first run and a later one differ in time
  and memory. `run.json` and the export name such files as
  `unhashed_beside_hashed`, those present when the run began and those that
  appeared, and `hk bench run` warns of them. The record itself refuses and flags nothing. Other checks still do: any run
  refuses an unlisted file inside a directory artefact, and a scored run
  refuses a file git does not ignore, or one in or below the folder of a
  protocol file (a manifest, wrapper or parser, say).
  A file a tool leaves anywhere else is not seen.
- Launchers are recognised by name and found on PATH. `bench check`
  warns of one this machine lacks; a run that needs it is refused. `run.json` records the
  path and sha256 of each; they are not locked.
- A path in a command is written the one way there is to write it: no `//`,
  `/./`, `..` or trailing slash, and not through a link (name what a link
  leads to). Anything else is refused, not interpreted.
- `hk` pins what it starts. What a hashed program does with its arguments, and
  what it loads from the machine, is its own affair. Runs are not sandboxed.
- Hashes are computed in full when a run starts, after `prepare` and
  conversion, after each batch process, after each repetition and at the end.
  Between the samples of a per-sample tool the stray-file search runs as usual,
  and each hashed file and its folder is stat'ed (device, inode, mode, size,
  mtime, ctime) with a full check when one differs. A parser's source is hashed
  in full before every call. A change made and undone between two full checks
  is not seen.
- Every tracked `.py`, `.pyc`, `.pyd` and `.so` file of the repository is in
  one of the lock's two hashes: the protocol's, for the directories in
  `[project] protocol_code` (default `["harness"]`) and whatever the
  declarations name (parsers, wrappers, `protocol_files`); else the subject's,
  as `repository_code`. A tracked file is hashed wherever it is, `ignore_dirs`
  included. Changing the subject's makes results stale, not the protocol.
- Code listed in `[project] not_subject_code` is in neither hash: the lock
  names it and nothing checks it. Use it for code that cannot shape a result,
  such as tests, or the checkout's own source where the subject is a released
  package. Listing the subject's source is sound only where every config runs
  the subject from a hashed artefact, such as a package pinned by its sha256
  and installed by `prepare`. Where the tool runs from the working tree (an
  editable install, or `python -m` from the checkout), do not list its source:
  nothing would then tie the lock to the code that ran, and `hk` does not
  detect this. A parser or mapping that imports such a file is refused; one that
  runs such a file by path is not seen, nor is a wrapper that starts one, like
  anything else a wrapper starts. A changed
  file of this kind is listed in `changed_since_lock`.
- Only those Python files are covered this way. Other code a parser loads or
  runs (a shared library under another name, a data file it executes) is
  covered only if declared, and installed third-party packages are not hashed.
- `lock add` records which files of the project the parsers and mappings
  import, and by which hash each is held (`scoring_imports`), and warns for
  each in the subject hash: a new subject version can change how calls are
  parsed. `scoring_code_frozen = true` under `[project]` refuses them instead.
  This records what importing loads, not what a later call loads: a warning,
  not a boundary.
- Between samples and before each parse, the files of both hashes are checked.
- While project code is imported no bytecode cache is read or written. `lock
  add`, a scored run, `score` and `export` refuse an untracked importable file
  or a bad link before they import anything.
- Tool, `prepare`, conversion and `version_cmd` processes are given `PATH`,
  `HOME`, `TMPDIR`, `LANG`, `LC_ALL`, `LC_CTYPE`, `TZ`, the caller's variables
  named in `env_pass` (`[project]`, or per tool): the caller's values, passed
  through; and `PYTHONDONTWRITEBYTECODE=1`. A value of your own belongs in a
  hashed wrapper script. Names that load code are refused. Their standard input
  is empty. Only names appear on a command line. `run.json` lists every name,
  and the values of `PATH`, `LD_LIBRARY_PATH`, `DYLD_LIBRARY_PATH`, `JAVA_HOME`
  and `CONDA_PREFIX`.
- A passed variable can point a tool at code the lock does not cover (a library
  path, a Java home). The kit records the value and does not hash what it
  points to.
- Files a runtime reads from `HOME` (`~/.Rprofile`, user site packages) are
  still read unless the tool's options stop it.
- What `{install}` links to is hashed with it. A link to a directory outside it
  is refused. When a kept install no longer verifies (a system Python upgraded
  under a virtualenv, say), remove the directory named in the message and run
  again.
- A scored run needs the tree clean against the HEAD it began at, and the lock's
  commit on the declared remote as of the last fetch.
- Ignored files are listed in `run.json`. They refuse a scored run beside hashed
  files and, when importable (`.py`, `.pyc`, `.so`, `.pyd`), anywhere in the
  repository, whatever the directory is called. A virtualenv is searched like
  any directory: list it in `[project] ignore_dirs`, which is in the protocol
  hash. A directory that holds tracked files is always searched. Clear
  `__pycache__` first; `.DS_Store` beside a hashed file refuses too.
- **`ignore_dirs` excuses untracked content from the search, and that content
  is outside the lock.** It is neither hashed nor looked for. A parser that
  puts such a directory on `sys.path` is caught only by the check made as each
  import context ends: it refuses a loaded module of the project that is in
  neither hash. That check sees modules, not files loaded by path or run with
  `exec`, and it is not a boundary.
- A symlink in a searched place refuses a scored run unless it leads to a
  searched directory of the repository, or to a file in it that is tracked at
  the run's commit or hashed. Links that package managers leave in ignored
  directories (`node_modules`, `.venv`) count: list those in
  `ignore_dirs`.
- For a dataset that is not public, tool, prepare and conversion logs are
  deleted, since they can quote the input.
- Sample ids that are not declared are counted, never printed or stored, and
  output that fails to parse is deleted. `hk` does not read a tool's logs: a run
  that parsed on public data keeps them as written.
- `lock add` and `--run-version-cmd` run the subject's `version_cmd`, and
  `bench check` reads the declarations only, unless given `--imports`;
  `lock add` runs the project's parser modules. Use these on code you trust.
- Run records are not signed.

## What this does not do

- Launchers are found on `PATH` and recorded (path and sha256). They are not
  locked.
- A hashed wrapper script may itself start programs. Those are not recorded.
- What a parser or a mapping imports from outside the repository is not looked
  at.

## What has and has not run on Linux

The full test suite passed on Linux (Ubuntu, kernel 7.0, Python 3.12.3, a
machine with no java) with `unshare -rn` allowed: 1028 tests. Over 200 of
them run commands behind the real `unshare`; the tests of the isolation rules themselves stand in for it.

`tests/test_isolation_linux.py` runs `hk` from `lock add` to `export` on a small
project, and is skipped where the network cannot be cut. There:

- the tools, the converter and each `version_cmd` could not reach a listener on
  loopback or an outside address (`ENETUNREACH`);
- a `prepare` could not reach the listener, and did with
  `prepare_network = true`;
- `run.json` and the export recorded each kind of command and named the
  `prepare` that had the network, also with `require_network_isolation = true`;
- `envshim.py`, `taskset` pinning to `cpus` and `unshare` ran inside the systemd
  scope, the memory figures were publishable and the export judged `peak_mb`;
- a command saw itself as uid 0, and what it wrote belonged to the user who ran
  `hk`. A tool that refuses to run as root would refuse here.

Run earlier, on Ubuntu with systemd 255, before this repository's first commit,
`measure_linux.py`
called directly: a parent holding 60 MB with a child holding 300 MB read
390,729,728 bytes, `publishable`, method `cgroup-v2`; an exit status of 7
passed through; a 2 s limit on a 30 s sleep killed it, with no peak, not
publishable and no scope left behind.

On macOS the memory figure is the largest single process, every record says
`publishable: false`, and the export leaves it out.

## Network isolation

Tools are run with no network where `unshare -rn` works, on Linux. Ubuntu
24.04 and later refuse it to ordinary users by default: the sysctl
`kernel.apparmor_restrict_unprivileged_userns` is 1. An administrator can set
it to 0, or give `unshare` an AppArmor profile that allows user namespaces.
`hk` does not work around it: the run and each record say "network not
isolated", `hk bench run` says why, and `export` records it and goes on. With
`require_network_isolation = true` under `[project]`, a scored run is refused
before anything runs, and so is the export of a run that was not isolated.

Every command a project declares is run behind the same prefix: tools,
`prepare`, converters and each `version_cmd`, `lock add`'s and
`--run-version-cmd`'s included. A tool whose `prepare` must download sets
`prepare_network = true` under its `[[tool]]`: that `prepare` alone runs with
the network, even where isolation is required. `run.json` and `export.json` say
so: their `network` line names the command that had the network, and
`export.json` lists under `isolation` what was cut for each run. With the requirement set, `lock
add` and `--run-version-cmd` are refused without isolation only when they have a
`version_cmd` to run; otherwise they run nothing and there is nothing to refuse.
Project parsers and mappings are imported into `hk` itself and are not isolated.

## How to run the tests

Use any Python 3.11 or later with pytest, from the repository root:

    python -m pytest

The tests need `git` on the path. They build throwaway repositories under a
temporary directory and do not read your git configuration.
