# Questions about SPEC.md

Choices made while building 0.1: what was unclear, what was chosen, why.

## Lock

- Decided: the subject's `version_cmd` is a subject change only; any other tool's is a protocol change.
- The subject's artefact hash is computed from the file, and `add` requires it to equal the declared one. The subject artefact need not be tracked by git.
- Parser source: the module's own file, under the root or `src/`; what it imports is in the subject hash as `repository_code` unless the protocol holds it.
- `bench.toml` is hashed as data, so comments and layout do not change the hash.
- `add --subject` takes `<analysis>` or the next `<analysis>.<n>`. It does not refuse a successor whose subject is unchanged.
- `lock verify <analysis>` picks the latest lock; `.1` is the first. Analysis ids take no `.` (below, "Ids that become file names").
- Pushed (decided): only tracking branches of `[project] remote` count. `bench check` does not require the key; `lock add` and scored runs do.

## Running `version_cmd` (section 2; what draft 3 leaves unsaid)

`version_cmd` comes from `bench.toml`, so running it in someone else's checkout runs their code. Behaviour now:

- `version_cmd` is an argv list run without a shell, with a 60 s limit. `lock add` and `verify --run-version-cmd` run only the subject's. A scored run also runs every other run tool's and converter's, after their files are checked (ruled), and records the output; a failure is recorded, not fatal, and the export does not refuse it.
- `lock add` hashes the artefact first. It runs the command only after every protocol file (including `bench.toml`) is committed and the artefact's sha256 equals the declared one. The lock records the argv. `--subject` compares the protocol hash before running anything.
- `lock verify` does not run it. It compares the argv and the artefact hash, prints `version: not checked`, and still exits 0 when those and the protocol match.
- `lock verify --run-version-cmd` refuses (exit 2, nothing run) when the argv or the artefact hash differs from the lock's.
- Limits: the lock is in the checkout too, so a branch whose lock, `bench.toml` and artefact agree will run its command under `lock add` or `--run-version-cmd`. The comparison catches drift, not a hostile branch; use either only on code you trust. A command that runs a script not listed in `protocol_files` is not covered by either hash.
- A scored run runs the subject's only through `lock verify`'s check (or, for one under `{install}`, after `prepare`).

## Schema 3.1

- "A string that is empty is a placeholder" contradicts the SPEC's truth example. Chosen: an empty `shares_reason` or `pairs` is not one.
- The hashed-path rule also covers `version_cmd`, `made_by` and config values. A bare name with a script or data suffix that is not there is refused as unclassifiable (ruled); the suffix list is in `tokens.py`.
- A tree artefact named literally also counts as hashed. A tool with no config has its `run` templates unchecked.
- `protocol_files` must be listed by every analysis that runs the command.

## Declarations

- Primaries (ruled): at least one per (tool, input, analysis) and at most one per tree within it. Triples with no config are not reported.
- `adapted_from` and `derived_from` must name a declared tree and dataset. Why: the export needs both files of an adaptation; a misspelt name would declare nothing.
- `max_no_call` must be set on the config or every analysis it lists (since 0.2, not for a pilot). An unset `max_failed` means none may fail. Both may be analysis defaults (section 4).
- `tree`, `threads` and `repetitions` are required on every config. `values` keys are free.

## Draft 3.2

- Criterion measures: pair-conflicts, conflicts, exact, no-call, unplaceable, failed (counted per sample or pair; may use `test`), detail, wall_s, cpu_s, peak_mb. A criterion has no `truth` key: it is judged on every truth that yields the measure.
- `[[converter]]` optional keys: runtime, version_cmd, timeout_s (default 24 h), resources, terms_state. `{threads}` is 1.
- A converter writes into the `{output}` directory the files its input's manifest lists; `{input}` is the source input's file, or its directory when it lists several.
- A truth entry may name `labels` (sample, tab, node name) and `dataset`; scoring needs them and `bench check` does not.
- A tree used for scoring needs `mapping`; `bench check` says so.
- `{install}` is `<cache>/harnesskit/install/<artefact hash>-<hash of the prepare command, values and files it names>`, so two ways of preparing one artefact do not share a directory. `prepare` runs once; later runs verify the recorded manifest. A failed or unfinished directory is renamed, not removed. The record sits beside the directory, so it guards against drift, not against someone who can write to the cache.
- A `version_cmd` under `{install}` cannot run at `lock add` or `lock verify`; the lock stores the declared `version` (or none) and the run records the output.
- `scoring_trees` may be empty or absent (a speed analysis has none).
- "Files named exist" covers manifests, sample lists, pairs, sample-file tables, differences, wrappers and `protocol_files`, not artefacts, which are often untracked and large.
- `differences` without `adapted_from` is accepted.
- A string that begins with "TODO" is a placeholder everywhere, `terms` included; "TODO" later in a string is not.
- `depths` are numbers of 0 or more, `seeds` whole numbers.
- A tool's `run`, `output`, `runtime` and `ranked_output` are read but not required. The run task defines their rules.

## Runner (sections 3 and 4)

- Working directory. Chosen: a work directory per tool (per config if it has its own `prepare`), inside the results, or in a temporary directory when calls may not be kept. Repository paths in commands are made absolute. `{work}` names it (ruled); `{output}` is only the tool's output.
- A directory artefact's manifest lists paths relative to the directory; a file it does not list is a mismatch. Children run with `PYTHONDONTWRITEBYTECODE` so a Python tool does not add files to its own artefact.
- Input conversion. `made_by` is `"as published"` or the id of a `[[converter]]`, which is run; its files must then match the input manifest.
- `{input}` is the manifest's file when it lists one, else the manifest's directory; per sample, the file `sample_files` names. Per-sample `{output}` is named by the sample id.
- Parser contract: `parser(path)` returns `(sample id, status, call)` rows.
- Per-sample: a crash, timeout or missing output makes that sample "failed"; a parser that raises or returns another id fails the run; all samples failing fails the run.
- Superseded by the pilot ruling below: a pilot that may not keep calls still keeps counts and flags. Placeholders block a pilot only where the run would use them.
- A flagged run exits 0: it did not fail, and the export is what refuses it.
- A config whose tool has no `run` is refused; `bench check` does not require `run`.
- Run order: every first repetition, then every second. The page cache is never dropped; the record says so.
- Network isolation also wraps `prepare` and conversion. A `prepare` that must download cannot run on Linux.
- The cgroup peak includes the small Python shim that reads it.
- Version output: the subject's is the one `lock verify` compared, except under `{install}`.

## Commands that may be executed

- One pipeline (ruled) for `bench check`, the lock and the run: fill every template, classify the result, execute exactly that list. A relative repository path is made absolute before the final classification.
- At check time `{input}`, `{output}`, `{work}` and `{install}` are stand-ins. They may only begin a token or an option's value, so that what follows is known to be inside a place the kit makes; only `{install}` may hold a program.
- `{artefact_dir}` is the declared artefact's own directory (the directory itself for a directory artefact), not the mirror a tool with `cwd` starts in. A file named under it must be hashed. `{cpus}` with no `cpus` declared refuses.
- Launchers and their options (ruled) come from the table in `launchers.py`. `java` needs `-jar` before its program unless that is a `.java` file, since anything else is a class name looked up on the class path.
- Hashed file: an artefact (tool, tree, converter), a resource, a wrapper, or a listed protocol file (so `python3 tools/prepare.py` is the ordinary way to declare a step). A program is never an option or an option's value.
- Launchers are recognised by name and found on PATH. `run.json` records the path and sha256 used; neither is locked.
- A command also refuses: lists of paths, `@file`, `file:` URLs, relative `..`, paths in an option's name, values attached to short options, symlinks leading outside, and a bare file name that does not exist ("cannot be classified"). Arguments after the program that the kit cannot read as paths are the program's own.
- "Declare everything else it needs" (cwd) is not something `bench check` can test for a single-file artefact; the mirror holds only verified files, so a missing declaration shows as the tool failing.

## Logs and directories

- Logs of tool, prepare and conversion processes are deleted for datasets that are not public (the option taken; they are not moved elsewhere).
- `[project] ignore_dirs`: paths below the project that the stray-file search skips. A directory that holds tracked files is searched even when the list names it.
- Every symlink found (ruled) must lead to a searched directory of the repository, or to a file in it that is tracked at the run's commit or hashed; an untracked link is still a stray.
- `..` is judged after substitution. `{work}` and `{install}` may be followed only by `/...`; `{input}` and `{output}` may also be extended (`{output}.vcf`).
- No `:`, `;` or `,` after a kit value, nor in a path that starts inside the repository and does not exist: it would hide a second path. Refused rather than split.
- The install key holds the digests of the tool and tree artefacts and every resource; a directory named in `prepare` must be inside one of them.
- What a command names (install key, hash set, lock check) is worked out from every declared value; a template without one is an error.

## Re-checks during a run

- Hashes are re-verified after prepare and conversion, after each tool process exits and before its output is parsed, and once more before `run.json` is written. This narrows the gap between check and use; it cannot close it, since a process could change a file and restore it between two checks.

## Pilots

- A pilot on a non-pilot dataset keeps counts by status, applies `max_no_call` and `max_failed`, and flags; it discards the calls. Since 0.2 a pilot runs with no `max_no_call` declared and then flags nothing for no-calls: it is the run the limit is chosen from. Its failure reasons may name samples that are missing or repeated. An unknown sample id is counted, not printed: a parser with its columns swapped would put calls there.

## Scored runs

- Ruled: the tree is clean against HEAD, the lock's commit is on the declared remote, and both recomputed hashes equal the lock's. Later commits that leave them unchanged are fine; `run.json` records `head` and `lock_commit`. Excepted: a lock not yet committed, `METHOD_LOG.md`, and ignored files away from hashed ones.
- HEAD is read once, when the run starts. The clean check and the tracked set come from that commit (not the index), and the run fails if HEAD moves.
- "The lock's commit an ancestor of HEAD" holds by construction: the commit is found by searching HEAD's history for the one that added the lock.
- Stray files. A directory holding a hashed file refuses any untracked or ignored file, at any depth. The project root and `src/` refuse their own such files. Everywhere else in the repository an untracked or ignored importable file (`.py`, `.pyc`, `.pyd`, `.so`, or a linked directory) refuses, packaged or not. Left out (ruled): `.git` and those in `[project] ignore_dirs`, never one that holds tracked files; a directory whose name is no identifier is searched like any other (round 18). `pyvenv.cfg` means nothing.
- The tree is checked before every repetition and after the last; hashes, HEAD and stray files after every batch process. Between samples (ruled): the same stray-file search, and a stat of each hashed file and its folder with a full check when one differs. A tracked file that is not under a hash, edited between samples, waits for the check after the repetition. Parser sources are hashed before every call; modules a parser imports are covered by the other checks only. Results inside the repository must be ignored by git.
- A tool's logs from a run that parsed, or that crashed, are kept unread: free text cannot be searched for an id nobody declared.

## Scoring

- The mapping is `function(tree artefact path)` returning `(parent map, name -> node or None)` and optionally a third `node -> number`, the declared alternative measure of detail.
- Truths used are those named in the `Truth` field of the analysis's log entries. A truth applies to the configurations whose input is of its dataset, except a self-consistency truth: its `config_pairs` name the configurations, its `dataset` selects none, and each column of its pairs file is checked against the dataset of that side's config (so a full run can be compared with one on a reduced-depth dataset). Labels and pairs files are two tab-separated columns, `#` comments.
- A sample a tool was never given is not a unit. `truthsets.named_by_log`, called by `lock add` and by scoring for an analysis with scoring trees, refuses a truth that no config of the analysis uses, a label or first-of-pair outside the first side's dataset, a second-of-pair outside the second's, and a self-consistency pair with one side outside the analysis. So one labels file shared by two datasets is refused, not filtered. An analysis with no scoring trees is not checked: nothing reads its truths' rows.
- Proportions are over all units, no-calls included; the canary's conflict share is over units where both sides could be placed. Detail is the mean depth of the placed calls of a unit (of both, for a pair).
- Shuffling sorts the samples by label (pairs: by the second sample's call) and turns that list's labels or partners by half, so it is repeatable, does not depend on the file's row order and changes as many as a shuffle can. The canary pools the primary configurations' first repetition, per truth and scoring tree.
- Canaries (ruled): a batch output is cut to half its bytes; for per-sample output one sample's output is removed, and the parser must raise, return nothing or say "failed".
- Calls differing between repetitions of a tool not declared stochastic stop the scoring.
- Self-consistency: repetition k of the reduced configuration is compared with repetition k of the full one, cycling.
- Scoring needs the current protocol to equal the locked one, since it imports the project's parsers and mappings. Method-log entries appended after the lock do not count; the locked entries must be unchanged.
- `calls.tsv` is checked against a hash in its run record. The records themselves are not signed.

## Export

- A memory figure not measured over a control group is left out (empty, and named in `not_published`); the export itself is not refused. A criterion on it "cannot be evaluated".
- "Stale" covers another protocol, an earlier subject hash, and subject files that differ from the lock.
- A flagged run is explained by an `Explains` entry (below, "A field that explains flagged runs").
- Approval-pending refuses the whole export, whichever configuration touches it: tool, tree, scoring tree or converter.
- Criteria (ruled), per truth, scoring tree and repetition: "met" needs every comparison met. subject-vs-each compares with each other tool's primary the subject's primary on the same dataset (same input, else same tree, else the only one). `not-worse` with a test is not met only when the subject is worse and p < alpha. `within-margin` is relative to `b`: `a <= b * (1 + margin)`, or `>=` with `1 - margin` where higher is better; the export says so (`margin_relative_to`). Guards are judged `not-worse`, with the same test where they are counts.
- Stochastic tools: no repetition is chosen as the headline; every one has its row and its comparisons.
- Times are medians over repetitions, with the minimum and maximum.

- A declared run tool with no config in the analysis is outside every verdict ("subject-vs-each" is each other tool's primary), and may be in use in another analysis, so it is not an unevaluable comparison. It is listed: `not_run` in `export.json`, rows in `excluded.tsv`, a line after the criteria.

- Comparing `detail` of two cells: both means over the units both sides placed (a relation not in "no call", "unplaceable", "failed"), so it is the sign of the mean paired difference. A pair with one placed call has that call's depth and is left out. `n`, `a_only_placed` and `b_only_placed` are in the row; with no common unit it cannot be evaluated. A single cell's `detail` is unchanged.

- A sample id or call holding a tab or anything `str.splitlines` breaks at fails the run: `calls.tsv` could not be read back. The reason never quotes the call, and names the sample only if it is in the dataset's list (an undeclared id may be another person's).

- A config may be the reduced side of one pair per truth (`bench check`): a criterion matches two configs' cells by truth, tree and repetition, so a second pair would be compared with the other config's first. Two truths can say it. Several reduced configs may share one full config. SPEC's comment "one [reduced, full] pair of configurations per tool" is not enforced: several depths of one tool are several pairs.

- `lock add` refuses, for an analysis with scoring trees, what scoring would refuse in the declaration: a truth that does not fit, no truth named in the method log, no `canary_conflict_floor`. Scoring still refuses them, for a lock made earlier.

- Ruled by the team lead, on my suggestion: a config pair whose second config's dataset is `derived_from` the first's (transitively) is written [full, reduced] and is refused by `bench check`, so by `lock add`; scoring runs the same check, so a lock made earlier with such a pair is not scored. Datasets with no derivation either way are accepted as before.

## Manifests, method log, relations, calls

- Manifest paths are relative to the manifest's own directory, as with `sha256sum -c`.
- The log's `Truth` field is split at commas; `none` means no id. Entry text is trimmed of trailing blank lines before hashing, so appending an entry does not change an earlier one.
- Pair mode lists no "unplaceable". Chosen: return it when either call is not in the tree. Why: neither "conflict" nor "no call" would be true. "One above the other" is two values, `above` and `below`.
- `calls diff`: `--key` is required; differing column sets, or an ignored column in neither table, are malformed input (exit 2).
- `--expect` file: one key per line, `#` comments; only which rows moved is compared, not what they moved to.
- Exit codes outside `calls diff`: 1 a check failed, 2 it could not run (this includes a refused `lock add`).

## Ruled for 3.2, not yet in SPEC.md (names and behaviour are mine to be overruled)

- `cwd` on a tool: `"{work}"` (default) or `"{artefact_dir}"`. The second is a fresh directory linking only to the verified files under the artefact's directory (ruled), for `run` and `version_cmd` alike. `bench check` does not try to require a manifest: it cannot know what else a single-file tool reads, so an undeclared file is simply absent and the tool fails on it.
- `cpus = N` on a config: on Linux with `taskset`, the first N CPUs the process may use; the record holds `cpus` and `pinned` (the list, or "not pinned"). Fewer usable CPUs than N refuses the run. Cgroup cpusets are not used.
- "Cannot read this input": the tool declares `cannot_read_exit = [codes]`; a run that exits with one has status `cannot-read`, which is not a failure. Per sample, the run is `cannot-read` only if every sample is rejected; one rejected sample is a failed sample. A configuration must be read in all repetitions or in none. It is left out of scoring and figures, listed in the export (`cannot-read.tsv`), and any criterion that needs it is "cannot be evaluated".
- Wall and CPU time: both are exported for runs, conversion, whole route and prepare, with minima and maxima for runs.
- `settings_source` was already required of every tool that runs, the subject included; a fixture now holds that.

- Tokens are judged as written (ruled): no `..` in any path, no separator anywhere after the repository's own path. Symlinks are still followed (`realpath`) to hash what the program opens.

## From the branch review

- `[[tool]] env` is gone from 0.1 (ruled); only `env_pass` names remain. Converters get the base variables and `[project] env_pass`.
- The child is started by `envshim.py`, a second shim: `cgshim.py` is only there under systemd, and `unshare` and `taskset` stand between it and the tool. It restores `LC_CTYPE`, which Python rewrites as it starts.
- `LD_LIBRARY_PATH`, `DYLD_LIBRARY_PATH`, `JAVA_HOME` and `CONDA_PREFIX` may be declared; their values are recorded.
- `bench check` is static (ruled); `--imports` imports the parsers and mappings. Imports are not watched (ruled): every tracked importable file is in one of the two hashes, `ignore_dirs` included.
- `export.json` carries the harnesskit that made the runs (`harnesskit`) and the one that exported (`exported_by`); only the runs have to agree with each other.

- "The project's results directory" (other runs under a lock) is declared
  nowhere: the parent of the exported results directory is searched.

## A guard observed worse

A guard passes when p >= alpha (above); the verdict names it. Decided here: it
is named after a tested `not-worse` verdict too, not only after "met", and
comparisons that read the same (two repetitions, say) are named once.

## What a tool's prepare installs from

`bench check` lets a tool-level `prepare` name no config value and no tree, so
neither is in its install key and the configs share one install. A tool-level
`prepare` that writes a directory of a tree's artefact out literally is now
refused: declare that directory as a resource of the tool.

## A prepare into {work} with an install

Ruled by the team lead (not by the owner): `bench check`, and so a run,
refuses a config that uses an install (its `run`, `prepare` or `version_cmd`
names `{install}`) and whose `prepare` names `{work}`, because a reused
install skips `prepare`. Keying on it and running it again would repeat the
install and distort prepare times. The lead's first condition, a `prepare`
that names both, missed the case where only `run` names `{install}`; that was
found by reproducing it, and the lead corrected the rule. A `prepare` that
writes relative to its working directory is not caught.

## Owner ruling: terms_state

Asked: "Should clearing a tree's licence terms leave finished results valid,
with the pending state checked only at export?" The owner answered "yes".

So `terms_state` (on a tool, tree or converter; no other table has it) is left
out of the protocol hash, and export reads it from bench.toml as it is then,
in both directions. Every other terms field stays hashed. This replaces the
SPEC's "until the state is changed, which is a protocol change with a log
entry" (section 1, "Terms with a condition"); SPEC.md is not edited.

## Ids that become file names

Ruled by the team lead: every id that reaches a file name matches one pattern,
checked by `bench check` (`ids.py`). Chosen here: 100 characters at most; sample
ids are held to the same pattern, at `bench check` and again where a run reads
them; an analysis id takes no `.` and starts with a letter or digit, because
`<analysis>.<n>` names a lock. Ruled: two ids of one kind, or two sample ids of
one dataset, that differ only in case are refused, since a filesystem that
ignores case gives them one file. The same id in two kinds is accepted.

## A field that explains flagged runs

Ruled by the team lead, on my design. Before it, the entry explaining a flagged
run was in the method-log hash like any other, so writing it made
`lock add --subject` refuse. An entry with `**Explains:** <results>/<run>` is
left out of `entries_text` and `entry_numbers`, and export reads only that
field, matched exactly (it replaces the rule that the entry hold
`<results>/<run>` anywhere). `log check` requires `Truth: none`, `Pass mark:
none` and names of the form a run can have. The limit: its prose is held by no
lock. It cannot change what `hk` does, and export carries the entry's text. A
results directory with a comma in its name cannot be named. A scored run is
refused (ruled) a results directory name that an explanation of its analysis
already uses. Runs that both exist before the explanation, in two directories
of one name, are not told apart.

## What each run's isolation map refuses

The team lead asked that the export carry each run's map and keep refusing a
mix of isolated and not-isolated runs, a mix being two runs whose maps differ.
Maps differ legitimately (one tool declares `prepare_network`, another does
not), and without `require_network_isolation` a mix was never refused, only
listed. Chosen: a difference is listed and named; it is refused only where
isolation is required and the command that had the network was not a declared
`prepare`.

## Tests written after their code

For the reviewer: where a test on this branch was not first seen failing on the behaviour it holds.

- `7da6762`: the time limit test passed at once; the timeout already existed.
- `0d7729b`: the lock tests failed only at import. Each new lock check was then disabled in a scratch copy and its test failed.
- `23c6655`: the self-consistency test and the two canary-layout tests were added after the code.
- `f986357`: the end-to-end tests were written after the code they exercise.
- `ed716cc`: the subject's `settings_source` test holds behaviour that already existed.
- `9962aac`: the linked-directory, force-added-file and missing-output tests hold existing behaviour; the per-sample case of the undeclared-id test was added after.
- `a635441`: the argv and token tests were seen failing only at import. Of the cleantree and log tests, run against the old code afterwards, seven pass there and the six for new behaviour fail.
- `f465bab`: the listed-helper, ignored-directory and verify-after-edit tests passed before the change; they are controls.
- `80a6fca`: seen failing on behaviour: the BASH_ENV and PYTHONPATH tests (also in their final form, against the old source), the undeclared-variable test and the code-loading refusals sampled. The other new tests failed only because `env_pass` was an unknown key.
- `5745455`: the test on links that stay inside an install was not run alone before the change.
- `25f9181`: the expected tree name in the no-canary test was corrected after the code (`alt` sorts before `pt`); it failed before the change for want of any refusal.
- `1ab967b`: the export tests were first seen failing at import; three were then run against the old source and failed on behaviour. The digest test covers a new function.
- The `java Main` cases were added after the rule; each fails with the rule removed.
- Environment change (`671d891`): the tests of what the child finds (kept names, the locale, a program that cannot start) passed before it, since `env -i` did the same. The locale test first asked a Python child, which rewrites the locale itself, and passed without the restore; it now asks `env` and fails with the restoring line of `envshim.py` removed.
- Linux findings (`e41a3de`): the test that `require_network_isolation = "yes"` is refused passed before the change, as an unknown key.

- Hashing all code (`a604079`): the three `protocol_code` refusals (an unknown key before) and the untracked-note test passed before the change. The six tests on the `locked` fixture errored in its setup then, so were not seen failing on behaviour. The three static-check and lock-add tests, moved from the deleted `test_projectcode.py`, held already.
- Plain paths (ruled): "except links the lock already records" is read as no exception for a path of the repository, since a lock stores no link as a path (protocol files are stored by what they lead to). An artefact or script that is a link must be named by its target. Links inside an install directory are reached through `{install}`, where the manifest records them and no path is resolved.
- Isolation: `[[tool]] prepare_network` (ruled) lets that tool's `prepare` run with the network; converters have no `prepare`. `run.json` has `network`, `prepare_network` per tool and `isolated` per kind of command (`prepare` is false if any has the network).
- Round 18: the exit check is a module of its own (`held.py`), set for a scored run, `score`, `export` and `lock add`; pilots and `bench check --imports` have no lock to hold them to. `scoring_imports` is what importing the parsers and mappings loads. Passed before the change: the `protocol_code` case with no warning, and the declared-virtualenv test in `test_between.py`.
- Rulings on the three questions: the test that a changed `prepare_network` fails `lock verify` passed before the change, as an unknown key.
- The half-written declarations test (`declarations-half-written`) holds checks that already existed; it passed on first run.
- The real-isolation test (`test_isolation_linux.py`) checks behaviour that already existed; it was never seen to fail on behaviour. Its `prepare_network = true` case shows the listener is reachable when the network is not cut.
