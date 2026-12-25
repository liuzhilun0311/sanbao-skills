"""Local test double for the face executor contract, not a swap engine."""

import argparse
from PIL import Image

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)
parser.add_argument("--target", required=True)
parser.add_argument("--output", required=True)
parser.add_argument("--source-index", type=int, required=True)
parser.add_argument("--target-index", type=int, required=True)
parser.add_argument("--behavior", default="change")
args = parser.parse_args()

with Image.open(args.source) as source:
    assert source.size == (8, 6)
with Image.open(args.target) as image:
    result = image.convert("RGBA")
if args.behavior == "wrong-size":
    result = result.resize((2, 2))
elif args.behavior == "change":
    result.paste((190, args.source_index, args.target_index, 10), (0, 0, *result.size))
result.save(args.output)
