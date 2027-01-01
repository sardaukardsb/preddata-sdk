"""Check the January 2027 samples for all eight venues. Override with --month."""

import sys

from preddata.quickstart import main


if __name__ == "__main__":
    main(["--all-venues", "--month", "2027-01", *sys.argv[1:]])
