import pathlib
import shutil
import sys

target = pathlib.Path(sys.argv[2]) / "bin"
target.mkdir()
shutil.copy(sys.argv[1], target / "installed-model.txt")
(target / "version.py").write_text("print('installed 3.1')\n", encoding="utf-8")
shutil.copy(pathlib.Path(__file__).parent / "classifier.py", target / "classifier.py")
(target / "shared.py").symlink_to(pathlib.Path(__file__).parent / "shared.py")
