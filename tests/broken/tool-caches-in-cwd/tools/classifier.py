"""Keeps an index in its working directory and trusts it the next time."""

import pathlib
import sys

model, source, out, mode = sys.argv[1:]
cache = pathlib.Path("cache.txt")
if not cache.exists():
    text = pathlib.Path(model).read_text(encoding="utf-8")
    calls = dict(line.split("\t") for line in text.splitlines())
    if mode == "2":  # mode 2 calls the first sample as the second
        first, second = list(calls)[:2]
        calls[first] = calls[second]
    cache.write_text("".join(f"{k}\t{v}\n" for k, v in calls.items()), encoding="utf-8")
calls = dict(line.split("\t") for line in cache.read_text(encoding="utf-8").splitlines())
rows = [f"{s}\t{calls[s]}" for s in pathlib.Path(source).read_text(encoding="utf-8").split()]
pathlib.Path(out).write_text("\n".join(rows) + "\n", encoding="utf-8")
