"""Manager-only fielding and running rules, using the existing KBO movements."""
from bisect import bisect_left, bisect_right
from collections import Counter
from functools import lru_cache
from itertools import permutations
from random import Random

from . import season


@lru_cache(maxsize=16)
def fielding_ratings(seed):
    rng = Random(f'{seed}:fielding')
    profiles = season.league()[0]
    return {key: rng.random() for key, profile in sorted(profiles.items(), key=lambda row: (row[1]['year'] != season.YEAR, row[0]))
            if profile['role'] == 'batter'}


@lru_cache(maxsize=1)
def running_ratings():
    profiles, _, _, pools, _ = season.league()
    rates = {key: p['steal_attempt_rate'] for key, p in profiles.items()
             if p['role'] == 'batter' and p['steal_attempt_rate'] is not None}
    samples = sorted(rates[key] for key in pools['batter'] if key in rates)
    return {key: (bisect_left(samples, rate) + bisect_right(samples, rate)) / (2 * len(samples))
            for key, rate in rates.items()}


@lru_cache(maxsize=1)
def steal_rates():
    profiles = season.league()[0]
    observed = [p['steals'] for p in profiles.values() if p['year'] == season.YEAR and 'steals' in p]
    sb, cs, reached = map(sum, zip(*observed))
    attempt_prior, success_prior = (sb + cs) / reached, sb / (sb + cs)
    return {key: (min(.5, (s + c + 40 * attempt_prior) / (n + 40)), (s + 12 * success_prior) / (s + c + 12))
            for key, profile in profiles.items() if (counts := profile.get('steals')) is not None for s, c, n in (counts,)}


def steal(runner, outs, bases, rng, rates):
    rate = rates.get(runner)
    if bases not in (1, 5) or not rate or rng.random() >= rate[0]:
        return outs, bases, None
    if rng.random() < rate[1]:
        return outs, bases ^ 3, 'sb'
    return outs + 1, (bases ^ 1) if outs < 2 else 0, 'cs'


@lru_cache(maxsize=512)
def runner_destinations(bases, event, delta, end, runs, *, final=False):
    prior = [0, *[i for i in (1, 2, 3) if bases & 1 << (i - 1)]]
    if event == 'home_run':
        return (4,) * len(prior)
    if event == 'strikeout':
        return (-1, *prior[1:])
    if event in ('walk', 'hbp'):
        first_empty = next((i for i in (1, 2, 3) if i not in prior), 4)
        return tuple(i + 1 if i < first_empty else i for i in prior)
    if final:
        return (0,) * (len(prior) - runs) + (4,) * runs
    destinations = [*[i for i in (1, 2, 3) if end & 1 << (i - 1)], *[4] * runs, *[-1] * delta]
    if len(destinations) != len(prior):
        raise ValueError('주자 수와 진루 기록이 일치하지 않습니다.')
    minimum = {'single': 1, 'double': 2, 'triple': 3}.get(event, 1)
    for assignment in sorted(set(permutations(destinations)), key=lambda a: (abs(a[0] - minimum) if event != 'out' else a[0], a)):
        if assignment[0] != -1 and assignment[0] < minimum:
            continue
        if any(dest != -1 and dest < start for start, dest in zip(prior, assignment)):
            continue
        live = [base for base in assignment if 0 < base < 4]
        if live != sorted(live) or any(4 in assignment[:i] for i, v in enumerate(assignment) if 0 < v < 4):
            continue
        return assignment
    raise ValueError('주자에게 배정할 수 없는 진루 기록입니다.')


def advance_runners(runners, batter, bases, event, delta, end, runs, final):
    participants = [batter, *(runner for runner in runners if runner is not None)]
    destinations = runner_destinations(bases, event, delta, end, runs, final=final)
    remaining = [None, None, None]
    scored = []
    for player, base in zip(participants, destinations, strict=True):
        if base == 4:
            scored.append(player)
        elif 0 < base < 4:
            remaining[base - 1] = player
    return remaining, list(reversed(scored))


def contact_adjustment(rating, single_to_out):
    effect = .12 * (2 * rating - 1)
    return max(effect, 0.), min(1., max(-effect, 0.) * single_to_out)


def field_contact(event, rating, single_to_out, rng):
    # Shift probability only between singles and the game's contact-out bucket.
    # Scale the reverse conversion by the matchup's single/out odds.
    saved, allowed = contact_adjustment(rating, single_to_out)
    if event == 'single' and rating > .5 and rng.random() < saved:
        return 'other', 1
    if event == 'other' and rating < .5 and rng.random() < allowed:
        return 'single', -1
    return event, 0


@lru_cache(maxsize=3)
def first_to_third(outs):
    counts = season.movement_world().current.moves['fit'].get((outs, 1, 'single', False), {})
    hold, take = counts.get((0, 3, 0), 0), counts.get((0, 5, 0), 0)
    return tuple(counts), tuple(counts.values()), hold, take


def advance(world, outs, bases, event, runner_speed, rng):
    if bases == 1 and event == 'single' and runner_speed is not None:
        transitions, counts, hold, take = first_to_third(outs)
        if hold and take:
            odds = take * (1 + .5 * (2 * runner_speed - 1))
            faster = (hold + take) * odds / (hold + odds)
            weights = [hold + take - faster if t == (0, 3, 0) else faster if t == (0, 5, 0) else n
                       for t, n in zip(transitions, counts)]
            delta, end, runs = rng.choices(transitions, weights=weights, k=1)[0]
            return outs + delta, end, runs
    return world.advance(outs, bases, event, rng)


@lru_cache(maxsize=1)
def run_expectancy():
    """Mean runs left in each base/out state from KBO fit-set transitions."""
    import numpy as np

    movements = season.movement_world().current.moves['fit']
    rows = [Counter() for _ in range(24)]
    for (outs, bases, _, bunt), counts in movements.items():
        if not bunt:
            rows[outs * 8 + bases].update(counts)
    equations = np.eye(24)
    runs = np.zeros(24)
    for i, counts in enumerate(rows):
        total = sum(counts.values())
        for (delta, end, scored), amount in counts.items():
            probability = amount / total
            runs[i] += probability * scored
            next_outs = i // 8 + delta
            if next_outs < 3:
                equations[i, next_outs * 8 + end] -= probability
    return (*map(float, np.linalg.solve(equations, runs)), 0.)
