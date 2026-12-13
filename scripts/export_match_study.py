"""Export the compact public view from a local integrated Match study."""

import argparse
import json
from pathlib import Path

from baseball_lab.experiments.match.pitch_game.report_data import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("research", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    view = build(json.loads(args.research.read_text(encoding="utf-8")))
    overview = view["overview"]
    if (view["status"] != "COMPLETED" or not overview["tests"]
            or len(overview["tests"]) != overview["runs"]):
        parser.error("모든 실험의 학습과 평가가 끝난 결과가 필요합니다.")
    payload = json.dumps(view, ensure_ascii=False, separators=(",", ":"))
    with args.output.open("x", encoding="utf-8") as target:
        target.write(payload + "\n")


if __name__ == "__main__":
    main()
