import pathlib
import sys

model, source, out = sys.argv[1], sys.argv[2], sys.argv[3]
calls = dict(line.split("\t") for line in pathlib.Path(model).read_text(encoding="utf-8").splitlines())
calls["S4"] = pathlib.Path(__file__).with_name("s4.txt").read_text(encoding="utf-8").strip()
rows = [f"{name}\t{calls[name]}" for name in pathlib.Path(source).read_text(encoding="utf-8").split()]
pathlib.Path(out).write_text("".join(f"{row}\n" for row in rows), encoding="utf-8")
