import pathlib
import sys

model, source, out = sys.argv[1], sys.argv[2], sys.argv[3]
calls = dict(line.split("\t") for line in pathlib.Path(model).read_text(encoding="utf-8").splitlines())
rows = [f"{name}\t{calls[name]}" for name in pathlib.Path(source).read_text(encoding="utf-8").split()]
pathlib.Path(out).write_text("".join(f"{row}\n" for row in rows), encoding="utf-8")
