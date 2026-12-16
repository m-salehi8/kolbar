import argparse
import json
from .service import Bridge
from .domain import Stop

parser = argparse.ArgumentParser()
parser.add_argument("home")
parser.add_argument("action")
parser.add_argument("params", nargs="?", default="{}")
args = parser.parse_args()
try:
    print(
        json.dumps(
            Bridge(args.home).call(args.action, **json.loads(args.params)),
            ensure_ascii=False,
            indent=2,
        )
    )
except Stop as e:
    parser.exit(1, str(e) + "\n")
