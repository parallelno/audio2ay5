"""Check the built 100 Hz TurboSound floppy."""
import argparse

from build import BUILD, HZ
from v6turbosound100hz.check_disk import run_disk


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", action="store_true", help="record ten seconds per track")
    run_disk(BUILD, HZ, parser.parse_args().video)
