"""Re-evaluate the 2024–25 study on equal, venue-balanced samples per league."""
import argparse
import json
from pathlib import Path

from baseball_lab.experiments.match.pitch_game.modern_world import ASSET_SHA256, ModernWorld
from baseball_lab.experiments.match.pitch_game.research import evaluate


class TestSeason(ModernWorld):
    """Restrict both teams to their shared training vocabulary, without fitting."""

    def defense_legal(self, observation):
        return [a for a in super().defense_legal(observation) if a in self.supported]


def study(folder):
    result = json.loads((folder / "research.json").read_text())
    fit = ModernWorld(None, [2024, 2025])
    test = TestSeason(None, [2026])
    if (result["status"] != "COMPLETED" or result["dataset"]["asset_sha256"] != ASSET_SHA256
            or set(result["dataset"]["selected_cohorts"]) != set(fit.cohorts)
            or [row["seed"] for row in result["seeds"]] != [41, 42, 43]
            or result["config"]["episodes"] != 128 or set(fit.cohorts) & set(test.cohorts)
            or not set(test.offense_actions).issubset(fit.offense_actions)):
        raise ValueError("학습 조건과 평가 자료를 확인하세요.")
    test.supported = set(fit.defense_actions)
    rows = []
    for run in result["seeds"]:
        seed = run["seed"]
        state = json.loads((folder / "checkpoints" / f"{seed}-128.json").read_text())
        initial = fit.new_team(seed)
        trained = [type(agent).from_state_dict(saved, actions=agent.actions,
                   feature_encoder=agent.encoder, feature_names=agent.feature_names,
                   observation_schema=agent.observation_schema, action_schema=agent.action_schema)
                   for agent, saved in zip(initial, state["shared_policy"], strict=True)]
        row = {"seed": seed}
        for name, world in (("seen", fit), ("held_out", test)):
            score = evaluate(world, [trained, initial], 144, 1200000 + seed)
            if sum(score["wins"]) != 144 or set(score["environments"]) != set(world.cohorts) or set(score["environments"].values()) != {144 // len(world.cohorts)}:
                raise ValueError("평가 경기 수가 맞지 않습니다.")
            row[name] = score["wins"][0]
        rows.append(row)
    return {"asset": ASSET_SHA256, "games_per_run": 144, "runs": rows,
            "excluded_actions": sorted(set(test.defense_actions) - test.supported)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(study(parser.parse_args().folder), indent=2))
