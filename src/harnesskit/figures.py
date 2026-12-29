"""Time and memory per configuration, and what may be published of them."""

from __future__ import annotations

from statistics import median

from harnesskit.runprepare import work_key
from harnesskit.score import Context


def _preparation(context: Context, what: str) -> list[dict]:
    return [p for p in context.found.meta["preparation"] if p["what"] == what]


def _conversion(context: Context, config, figure: str) -> float | None:
    chain = {i.id: i for i in context.loaded.bench.inputs}
    item, total, converted = chain[config.input], 0.0, False
    while item.from_input:
        converted = True
        steps = _preparation(context, f"conversion of {item.id}")
        total += sum(p[figure] for p in steps)
        item = chain[item.from_input]
    return total if converted else None


def _times(context: Context, config, records: list[dict]) -> dict:
    """Wall and CPU time, both, of the run, its conversion and its prepare."""
    steps = _preparation(context, f"prepare of {work_key(config)}")
    found = {}
    for figure in ("wall_s", "cpu_s"):
        run = median(r[figure] for r in records)
        conversion = _conversion(context, config, figure)
        found |= {
            figure: run,
            f"{figure}_min": min(r[figure] for r in records),
            f"{figure}_max": max(r[figure] for r in records),
            f"conversion_{figure}": conversion,
            f"whole_route_{figure}": None if conversion is None else run + conversion,
            f"prepare_{figure}": sum(p[figure] for p in steps) if steps else None,
        }
    return found


def of(context: Context) -> tuple[dict[str, dict], list[str]]:
    """Medians over repetitions, and what was left out and why."""
    found, left_out = {}, []
    for config in context.configs:
        records = [r.record for r in context.runs(config.id)]
        peaks = [r["peak_bytes"] for r in records]
        publishable = all(r["publishable"] for r in records) and None not in peaks
        if not publishable:
            left_out.append(
                f"peak_mb of {config.id}: not measured over a control group"
            )
        found[config.id] = {
            "config": config.id,
            "tool": config.tool,
            "threads": config.threads,
            "repetitions": len(records),
            "peak_mb": median(peaks) / 2**20 if publishable else None,
        } | _times(context, config, records)
    return found, left_out
