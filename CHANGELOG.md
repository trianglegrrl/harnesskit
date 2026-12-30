# Changes

## 0.2.0

0.1 was never tagged: projects pinned a commit of it. This is the first tagged
version.

### Moving a project from 0.1

- A project that changes nothing in its declarations gets the same protocol
  and subject hashes, and its locks verify.
- Every key below that goes in `bench.toml` changes the protocol hash, so each
  analysis then needs a method-log entry, a new lock and new runs. Adopt all
  the keys a project wants in one change.
- Some verdicts read differently on results already made; see "Verdicts".
- `hk lock add` can refuse a declaration it accepted before; see "Checked
  earlier". `hk lock add --subject` does not make the new checks, so a project
  locked under 0.1 can still follow a change to its subject.
- A harnesskit older than this ignores `Drops truth` in the method log and
  keeps scoring the truth. Move to 0.2 before using it.
- Move the pin before adding any new key, in CI too: 0.1 refuses them. 0.2 can
  export results made under 0.1. Read `criteria.tsv` by column name: columns
  were added, and their order is not fixed.

### New declarations

- **Variants.** A config may carry `variant = "<name>"`. There is one primary
  per tool, variant, input and analysis. `subject-vs-each` compares the
  primary of each variant of the subject with each other tool's primary, and
  each such criterion carries `by_variant`. The criterion is met only where every
  variant meets it. A variant with a primary anywhere in an analysis is owed a
  comparison with every rival there: where it has no single primary on a
  rival's dataset, the comparison cannot be evaluated and names the variant.
- **The rule `better`.** The subject must be observed better and the exact
  McNemar test must say so. It needs `test = "mcnemar-exact"`, `alpha` and
  `correction = "holm"`. The tests of one criterion are judged together by
  Holm's method. A guard may not name the criterion's own measure.
  `not-worse` is unchanged and not corrected.
- **`[project] not_subject_code`.** Tracked code listed here is in neither
  hash, and the lock names it. Code the protocol holds stays held though
  listed: code under `protocol_code`, or a parser, wrapper, declared artefact
  or resource. The key is for code that cannot shape a result, such as tests.
  Listing the subject's own source is sound only where every config runs the
  subject from a hashed artefact, such as a package pinned by its sha256.
  Where the tool runs from the working tree, do not list its source: `hk`
  does not detect this.
- **A built-in tree** may leave out `adapted_from`, and then gives neither
  `differences` nor `differences_unknown`.
- **`Drops truth`** in a method-log entry takes a truth away from its
  analysis. It needs a new lock and new runs. The export lists each drop as
  `dropped_truths`.
- `depths` and `seeds` are optional for a derived dataset.

### Verdicts

- A comparison on `conflicts` or `pair-conflicts` where no unit was placed by
  both configs reads "cannot be evaluated". Before, it could read "met", "not
  shown worse" or "not met". The other measures are compared as before. A
  comparison of a counted measure over the same samples or pairs carries
  `a_placed`, `b_placed` and `both_placed`.
- A `subject-vs-each` criterion gives the verdict against each other tool as
  `by_competitor`. Where one rival can be compared and another cannot, the
  criterion reads "cannot be evaluated", or "not met" if the comparable one
  fails; `by_competitor` gives each rival's own verdict.
- The shuffle check reports the conflict share it measured, the counts behind
  it and the floor, as `shuffle_check`.
- A subject config that cannot read its input still counts when the subject's
  side of a comparison is chosen. Where it is the one chosen, the comparison
  reads "cannot be evaluated", gives the reason "the tool cannot read this
  input" and names the config. Where the subject has one primary on the
  rival's dataset, the verdict is the same as before. Where it has several, on
  different inputs or trees, 0.1 left the unreadable one out and could compare
  another in its place. Such a result read "met", "not shown worse" or "not
  met", and can now read "cannot be evaluated". This is the stricter reading
  and is kept on purpose.

### Checked earlier

- `hk bench check` warns of each comparison of a criterion that could never be
  made, whatever the results.
- `hk lock add` refuses a criterion of which no comparison could ever be met,
  and a `not_subject_code` path that matches no tracked code file.
- A placeholder `max_no_call` is listed once, as a placeholder. A directory
  artefact whose manifest is a placeholder is read as a directory.
- `hk bench run --pilot` runs without a `max_no_call`; `run.json` lists the
  configs as `no_call_limit_missing`. A scored run and `hk lock add` still
  need the limit.

### Recorded

- `run.json` and the export name files that git does not track and no hash
  holds, where they sit beside hashed ones, as `unhashed_beside_hashed`, and
  `hk bench run` warns of them. The record refuses nothing.
- The export carries `variant` for each config and on the comparisons of a
  `subject-vs-each` criterion, `dropped_truths`, and `not_subject_code`.

### Known and not fixed

- A truth removed by editing an earlier method-log entry and locking again is
  not listed in `dropped_truths`.
- A folder that cannot be listed stops a run with an error instead of being
  recorded.
- After Holm stops, a comparison can show a p below its `holm_alpha` with
  `met: false` and no reason of its own.
