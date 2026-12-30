# harnesskit: specification

Version 0.1. This describes what the code does. Where `SPEC-QUESTIONS.md`
records a ruling or a choice, this states the rule and names the entry, as
(Q: heading).

## What it is

A Python package with one command, `hk`, that runs and guards a multi-tool
benchmark of scientific software. A project declares its tools, data, truths
and pass marks; `hk` checks the declarations, locks them in git before the
first scored run, runs and measures each tool, scores the calls, and exports
only what the lock still covers.

`hk` uses the standard library only and needs Python 3.11 or later and `git`.
It makes no network connection of its own. It never decides what is true: it
records what was declared and refuses to go on when the record and the files
disagree. There is no published package; a project installs a pinned commit.

## The failures it answers

| # | What happened | What answers it |
|---|---|---|
| F1 | A table, a figure and the text all read the wrong run of a tool. | Declared primary configurations and one export (section 10) |
| F2 | A batch mode returned no call for every sample at exit 0. | Sample id comparison and a no-call limit (section 6) |
| F3 | Peak memory missed child processes; preparation was untimed. | Control-group memory on Linux; preparation timed apart (sections 4 and 7) |
| F4 | The method log was committed after the runs it governed. | A scored run needs a committed, pushed lock (sections 5 and 8) |
| F5 | A fix in the tool under test forced reruns; nothing showed whether the protocol had changed. | Two hashes, protocol and subject (section 8) |
| F6 | Truth labels came from a tool with the same bug as the tool under test. | The kind of a truth fixes what it may be reported as (section 9) |
| F8 | A change moved calls and nobody listed them. | `hk calls diff` (section 12) |

F7, F9 and F10 of the design are not addressed in 0.1 (see "Not in 0.1").

## 1. Commands and exit codes

    hk bench check [--imports]
    hk bench run <analysis> --results <new dir> [--pilot]
    hk bench score <analysis> --results <dir>
    hk bench export <analysis> --results <dir> --out <new dir> [--main <config>]...
    hk log check
    hk lock add <analysis>[.<n>] [--subject]
    hk lock verify <analysis>[.<n>] [--rehash] [--run-version-cmd]
    hk calls diff <old> <new> --key <column> [--ignore <columns>]... [--expect <file>]

Every command but `calls diff` takes `--root` (default: the current
directory).

Exit 0 means the command passed. Exit 1 means a check failed: problems or
placeholders from `bench check`, problems from `log check`, a difference from
`lock verify`, a failed run in `bench run`, or moved calls in `calls diff`.
Exit 2 means the command could not run; every refusal of `lock add`,
`bench run`, `bench score` and `bench export` is of this kind.

## 2. Declarations

The project's state is `harness/bench.toml`, `harness/truth.toml`,
`harness/locks/` and `METHOD_LOG.md` at the project root. An unknown key in any
table is a problem, so a misspelt key cannot declare nothing.

### `bench.toml`

`[project]`:

| key | meaning |
|---|---|
| `remote` | the git remote a lock must be on; `lock add` and scored runs need it |
| `launchers` | programs on `PATH` a command may start, each with its allowed options (section 3) |
| `ignore_dirs` | directories left out of the search for untracked files (section 5) |
| `env_pass` | the caller's variables that every child is also given (section 3) |
| `protocol_code` | directories whose tracked code is the protocol's; default `["harness"]` |
| `not_subject_code` | files and directories whose tracked code is no part of the subject: in neither hash (section 8) |
| `require_network_isolation` | refuse to run or export without it |
| `scoring_code_frozen` | refuse a lock when scoring imports code in the subject hash |
| `strict_tree` | refuse an export when a file in neither hash changed after the lock, other than code left out by `not_subject_code` |

The other tables:

| table | required | optional |
|---|---|---|
| `[analysis.<id>]` | `inclusion_rule` | `scoring_trees`, `protocol_files`, `max_no_call`, `max_failed`, `canary_conflict_floor`, `[[...criterion]]` |
| `[[tree]]` | `id`, `artefact`, `terms` | `terms_state`, `mapping`, `adapted_from`, `differences`, `differences_unknown`, `resources` |
| `[[tool]]`, `status = "run"` | `id`, `status`, `artefact`, `terms`, `settings_source`, `timeout_s`, `parser` | `subject`, `version`, `version_cmd`, `invocation`, `stochastic`, `prepare`, `run`, `output`, `wrapper`, `resources`, `cwd`, `cannot_read_exit`, `env_pass`, `prepare_network`, `terms_state`, `runtime`, `ranked_output` |
| `[[tool]]`, `status = "excluded"` | `id`, `status`, `reason` | the keys of a tool that runs; `subject` may only be false |
| `[[converter]]` | `id`, `artefact`, `terms`, `settings_source`, `run` | `runtime`, `version_cmd`, `timeout_s`, `resources`, `terms_state` |
| `[[dataset]]` | `id`, `manifest`, `samples` | `public` and `pilot_only` (both default false), `pairs`, `made_by`, `depths`, `seeds`, `derived_from` (which makes `made_by` required) |
| `[[input]]` | `id`, `dataset`, `tools`, `format`, `made_by`, `manifest` | `sample_files`, `from_input` |
| `[[config]]` | `id`, `analysis`, `tool`, `input`, `tree`, `threads`, `repetitions`, `primary` | `values`, `prepare`, `cpus`, `max_no_call`, `max_failed`, `variant` |

`invocation` is `batch` (default) or `per-sample`; `output` is `file`
(default), `directory` or `stdout`. A tool may not have an `env` table. A tool
with a config needs `run` to be run. A tool's or converter's `runtime`, a
tool's `ranked_output` and a dataset's `depths` and `seeds` are recorded (they
are in the protocol hash, as all of `bench.toml` is) and have no effect;
`bench check` warns of each one declared.

An artefact is `{ path, sha256 }` for one file or `{ path, manifest }` for a
directory; a manifest is in `sha256sum` format with relative paths and no
`..`. A directory differs when a listed file is missing or changed, or when it
holds a file or link the manifest does not list. A resource is an artefact with
an `id`. A tree's artefact may carry a `url`, which is recorded and never
fetched.

A tree built into a tool is `artefact = { tool = "<id>", resource = "<id>" }`.
Where it derives from a declared tree it gives `adapted_from`, and exactly one
of `differences` and `differences_unknown`; only a built-in tree may give
`differences_unknown`. Where it derives from none it gives none of the three,
and the export lists it with an empty `adapted_from`. Any other adapted tree
needs `differences`.

An input's `made_by` is `"as published"` or the id of a converter, and then
`from_input` names an input of the same dataset; a chain that leads back to
itself is refused.

`terms_state` is `cleared` (default) or `approval-pending` (section 10).

### Pass marks

    [[analysis.<id>.criterion]]
    measure = "pair-conflicts"
    compare = "subject-vs-each"   # or "config-vs-config", with a and b
    rule    = "not-worse"         # or "within-margin", with margin; or "better"
    test    = "mcnemar-exact"     # optional; needs alpha
    alpha   = 0.05
    guard   = ["no-call"]         # optional
    correction = "holm"           # with "better", which also needs test and alpha

Measures are `pair-conflicts`, `conflicts`, `exact`, `no-call`, `unplaceable`,
`failed` (counted per sample or pair, so they may take a `test`), `detail`,
`wall_s`, `cpu_s` and `peak_mb`. `a` and `b` must be configs of the analysis.

### Variants

A tool with more than one way of running, two engines say, gives each a name:
`variant = "<name>"` on its configs. Each variant has its own primary config,
is compared in its own right and gets its own verdict (section 10). A config
without the key is of the tool's unnamed variant, so a project that names
none is read as before. A way of running that should not come under the pass
marks stays a config that is not primary. Any tool may have variants; each
primary of another tool is compared as a rival of its own.

### `truth.toml`

`[[truth]]` needs `id`, `kind`, `labels_made_by`, `cannot_show` and `shares`
(a table of `reference_data`, `conventions`, `code`, `people`), and
`shares_reason` when `shares` is empty. `kind` is one of `independent-data`,
`pair-consistency`, `self-consistency`, `simulated`, `tool-made`. The two
consistency kinds need `pairs`; `self-consistency` needs `config_pairs`.
Scoring also needs `dataset` and, for the other kinds, `labels`; for a
consistency kind without `dataset` it takes the dataset whose `pairs` is the
same file.

`config_pairs` is a list of [reduced, full] config ids. The two are different
configs of one tool, and a config is the reduced one of at most one pair of a
truth; several may share a full one. A pair written backwards is refused where
the datasets show it: the second config's dataset is `derived_from` the
first's, directly or through others. Where neither is derived from the other
there is nothing to check (Q: Export).

### Placeholders

A string that is empty or begins with `TODO`, or an empty list where a value is
required, is a placeholder. An empty `shares_reason` or `pairs` of a truth is
not one. A directory artefact whose `manifest` is a placeholder is still read
as a directory, so the files a command names under it are not also reported. `bench check` lists placeholders, `lock add` and a scored run refuse
them, and a pilot refuses those in what it would use.

### `hk bench check`

It reads files and runs no project code, unless given `--imports`, which then
imports every parser and mapping (only when there are no other problems). It
reports, among the rules above:

- not exactly one run tool with `subject = true`; the subject has neither
  `version` nor `version_cmd`;
- an id declared twice; a name that names nothing declared; a config whose tool
  is excluded or is not among its input's `tools`;
- per (tool, variant, input, analysis) with a config, no primary config, or two
  on one tree (Q: Declarations); a `variant` that is not a plain name;
- a config with no `max_no_call` on itself or its analysis (where the limit is
  a placeholder, the placeholder alone is listed);
- a per-sample tool's input without `sample_files`;
- a scoring tree without `mapping`;
- a named file that does not exist: dataset, input and artefact manifests,
  sample lists, pairs and labels files, sample-file tables, differences,
  wrappers, `protocol_files`; a manifest that is not in the format;
- a command that may not be run (section 3), or uses an unknown template.

A launcher not found on `PATH` is a warning, as is each key with no effect.

A comparison of a criterion that could never be made, whatever the results,
is a warning too: no declared truth yields its measure, or a guard's, for both
configurations; the subject has no single primary to set against another
tool's; no other tool has a primary config; or the analysis has no
`scoring_trees` and the measure is a count. A truth reaches a config through
its `dataset`, or through `config_pairs` for a self-consistency truth (the
reduced config). Time and memory need no truth. A config whose `input` is
still a placeholder is left out. `bench check` does not read the method log,
so it looks at every declared truth; `lock add` looks at those the log names
(section 8).

Ids become file names, so the id of every tool, config, tree, dataset, input,
truth, converter and analysis, and every sample id in a dataset's `samples`
file, is 1 to 100 of letters, digits, `.`, `_` and `-`, not starting with `.`
or `-`. An analysis id names its lock, `<analysis>.<n>.json`, so it also takes
no `.` and starts with a letter or digit. A `samples` file lists at least one
id, each once. Two ids of one kind, and two sample
ids of one dataset, may not differ only in case: a disk that ignores case would
give them one file.

## 3. Commands a declaration names

### One pipeline

`bench check`, the lock and the run treat a command the same way: every
template is filled in, each resulting token is classified, and exactly that
list is executed, without a shell. A relative path that names something in the
repository is made absolute. A token that cannot be classified is refused
(Q: Commands that may be executed).

Templates are `{artefact}`, `{artefact_dir}` (the artefact's own directory, or
itself if it is one), `{tree}`, `{resource:<id>}`, `{input}`, `{output}`,
`{work}`, `{install}`, `{threads}`, `{cpus}` and the config's `values`.
`{input}`, `{output}`, `{work}` and `{install}` may only start a token or an
option's value, and only one of them may appear in it. After `{work}` or
`{install}` only `/...` may follow; `{input}` and `{output}` may also be
extended, as in `{output}.vcf`. A value may not contain template syntax or
take a template's name, and a resource id may not be declared by both the tool
and the tree. `{threads}` and `{cpus}` only fill the command: `hk` does not
limit a tool's threads.

Which templates a command may use:

- `run`: all of them;
- a config's `prepare`: all but `{input}` and `{output}`;
- a tool's `prepare`: `{artefact}`, `{artefact_dir}`, `{install}`, `{work}`
  and the tool's resources;
- a tool's `version_cmd`: the same without `{work}`;
- a converter's `run`: `{artefact}`, `{artefact_dir}`, its resources,
  `{input}`, `{output}`, `{work}` (the output directory) and `{threads}`
  (always 1); its `version_cmd`: the first three.

### What may start

The program (the first token, or the first after a launcher and its options)
is a hashed file of the repository, a path under `{install}`, or the launcher
itself followed by one of these. A hashed file is an artefact, a resource, the
tool's `wrapper`, or a file in the `protocol_files` of every analysis that runs
the command. Every repository path a command names must be hashed, whether or
not it is the program.

A launcher is a name on `PATH` listed in `[project.launchers]` with the options
it may take before its program. Both the name and the options come from this
table; anything else needs a hashed wrapper script.

| launcher | options |
|---|---|
| `python3`, `python3.N`, `pypy3` | `-I -E -s -S -u -B -O -OO` |
| `java` (needs `-jar`, or a `.java` file) | `-jar`, `-Xmx<n>`, `-Xms<n>`, `-Xss<n>`, `-XX:[+-]Name`, `-XX:Name=<n>` |
| `Rscript` | `--vanilla --no-save --no-restore --no-environ --no-site-file --no-init-file` |
| `bash`, `sh`, `zsh` | `--norc --noprofile -e -u` |
| `perl`, `ruby`, `node`, `php` | none |

### Paths

A path is written the one way there is to write it: no `//`, `/./`, `..` or
trailing slash, and not through a link. Also refused: a list of paths (`:`,
`;`, `,`), arguments read from a file (`@file`), a `file:` URL, a path in an
option's name, a value attached to a short option, the whole repository, and a
bare file name with a script or data suffix that is not there.

### Environment

A tool, `prepare`, conversion or `version_cmd` process is given `PATH`,
`HOME`, `TMPDIR`, `LANG`, `LC_ALL`, `LC_CTYPE`, `TZ`, the caller's values of
the names in `env_pass`, and `PYTHONDONTWRITEBYTECODE=1`. Converters get
`[project] env_pass` only. The standard input of each is empty.

`env_pass` refuses what is not a variable name; `PATH`, `HOME` and `TMPDIR`,
which are passed already; names that load code (`BASH_ENV`, `ENV`,
`PYTHONPATH`, `PYTHONSTARTUP`, `PYTHONHOME`, `PYTHONUSERBASE`, `PERL5OPT`,
`PERL5LIB`, `PERL5DB`, `RUBYOPT`, `RUBYLIB`, `NODE_OPTIONS`, `NODE_PATH`,
`JAVA_TOOL_OPTIONS`, `_JAVA_OPTIONS`, `JDK_JAVA_OPTIONS`, `CLASSPATH`,
`R_PROFILE`, `R_PROFILE_USER`, `R_ENVIRON`, `R_ENVIRON_USER`, `R_LIBS`,
`R_LIBS_USER`, `R_LIBS_SITE`, `LUA_INIT`, `LUA_INIT_*`); and names beginning
`LD_` or `DYLD_`, except `LD_LIBRARY_PATH` and `DYLD_LIBRARY_PATH`
(Q: From the branch review). `run.json` lists every name, and the values of
`PATH`, `LD_LIBRARY_PATH`, `DYLD_LIBRARY_PATH`, `JAVA_HOME` and
`CONDA_PREFIX`.

## 4. Preparation, installs and working directories

### `prepare`

A config's own `prepare` replaces its tool's. A tool's `prepare` runs once for
all the tool's configs that have none of their own, in
`work/tool-<tool>`; a config's runs in `work/config-<config>`. These are under
the results directory, or in temporary storage when calls may not be kept
(section 5). `{work}` names that directory. It is the working directory of
`prepare` with or without an install, and the time limit is the tool's
`timeout_s`. A failed `prepare` makes every run that needs it a failed run.
`prepare` is timed and reported apart from the runs.

Refused (Q: What a tool's prepare installs from; A prepare into {work} with an
install):

- a tool's `prepare` that names `{threads}`, `{cpus}`, `{tree}` or a config
  value;
- a `prepare` that names `{work}` in a config that uses `{install}` in `run`,
  `prepare` or `version_cmd`;
- at the run, for a config with an install, a `prepare` that names a repository
  directory which neither the artefacts nor the resources in the install's key
  hold.

### `{install}`

The directory is `<cache>/harnesskit/install/<artefact>-<how>`, where `<cache>`
is `$XDG_CACHE_HOME` or `~/.cache`. `<artefact>` is the first 16 characters of
the tool artefact's declared hash. `<how>` hashes:

- the `prepare` command as declared;
- whether prepare ran with the network cut: this machine can cut it and the
  tool does not declare `prepare_network`;
- the digests of the tool's artefact and resources, and of the tree's when the
  config has its own `prepare`;
- the hashes of the repository files the command names;
- for a config's own `prepare`, its `values`, and `threads` and `cpus` where
  the command names them.

`prepare` runs once per directory. Afterwards the kit writes a manifest of
every file and link in it, and the record of the step, beside the directory.
A later run verifies the manifest and reuses both, so the preparation time it
reports is that of the run that installed. A directory left by a failed or
unfinished install is renamed, never removed. A directory that no longer
verifies refuses the run. A link to a directory outside the install is
refused. Each record carries the manifest's hash as `install_sha256`, and the
results keep a copy of the manifest.

### Working directory of a run

Every repetition of every configuration starts in a new, empty directory. With
`cwd = "{artefact_dir}"` it starts in a new directory that links to the
verified files under the artefact's directory and to nothing else there; the
tool's `version_cmd` does the same. The `{work}` directory is checked after
every repetition by stat stamp and digest, and a run that changed it refuses
the whole `bench run` (Q: Runner).

## 5. Runs (`hk bench run`)

The runs are the configs of the analysis whose tool has `status = "run"`, in
the order: every first repetition, then every second, and so on. The results
directory must not exist. For a dataset that is not `public` it must not be
inside the repository. Sample ids are the non-empty lines of the dataset's
`samples` file; they must differ from each other and follow the rule for ids
(section 2).

### Before anything is executed

Both kinds of run refuse when `bench check` finds a problem; when an artefact,
resource or input file is not as declared; when a parser or mapping cannot be
imported; or when the machine has fewer usable CPUs than a config's `cpus`.

A scored run also refuses when:

- a placeholder remains;
- there is no lock, or the latest lock of the analysis does not verify
  (section 8), with the whole method log, so an entry added for the analysis
  since the lock refuses;
- the commit that added the lock is not on a tracking branch of
  `[project] remote` as last fetched, or the lock file differs from it;
- a tracked file differs from `HEAD`, or an untracked file that is not ignored
  exists, other than a new lock and `METHOD_LOG.md`;
- an untracked or ignored file is where hashed code could pick it up, or a
  link leads where nothing looks (see Limits);
- a script is not as locked;
- the results directory is inside the repository and not ignored;
- an `Explains` entry of the analysis already names a run in a results
  directory of this name: it would be taken to explain the new run;
- the subject's `version_cmd` output differs from the lock's.

`HEAD` is read once; the run fails if it moves (Q: Scored runs).

### During the run

Before each repetition a scored run repeats the lock, tree and stray-file
checks. The hashes of everything executed are recomputed after `prepare` and
conversion, after each batch process, after each repetition and at the end; a
change stops the run. A per-sample tool is checked between samples by stat
stamp, with a full check when one differs.

While project code is imported no bytecode cache is read or written. In a
scored run, `score`, `export` and `lock add`, a module of the project that is
loaded when an import ends and is in neither hash stops the command (Q: From
the branch review).

### Conversion

Each conversion of an input chain runs once per `bench run`, into
`inputs/<input>`, under the converter's `timeout_s` (default 24 hours). Its
result must match the input's manifest. A failed conversion stops the run.
`{input}` is the one file the input's manifest lists, or the manifest's
directory when it lists several (for a converted input, the output directory).
A per-sample tool is given the file `sample_files` names for each sample
(sample id, tab, file), which the manifest must list.

### Pilots

`--pilot` needs no lock and no clean tree. On a dataset with
`pilot_only = true` it keeps what a scored run keeps. On any other it keeps
status, counts, flags, time and memory, and discards calls and outputs. A pilot
is marked and is never scored or exported. `pilot_only` does not stop a scored
run on that dataset.

A pilot runs without a `max_no_call`, since it is where the limit is chosen:
a config with none is not flagged for no-calls, `bench run` says so and prints
each run's no-call share, and `run.json` lists those configs as
`no_call_limit_missing`. `max_failed` applies as always.

### Results

    <results>/run.json
    <results>/runs/<nnn>-<config>-r<k>/record.json, calls.tsv, out/
    <results>/work/, inputs/, install/

`record.json` holds the config, tool, dataset and input manifest hash; the
artefact hash; the command (of the first process); the number of processes and
the exit status; the tool's version output; `threads`, `cpus` and what was
pinned; wall and CPU time, peak memory, how it was measured and whether it is
publishable; the status (`ok`, `failed`, `cannot-read`) and reason; row, call,
no-call and failed counts, and flags; the hash of `calls.tsv`; the install name
and hash; order, repetition and start time; the machine and its cores; the
network state, `isolated` (each kind of declared command the run went through:
`run`, `prepare`, `conversion`, `version_cmd`, and whether it ran with no
network) and `prepare_network`; `page_cache_dropped` (always false); whether it
is a pilot; the
harnesskit that made it (version and a digest of its source); and the protocol
hash, subject hash and lock commit.

`run.json` holds the analysis, harnesskit, lock, `head`,
`changed_since_lock`, the preparation and conversion steps with their times,
the launchers found (path and sha256), the environments, the network state and
which kinds of command were isolated, the ignored files excepted, the files
in no hash beside hashed ones (`unhashed_beside_hashed`, below), the count of
samples that differ between repetitions of stochastic tools, and the numbers of
runs, failures and flags.

`unhashed_beside_hashed` names what a tool may have left for itself: a cache
beside its table, an index beside an input. It lists the entries directly in
the folder of a hashed file that git does not track and no hash holds, where
a hashed file is a declared artefact or resource, a manifest of a dataset or
input, or a file such a manifest lists. `at_start` holds those there when the
run began; `appeared` holds each that came later, with the run after which it
was first seen. A directory is named with a slash and not looked into. The
terminal warns of both and the export carries the record. The run named is
the one after which the file was first seen: that run's `prepare`, conversion
or `version_cmd` may have left it. The record itself refuses and flags
nothing, since `hk` does not know whether the file was read; the other checks
on such files stand (section 13). Where the project is
in no git repository the value is null.

The subject's version is the one the lock holds, except where its
`version_cmd` needs `{install}`. Any other tool's `version_cmd` is run and its
output recorded; a failure is recorded and does not stop the run.

The command exits 1 when a run failed. A flagged or `cannot-read` run does not
make it fail.

## 6. Parsed calls

The parser is `module:function`, a source file under the project root or
`src/`. `parser(output_path)` returns one
`(sample id, "call" | "no-call" | "failed", call or None)` per sample: a call
is a non-empty string, and only for `"call"`. The ids must be exactly the
sample list; a missing or repeated id is named and an unknown one is only
counted.

A sample id or call may hold no tab and no line break of any kind that
`str.splitlines` breaks at. The reason never quotes the call, and names the
sample only if it is declared (Q: Export).

A run fails when the tool exits non-zero, times out, writes no output, or its
parser raises or returns rows that are not accepted. A parser's exception is
reported by its type only. For a per-sample tool, a crash, timeout or missing
output makes that sample `failed`; a parser that raises or returns another id
fails the run, as does every sample failing.

A tool may declare `cannot_read_exit`, exit codes from 1 to 255 by which it
rejects an input outright. Such a run is `cannot-read`, which is not a failure;
per sample, only when every sample is rejected.

A run is flagged when its share of no-calls exceeds `max_no_call` or its share
of failed samples exceeds `max_failed` (unset: 0). The config's limit overrides
the analysis's.

## 7. Measurement and network

On Linux, where `systemd-run --user --scope` works, each process runs in its
own control group and the peak is the group's `memory.peak`, which covers the
process tree (method `cgroup-v2`, publishable when the peak was read). CPU time
is the child's resource usage. Elsewhere, and on macOS, the method is
`largest-process`: the largest single process, never publishable. A process
runs in its own process group, which is killed when it ends or times out. A
program named `docker` or `podman` is not started, and the run fails: what a
daemon does cannot be measured.

With `cpus = N` a config is held to the first N usable CPUs with `taskset`, on
Linux; otherwise the record says `not pinned`.

Where `unshare -rn` works, on Linux, every command a project declares runs
behind it: tools, `prepare`, converters and each `version_cmd`. Elsewhere the
run records `network not isolated` and `bench run` says why. A tool with
`prepare_network = true` has its `prepare`, and nothing else, run with the
network, even where isolation is required; `run.json`, each record and the
export say so. The `network` line of `run.json` and `export.json` then reads,
for example, `isolated; prepare of subject had the network`. Parsers and
mappings are imported into `hk` and are not isolated.

With `require_network_isolation`, a scored run is refused before anything
runs when the machine cannot isolate, as is an export of a run that was not
isolated. `lock add` and `lock verify --run-version-cmd` are refused in that
case only when they have a `version_cmd` to run.

Runs may differ in their `isolated` maps: a tool with `prepare_network` differs
from one without. The export carries each run's map and refuses a run that
records none. Only with `require_network_isolation` does a difference stop it:
then every command of every run must have been cut, except a `prepare` whose
tool declares `prepare_network`.

## 8. The lock

### What it holds

`hk lock add <analysis>` writes `harness/locks/<analysis>.json`, then
`<analysis>.2.json` and so on. A lock file is never overwritten. It records the
analysis, sequence, time, the numbers of the analysis's method-log entries
(`Explains` entries left out), two
hashes with their parts, and which project files scoring imports under each.

The **protocol** hash covers:

- `bench.toml` as parsed data, so comments and layout do not count, without the
  subject's `artefact`, `version` and `version_cmd` and without any
  `terms_state` (Q: Owner ruling: terms_state);
- `truth.toml`, and every truth's pairs and labels files;
- the analysis's `protocol_files`;
- every dataset's manifest, samples and pairs files, and every input's manifest
  and sample-file table;
- the trees' differences files, the run tools' wrappers, and artefact and
  resource manifests (not the subject artefact's own);
- the source files of the parsers and mappings;
- every tracked `.py`, `.pyc`, `.pyd` and `.so` file under `protocol_code`;
- the declared hashes of every tree, competitor, converter and resource, the
  subject's resources included;
- the text of the analysis's method-log entries, except those with an
  `Explains` field (section 11).

The **subject** hash covers the subject's id, version, `version_cmd`, the hash
of its artefact, and `repository_code`: every other tracked file of those four
suffixes anywhere in the repository. So every tracked importable file is in one
of the two hashes (Q: From the branch review), unless the project lists it:

`[project] not_subject_code` names files and directories inside the project
whose tracked code is no part of the subject: a test tree, or the
whole source tree where the subject is a released package and not the
checkout. The second is sound only where every config runs the subject
from a hashed artefact (section 13). That code is in neither hash, so adding or changing it leaves a lock
standing, and so does deleting it. `lock add` refuses a listed path that
matches no tracked code file; `lock add --subject` does not look. What the
protocol holds stays held though listed, a declared artefact or resource
included, and is not named as left out. The lock names the
paths and the files left out, as `not_subject_code`, outside both hashes. The
list is in `bench.toml`, so changing it is a protocol change. Scoring may not
import a file left out: `lock add`, a scored run, `score` and `export` refuse a
loaded module of the project that is in neither hash, as before. A changed
code file that is left out is still listed in `changed_since_lock`, and
`strict_tree` does not refuse it. Only code is left out: any other file below
a listed directory, a table a parser could read for one, is treated as it
always was.

The version is the output of `version_cmd` (run at `lock add`, 60 s limit; a
non-zero exit or no output refuses), or the declared `version` when there is no
command or it needs `{install}`.

### Refusals of `lock add`

It refuses when `bench check` finds a problem or placeholder; `log check`
fails; there is no `remote`; the analysis is not declared; a protocol file is
missing, untracked or has uncommitted changes (`METHOD_LOG.md` included); the
subject's artefact or a resource of it is not as declared; an untracked
importable file or bad link could be imported; a parser or mapping of the
analysis cannot be imported, or imports a project file in neither hash;
`scoring_code_frozen` is set and scoring imports a file in the subject hash; or
there is no method-log entry for the analysis.

For an analysis with `scoring_trees` it also refuses what scoring would refuse
in the declaration: a truth that does not fit (section 9), no truth named in
the method log, or no `canary_conflict_floor` (Q: Export).

For any analysis it refuses a criterion of which no comparison could ever be
met on the truths the method log names (section 2, `hk bench check`): for
each other tool, the measure or a guard could never be compared. Where only
some comparisons could never be made it writes the lock and warns: the
criterion as a whole will read "cannot be evaluated" or "not met", and
`by_competitor` carries the verdict against each other tool (section 10).
`lock add --subject` does not make this check: the protocol is the one already
locked, and a project locked before the check must still be able to follow a
change to its subject.

It warns of each file scoring imports that is in the subject hash, since a new
subject version can change how calls are parsed.

### Successors

A new lock takes the next number and needs a method-log entry for the analysis
that the previous lock did not have.

`lock add --subject` follows a change to the tool under test alone. It needs no
new entry, and refuses if the protocol hash differs from the last lock's; an
entry added for the analysis since then is such a difference. Results made
under the earlier subject are stale.

### `lock verify`

It recomputes both hashes for the latest lock, or the numbered one, with the
whole method log, and prints `ok`, or `differs:` with `protocol only`,
`subject only` or `protocol and subject` and each difference. It also prints
whether the lock is pushed, which does not change the exit code. `--rehash`
also recomputes every file of the data and artefact manifests and every
artefact and resource that is present.

It runs no command unless given `--run-version-cmd`; without it the version of
a subject with a `version_cmd` is `not checked`. With it, the command runs
only if its argv, the artefact, the
subject's code, the protocol and the subject's resources are as locked, and
every file the command names is verified (Q: Running version_cmd).

## 9. Truth and scoring (`hk bench score`)

### Which truths

The truths are those named in the `Truth` field of the method-log entries the
lock was made with. An entry added later adds no truth.

| kind | reported as |
|---|---|
| `independent-data` | accuracy |
| `pair-consistency` | error detection |
| `self-consistency` | consistency with its own call |
| `simulated` | accuracy on simulated data |
| `tool-made` | concordance |

A labels file is two tab-separated columns, sample and node name; a pairs file
is two sample ids. Blank lines and `#` lines are skipped. A file with no rows,
or a sample labelled twice, is refused.

A truth applies to the configs whose input is of its dataset; a pair truth
compares two samples' calls from one config. A self-consistency truth applies
to its `config_pairs`, whose two configs may be on different datasets: column 1
is the reduced side and column 2 the full side, and repetition k of one is
compared with repetition k of the other, cycling.

Every sample id a truth file names must be in the sample list of the dataset on
its side, and some config of the analysis must use every truth the log names;
both configs of a pair must be configs of the analysis. The message names the
truth, sample, dataset, file and column. Analyses without scoring trees are not
checked.

### What must hold first

Scoring refuses pilot results, results of another analysis, missing or added
runs, a changed `calls.tsv`, and missing repetitions; a protocol or subject
that differs from the latest lock of the analysis (compared with the locked log
entries, so later entries do not count); runs made under other hashes; an
untracked importable file; a problem or placeholder in the declarations; and
calls that differ between repetitions of a tool
not declared `stochastic`. A config that could read its input in some
repetitions only is refused. A config that could read it in none is listed and
not scored.

### Relations

Each scoring tree's `mapping(tree_path)` returns
`(parent map, name -> node or None)`, and may add `node -> number`, an
alternative measure of detail. Calls are never compared as names.

- Against a truth node: exact, deeper, shallower, conflict, no call,
  unplaceable, failed.
- Between two calls: same, above, below, conflict, no call, unplaceable,
  failed. `above` means the first call is an ancestor of the second.

A unit is a sample or a pair. A truth label the tree cannot place is counted as
`truth_unplaceable` and is not a unit. Detail is the mean depth of the placed
calls, reported beside every count. With several scoring trees the results are
given on each, with the number of units whose relation differs between two.

### Canaries

Before any relation is computed:

- for each tool with an `ok` run, a copy of one output is damaged: a batch
  output is cut to half its bytes, or one sample's output is removed. The
  parser must raise or return ids that do not match (batch), or raise, return
  nothing or say `failed` (per sample);
- for each truth and scoring tree, labels or partners are shuffled among the
  samples, and the share of conflicts among the placed units must be above the
  analysis's `canary_conflict_floor`. The first repetition of the primary
  configs is pooled (all the config pairs for self-consistency). The shuffle
  sorts by label
  or partner's call and turns that list by half, so it is repeatable (Q:
  Scoring).

`hk bench score` prints the counts and writes nothing. For each truth and
scoring tree it also prints what the shuffle showed, and the export carries it
as `shuffle_check`: the conflict share, the conflicts and the units compared,
and the floor.

## 10. Export (`hk bench export`)

### Refusals

Export uses the latest lock of the analysis, and scores again. It refuses, and
writes nothing, when:

- anything in section 9 refuses;
- the runs were not all made by one harnesskit source;
- a run failed;
- isolation is required and a run was not isolated, or had the network for a
  command other than a declared `prepare`;
- a run records no `isolated` map;
- anything it touches (tool, tree, scoring tree, converter) is
  `approval-pending`;
- a run is flagged and no `Explains` entry of the analysis names it as
  `<results>/<run>`, the results directory's name and the run's (for example
  `results/003-other-r1`), exactly; `log check` must pass when a run is
  flagged;
- the lock does not verify with every data file and artefact rehashed;
- the run's lock commit is not in the repository;
- `strict_tree` is set and a tracked file in neither hash has changed, other
  than code left out by `not_subject_code`;
- a truth and tree with units had no shuffle canary;
- the runs of one config differ in platform or `install_sha256`;
- `--main` names a config that is absent or secondary;
- the output directory exists.

`terms_state` is read from `bench.toml` as it is then, since no lock holds it
(Q: Owner ruling: terms_state).

### Contents

`export.json` and the tables `accuracy.tsv`, `performance.tsv`,
`secondary-accuracy.tsv`, `secondary-performance.tsv`, `criteria.tsv`,
`excluded.tsv`, `trees.tsv`, `cannot-read.tsv`. The main tables hold primary
configs and the secondary ones the rest.

An accuracy row is one config, truth, tree and repetition: `n`, a count per
relation, detail, and the `conflict` and `exact` shares of `n` with Wilson 95%
intervals. A performance row is one config: median wall and CPU time with
minimum and maximum; conversion, whole-route and `prepare` times; and peak
memory in MiB, left out and named under `not_published` unless every
repetition's figure is publishable.

`export.json` also carries the analysis and its `inclusion_rule`; the
harnesskit that made the runs and the one that exported; the results
directory's name, the run's start and the other scored results of the same
hashes in its parent directory; the lock, its commit, `head` and the two
hashes; `changed_since_lock`; per config, its platform (operating system,
kernel release, architecture) and each run's `install_sha256`; the network
states, and per run `isolation`: its `isolated` map and `prepare_network`; launchers; artefact hashes; the criteria; `shuffle_check`; each truth with what it is
reported as, `cannot_show`, `labels_made_by`, `shares` and `shares_reason`;
relation changes and disagreement between repetitions; excluded tools with
reasons; `not_run`; adapted trees with the text of `differences` or
`differences_unknown`; flagged runs with the number and full text of the entry
that explains each; `cannot-read` configs; and the `terms_state` of everything
touched.

`not_run` lists tools declared `run` with no config in the analysis. They are
in no table or comparison; they also appear in `excluded.tsv` and on the
terminal (Q: Export).

The terminal shows each verdict, the `not_run` tools, and warnings for
`changed_since_lock` and for other scored results.

### Verdicts

A criterion is judged on every truth that yields its measure
(`pair-conflicts` from consistency kinds; `conflicts` and `exact` from the
others; the rest from any), per truth, tree and repetition. Fewer repetitions
of `b` are used again in turn. `subject-vs-each` compares the primary of each
variant of the subject with each other tool's primary, on the same dataset:
the same input, else the same tree, else the only one. A variant with a
primary anywhere in the analysis is owed that comparison against every such
rival: where it has no single primary on the rival's dataset, the comparison
cannot be evaluated and names the variant, so a variant run on fewer datasets
than the rivals belongs in an analysis of its own. `exact` and `detail` are better higher, the rest
lower. Times and memory are compared as medians per config, of the runs alone.

`not-worse` requires `a` to be no worse than `b`; with a test, it fails only
when `a` is observed worse and p < alpha. `within-margin` is relative to `b`:
`a <= b * (1 + margin)`, or `a >= b * (1 - margin)` where higher is better.
Each guard must also be not worse, with the same test where it is a count.

`better` requires `a` to be observed better than `b` and the test to say so.
A criterion often holds several such tests, one per variant, rival, truth and
tree, and the more there are the likelier one passes by chance; so they are
judged together by Holm's method (Holm 1979, Scand. J. Statist. 6:65), which
the criterion must name: `correction = "holm"`. With m tests, the smallest p
must be at most alpha / m, the next at most alpha / (m - 1), and so on; from
the first that is not, none is met. The m tests are the comparisons on the
criterion's own measure: each variant, `a`, `b`, truth and tree once.
Repetitions are one test, taken at their largest p, and not better where any
repetition was not observed better. Where one repetition could not be tested
and the others could still pass, the comparison cannot be evaluated
("another repetition could not be tested"). A comparison that could not be
made at all (an input a tool cannot read, no single primary, no truth for
both) counts as one test, whatever truths and trees it would have covered.
Guards are not among them: a guard is `not-worse`, and may not name the
criterion's own measure. Each comparison of the family reports `family` (m),
and `holm_alpha`, the level it was held to, where it was tested. The test is
two-sided, so one test wrongly says "better" with a chance of at most
alpha / 2. One criterion
is one family: tests of different criteria are not corrected for each other.

`not-worse` takes no such correction, because there a smaller alpha is the
easier one to pass: it fails only when p < alpha. With 10 units worse and 2
better, p = 0.0386 fails at 0.05 and would pass at 0.025.

The verdict is the first of these that applies:

- `not met`: a comparison is not met;
- `cannot be evaluated: too few samples for this test`: the subject is observed
  worse and `2 / 2**n >= alpha`;
- `cannot be evaluated`: a comparison could not be made (no truth yields the
  measure, different samples or pairs, no common placed unit, a figure not
  measured or not publishable, no single primary of the subject, an input a
  tool cannot read), or there is none;
- `not shown worse (p = X, n = N)`: a tested `not-worse` criterion, with the
  smallest p of its comparisons;
- `met (largest p = X, n = N; Holm over M)`: a `better` criterion;
- `met`.

A guard observed worse that passes on its test is appended to `met` or
`not shown worse` as `; <measure> not shown worse (p = X, n = N)`
(Q: A guard observed worse).

A criterion on `detail` compares both means over the units both sides placed,
and reports `n`, `a_only_placed` and `b_only_placed` (Q: Export).

A conflict takes two placed calls. A comparison on `conflicts` or
`pair-conflicts` in which no unit was placed by both sides cannot be
evaluated: a tool with nothing placed has no conflicts, and that is neither a
win nor a loss for the other side. The other counted measures are compared as
before, since there the unplaced units are what is counted. Every counted
comparison reports `a_placed`, `b_placed` and `both_placed` beside `n`. No
share of placed units is required: one unit placed by both is compared.

Each criterion also carries `by_competitor`, the verdict against each `b`
alone, so that one comparison that cannot be evaluated does not hide what was
found against the others. The terminal shows them when there is more than one.

A `subject-vs-each` criterion also carries `by_variant`: for each variant of
the subject, its verdict and its own `by_competitor`; each of its comparisons
names its `variant`. The criterion's verdict
is over all of them, so it is met only where every variant meets it: a variant
that fails is never hidden behind one that passes. `configurations` gives each
config's `variant`, and the main tables hold every variant's primary.

## 11. Method log (`hk log check`)

`METHOD_LOG.md`, numbered entries:

    ## 1. <title> (2026-12-28)
    **Analysis:** <analysis id>
    **Plan:**
    **Now:**
    **Reason:**
    **Known before the change:**
    **Truth:** <truth ids, comma-separated, or none>
    **Pass mark:**
    **After a result:** yes | no

`log check` requires every field once and filled, numbers from 1 in steps of 1,
dates that do not go back, and analysis and truth ids that exist. Text in code
fences is not read as headings or fields. `Pass mark` is prose: the export
judges the criteria of `bench.toml`, not this field. A lock names its entries
by number, so `lock verify`, a scored run, `score` and `export` refuse a log
with two entries of one number.

### Dropping a truth

An entry may carry one more field:

    **Drops truth:** <truth ids, comma-separated>

It takes away truths that an earlier entry of the same analysis named: from
the lock that holds this entry on, they are not scored for the analysis. An
entry no lock holds drops nothing, so a drop needs a new lock (section 8) and
the runs made again under it. A later entry may name the truth again. `log
check` requires each id to be one an earlier entry of the analysis named and
none has dropped since, and not to be in the entry's own `Truth`. The export
lists each drop that stands as `dropped_truths`, with the entry's number and
what it says of `After a result`, which `hk` does not check.

### Explaining a flagged run

Another field is optional:

    **Explains:** results/003-other-r1, results/006-other-r2

An entry that has it is an explanation. No lock holds it: it is not in the
protocol hash and its number is not in a lock's entries. So it can be added
after a run without making the lock or `lock add --subject` refuse, it cannot
be the new entry a full re-lock needs, and it names no truth. `log check`
requires `Truth: none`, `Pass mark: none` and no `Drops truth`, and each name to be
`<results>/<run>`: one directory name (without a comma) and a run's name,
`<nnn>-<config>-r<k>`. Adding the field to an entry a lock already numbers is a
difference from that lock.

Prose in an explanation is held by no lock. It cannot change what `hk` does;
export carries its text (Q: A field that explains flagged runs).

## 12. Moved calls (`hk calls diff`)

It compares two `.tsv` or `.csv` tables by the `--key` column and prints
"N calls, M differ" and the rows that differ. Both must have the same keys and,
apart from `--ignore`, the same columns. Exit 0 when none differ, 1 when some
do, 2 for a malformed table or different keys. With `--expect` (one key per
line, `#` comments) it exits 0 only when the moved keys are exactly those.

## 13. Limits

The limits as `README.md` states them, word for word.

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

## 14. What it does not do

- Launchers are found on `PATH` and recorded (path and sha256). They are not
  locked.
- A hashed wrapper script may itself start programs. Those are not recorded.
- What a parser or a mapping imports from outside the repository is not looked
  at.

- It does not judge a method or review code.
- It cannot stop someone with write access to the remote from rewriting it.
- It does not turn a tool's own output into truth.
- It does not make a hostile branch safe to benchmark.

## Not in 0.1

Designed or mentioned in earlier drafts, and not built:

- pin labels (`harness/pins.toml`, `# hk-pin:` comments) and any check of
  expected values in a project's tests (F7);
- a per-test unmutated control for mutation gates (F9);
- session hook scripts and `harness/constraints.md` (F10);
- `hk ci wait`;
- `--fetch`, or any other network use by `hk`;
- a check that every tracked data file has a source and checksum;
- a sealed held-out set run only at a release gate;
- a check that a project's tables and text are generated from the export;
- running or requiring a project's parser fixture tests;
- dropping the page cache before a run;
- a count of the differences between adapted trees (the export carries the
  file's text);
- any use of `ranked_output`, `runtime`, `depths` or `seeds` (each is warned
  of);
- a margin relative to the best tool (it is relative to `b`).
