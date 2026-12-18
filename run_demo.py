import sys

from lab.cli import main

if __name__ == "__main__":
    sys.exit(main(["report", "--seeds", "40", "--outdir", "examples"]))
