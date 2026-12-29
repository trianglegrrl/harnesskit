"""What each run records of the network cut, and how it is said."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from harnesskit import measure, runplan


def of_run(job: runplan.Job, network: str) -> dict:
    """For record.json: the state, each kind of declared command this run went
    through and whether it was cut, and the tool's `prepare_network`."""
    cut = network == measure.ISOLATED
    return {
        "network": network,
        "isolated": runplan.isolated_by_kind((job,), cut),
        "prepare_network": job.tool.prepare_network,
    }


def _open(record: Mapping) -> list[str]:
    """The kinds of command of a run that had the network."""
    return [kind for kind, cut in record["isolated"].items() if not cut]


def lines(records: Iterable[Mapping]) -> list[str]:
    """The network states for a reader: never plain "isolated" when a command
    of an isolated run had the network; each such command is named."""
    states: set[str] = set()
    had: set[tuple[str, str]] = set()
    for record in records:
        states.add(record.get("network", ""))
        if record.get("network") == measure.ISOLATED:
            had |= {(kind, record["tool"]) for kind in _open(record)}
    named = ", ".join(f"{kind} of {tool}" for kind, tool in sorted(had))
    full = f"{measure.ISOLATED}; {named} had the network"
    return sorted(full if had and s == measure.ISOLATED else s for s in states)


def undeclared(record: Mapping) -> list[str]:
    """The kinds that had the network and were not declared to."""
    declared = ["prepare"] if record.get("prepare_network") else []
    return [kind for kind in _open(record) if kind not in declared]
