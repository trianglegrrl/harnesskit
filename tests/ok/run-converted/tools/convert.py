import shutil
import sys

if sys.argv[1] == "--version":
    print("converter 2.0")
else:
    shutil.copy(sys.argv[1], sys.argv[2] + "/input.txt")
