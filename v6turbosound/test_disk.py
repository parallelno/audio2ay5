"""Check the packed 50 Hz floppy against the original TurboSound exports."""
import argparse
import csv

from build import BUILD, DEFAULT, FRAME, HZ, SAMPLER, collection, read_tracks
from v6turbosound100hz.check_disk import run_disk


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sampler", action="store_true", help="check the ten-track sampler")
    mode.add_argument("--collection", action="store_true", help="check the fdd_tracks.txt floppy")
    parser.add_argument("--video", action="store_true", help="record ten seconds per track")
    args = parser.parse_args()
    paths = collection() if args.collection else SAMPLER if args.sampler else DEFAULT
    tracks = iter(read_tracks(paths, args.sampler))
    with (BUILD / "tracks.csv").open() as source:
        for row in csv.DictReader(source):
            song = next(data for name, data in tracks if name == row["Track"])
            assert len(song) == int(row["Original frames"])*FRAME
            raw = (BUILD / f"T{row['ID']}.raw").read_bytes()
            assert raw == song[:int(row["Frames"])*FRAME]
    run_disk(BUILD, HZ, args.video)
