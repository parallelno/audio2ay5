"""Check the selected floppy against its source tracks and emulator readbacks."""
import csv

from build import FRAME, arguments, read_tracks
from v6turbosound.check_disk import run_disk


if __name__ == "__main__":
    args, paths, output = arguments(__doc__, testing=True)
    tracks = read_tracks(paths, args.hz, args.sampler, args.synth)
    width = FRAME + 4*(args.synth == "fit-pit")
    with (output / "tracks.csv").open() as source:
        for row in csv.DictReader(source):
            song = next(data for name, data in tracks if name == row["Track"])
            assert len(song) == int(row["Original frames"])*width
            raw = (output / f"T{row['ID']}.raw").read_bytes()
            assert raw == song[:int(row["Frames"])*width]
    run_disk(output, args.hz, args.video, width)
