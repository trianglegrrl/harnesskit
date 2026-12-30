"""The declarations of bench.toml and truth.toml as frozen dataclasses."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Artefact:
    path: str
    sha256: str
    url: str = ""
    manifest: str = ""
    # a directory whose manifest is still a placeholder
    manifest_awaited: bool = False


@dataclass(frozen=True)
class Resource:
    id: str
    artefact: Artefact


@dataclass(frozen=True)
class Criterion:
    measure: str
    compare: str
    a: str
    b: str
    rule: str
    margin: float | None
    test: str
    alpha: float | None
    guard: tuple[str, ...]
    # for the rule "better": how its tests are corrected for being several
    correction: str = ""


@dataclass(frozen=True)
class Analysis:
    id: str
    inclusion_rule: str
    scoring_trees: tuple[str, ...]
    protocol_files: tuple[str, ...]
    max_no_call: float | None = None
    max_failed: float | None = None
    criterion: tuple[Criterion, ...] = ()
    canary_conflict_floor: float | None = None


@dataclass(frozen=True)
class Tree:
    id: str
    artefact: Artefact | None
    terms: str
    adapted_from: str
    differences: str
    resources: tuple[Resource, ...]
    differences_unknown: str = ""
    mapping: str = ""
    terms_state: str = "cleared"
    built_in: tuple[str, str] | None = None


@dataclass(frozen=True)
class Tool:
    id: str
    status: str
    reason: str
    subject: bool
    version: str
    artefact: Artefact | None
    terms: str
    runtime: str
    version_cmd: tuple[str, ...]
    settings_source: str
    invocation: str
    stochastic: bool
    timeout_s: int | None
    prepare: tuple[str, ...]
    run: tuple[str, ...]
    output: str
    wrapper: str
    parser: str
    ranked_output: str
    resources: tuple[Resource, ...]
    terms_state: str = "cleared"
    cwd: str = "{work}"  # or "{artefact_dir}"
    # exit codes by which the tool says it cannot read an input at all
    cannot_read_exit: tuple[int, ...] = ()
    env_pass: tuple[str, ...] = ()  # the caller's variables it is also given
    prepare_network: bool = False  # its prepare runs with the network


@dataclass(frozen=True)
class Converter:
    id: str
    artefact: Artefact | None
    runtime: str
    terms: str
    terms_state: str
    version_cmd: tuple[str, ...]
    settings_source: str
    run: tuple[str, ...]
    timeout_s: int | None
    resources: tuple[Resource, ...]


@dataclass(frozen=True)
class Dataset:
    id: str
    public: bool
    pilot_only: bool
    manifest: str
    samples: str
    pairs: str
    derived_from: str
    made_by: tuple[str, ...]
    depths: tuple[float, ...]
    seeds: tuple[int, ...]


@dataclass(frozen=True)
class Input:
    id: str
    dataset: str
    tools: tuple[str, ...]
    format: str
    made_by: str
    manifest: str
    sample_files: str
    from_input: str = ""


@dataclass(frozen=True)
class Config:
    id: str
    analysis: tuple[str, ...]
    tool: str
    input: str
    tree: str
    values: Mapping[str, object]
    threads: int | None
    repetitions: int | None
    primary: bool
    max_no_call: float | None
    max_failed: float | None
    prepare: tuple[str, ...]
    cpus: int | None = None  # pinned where the system can
    # one way of running the tool among several; each has its own primary
    variant: str = ""


@dataclass(frozen=True)
class Truth:
    id: str
    kind: str
    labels_made_by: str
    reference_data: tuple[str, ...]
    conventions: tuple[str, ...]
    shares_reason: str
    cannot_show: str
    code: tuple[str, ...]
    people: tuple[str, ...]
    config_pairs: tuple[tuple[str, str], ...]
    pairs: str
    labels: str = ""
    dataset: str = ""


@dataclass(frozen=True)
class Bench:
    analyses: tuple[Analysis, ...]
    trees: tuple[Tree, ...]
    tools: tuple[Tool, ...]
    datasets: tuple[Dataset, ...]
    inputs: tuple[Input, ...]
    configs: tuple[Config, ...]
    remote: str
    converters: tuple[Converter, ...] = ()
    # name -> the exact option tokens it may take before its program
    launchers: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    ignore_dirs: tuple[str, ...] = ()
    env_pass: tuple[str, ...] = ()
    require_network_isolation: bool = False
    scoring_code_frozen: bool = False
    # refuse an export when a file in neither hash changed after the lock
    strict_tree: bool = False
    # directories whose tracked code is the protocol's; other code is the subject's
    protocol_code: tuple[str, ...] = ("harness",)
    # files and directories whose tracked code is in neither hash: no part of
    # the subject, and refused to scoring
    not_subject_code: tuple[str, ...] = ()

    @property
    def subject(self) -> Tool | None:
        """The one run tool marked as the subject, if there is exactly one."""
        marked = [t for t in self.tools if t.subject and t.status == "run"]
        return marked[0] if len(marked) == 1 else None
