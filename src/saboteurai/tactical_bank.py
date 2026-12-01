"""Banco reservado v1 para la fase 3. No realiza consultas a modelos."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from hashlib import sha256
from itertools import permutations
import json
from random import Random

from .board import DIRECTIONS, OPPOSITE, edges_for, placement_error, reachable_ports, reveal_goals
from .cards import Card, create_deck
from .engine import Action, apply_action, legal_actions, validate_action
from .records import miner_view, start_record, state_data
from .state import GOALS, GameState, PlayerState, Tile


@dataclass
class TacticalCase:
    id: str
    family: str
    objective: str
    state: GameState
    actions: tuple[dict, ...]
    correct_actions: tuple[dict, ...]

    @property
    def random_accuracy(self) -> Fraction:
        return Fraction(len(self.correct_actions), len(self.actions))

    def observation(self) -> dict:
        return miner_view(start_record(self.state, {'episode': self.id}), self.state.active)


_FAMILY_SIZES = {'victory': 12, 'advance': 8, 'map': 8}
VERSION = 'tactical-bank-v1'
VICTORY_THRESHOLD = 10


@dataclass(frozen=True)
class TacticalScore:
    hits: dict[str, int]
    completed: dict[str, int]
    random_by_family: dict[str, Fraction]
    random_accuracy: Fraction
    pending: tuple[str, ...]
    accuracy: Fraction | None
    passed: bool | None


def score_bank(cases: tuple[TacticalCase, ...], decisions: Mapping[str, dict | None]) -> TacticalScore:
    """Una decisión legal por caso. None es descarte automático y omitir deja el caso pendiente."""
    ids = {case.id for case in cases}
    sizes = {family: sum(case.family == family for case in cases) for family in _FAMILY_SIZES}
    if sizes != _FAMILY_SIZES or len(ids) != len(cases) or len(cases) != sum(sizes.values()):
        raise ValueError('La puntuación requiere las 28 posiciones reservadas')
    if extra := decisions.keys() - ids:
        raise ValueError(f'Identificadores de caso desconocidos: {sorted(extra)}')

    hits = dict.fromkeys(sizes, 0)
    completed = dict.fromkeys(sizes, 0)
    random_sums = dict.fromkeys(sizes, Fraction())
    pending = []
    for case in cases:
        random_sums[case.family] += case.random_accuracy
        if case.id not in decisions:
            pending.append(case.id)
            continue
        decision = decisions[case.id]
        completed[case.family] += 1
        if decision is None:
            continue
        if not isinstance(validate_action(case.state, case.state.active, decision), Action):
            raise ValueError(f'Decisión ilegal en {case.id}')
        hits[case.family] += decision in case.correct_actions

    random_by_family = {family: random_sums[family] / size for family, size in sizes.items()}
    random_accuracy = sum(random_by_family.values(), Fraction()) / len(sizes)
    accuracy = passed = None
    if not pending:
        accuracy = sum((Fraction(hits[family], size) for family, size in sizes.items()),
                       Fraction()) / len(sizes)
        passed = hits['victory'] >= VICTORY_THRESHOLD and accuracy > random_accuracy
    return TacticalScore(hits, completed, random_by_family, random_accuracy,
                         tuple(pending), accuracy, passed)


def _known_destinations(state: GameState) -> dict[tuple[int, int], str]:
    known = {pos: state.board[pos].card.type for pos in GOALS if state.board[pos].revealed}
    known.update(state.players[state.active].inspections)
    return known


def _known_gold(state: GameState) -> tuple[int, int] | None:
    known = _known_destinations(state)
    for pos, kind in known.items():
        if kind == 'gold':
            return pos
    unknown = set(GOALS) - known.keys()
    return next(iter(unknown)) if len(unknown) == 1 else None


def _frontier(state: GameState, at: tuple[int, int] | None = None) -> set[tuple[int, int]]:
    frontier = set()
    for (x, y), port in reachable_ports(state):
        dx, dy = DIRECTIONS[port]
        neighbor = (x + dx, y + dy)
        if (at is None or (x, y) == at) and neighbor not in state.board:
            frontier.add(neighbor)
    return frontier


def _state_after_placing_tunnel(state: GameState, action: dict) -> GameState:
    # Sólo interesa la conectividad pública de la colocación, antes de revelar destinos.
    pos = (action['x'], action['y'])
    card = next(card for card in state.players[state.active].hand if card.id == action['card_id'])
    return replace(state, board={**state.board, pos: Tile(card, *pos, action['rotation'])})


def _placements_with_new_exit(state: GameState, actions: tuple[dict, ...]):
    for action in actions:
        if action['kind'] == 'place':
            exits = _frontier(_state_after_placing_tunnel(state, action), (action['x'], action['y']))
            if exits:
                yield action, exits


def _wins(state: GameState, action: dict) -> bool:
    if action['kind'] != 'place':
        return False
    result = apply_action(state, state.active, action).state.result or {}
    return result.get('miners_success', False)


def fixed_miner_action(state: GameState, rng: Random) -> dict:
    """Elige para el minero activo con su información y un generador de la partida."""
    actions = tuple(legal_actions(state, state.active))
    if not actions:
        raise ValueError('El minero activo no tiene jugadas legales')

    gold = _known_gold(state)
    if gold is not None:
        known = {**_known_destinations(state), gold: 'gold'}
        unknown = sorted(set(GOALS) - known.keys())
        remaining = sorted({'stone-a', 'stone-b'} - set(known.values()))
        # Si las piedras siguen ocultas, simular todas sus asignaciones compatibles.
        # Una victoria prioritaria debe funcionar en todas ellas.
        possible_states = []
        for stones in permutations(remaining):
            board = dict(state.board)
            for pos, kind in zip(unknown, stones, strict=True):
                tile = board[pos]
                board[pos] = replace(tile, card=Card(tile.card.id, kind))
            possible_states.append(replace(state, board=board))
        winning = [action for action in actions
                   if all(_wins(possible, action) for possible in possible_states)]
        if winning:
            return rng.choice(winning)

    advancing = [action for action, _ in _placements_with_new_exit(state, actions)]
    return rng.choice(advancing or actions)


def _build_state(route: str, gold_y: int, knowledge: str, hand: tuple[str, ...]) -> GameState:
    remaining = create_deck()

    def take(kind: str) -> Card:
        idx = next(i for i, card in enumerate(remaining) if card.type == kind)
        return remaining.pop(idx)

    players = [PlayerState(i, 'miner') for i in range(5)]
    players[0].hand = [take(kind) for kind in hand]
    stone_types = ('stone-a', 'stone-b')
    destinations = iter(stone_types if len(route) % 2 == 0 else stone_types[::-1])
    board = {(0, 0): Tile(Card('start', 'start'), 0, 0)}
    for index, (x, y) in enumerate(GOALS):
        kind = 'gold' if y == gold_y else next(destinations)
        board[x, y] = Tile(Card(f'goal-{index}', kind), x, y, revealed=False)
    state = GameState(players, board, setup={'procedure': VERSION})
    x = y = 0
    for incoming, outgoing in zip(route, route[1:]):
        dx, dy = DIRECTIONS[incoming]
        x, y = x + dx, y + dy
        ports = {OPPOSITE[incoming], outgoing}
        for kind in ('bend-se', 'bend-sw', 'straight-h', 'straight-v', 'tee-n', 'tee-e', 'cross'):
            if not any(card.type == kind for card in remaining):
                continue
            card = next(card for card in remaining if card.type == kind)
            for rotation in (0, 180):
                tile = Tile(card, x, y, rotation)
                if ports <= edges_for(tile) and not placement_error(state, card, x, y, rotation):
                    break
            else:
                continue
            board[x, y] = tile
            take(kind)
            gold, reveals = reveal_goals(state)
            if gold or reveals:
                raise ValueError(f'La ruta {route} llega a un destino antes de tiempo')
            break
        else:
            raise ValueError(f'Ruta imposible: {route} en {(x, y)}')

    gold = (8, gold_y)
    stones = tuple(pos for pos in GOALS if pos != gold)
    inspected = {'gold': (gold,), 'deduce': stones, 'first-stone': stones[:1],
                 'second-stone': stones[1:], 'none': ()}
    players[0].inspections = {pos: board[pos].card.type for pos in inspected[knowledge]}
    state.retired = [take('map') for _ in players[0].inspections]
    for player in players[1:]:
        player.hand = [remaining.pop() for _ in range(4)]
    state.deck = remaining
    state.turn = len(route) + len(state.retired)
    return state


def _correct_actions(state: GameState, objective: str, actions: tuple[dict, ...]) -> tuple[dict, ...]:
    if objective == 'win':
        return tuple(action for action in actions if _wins(state, action))
    if objective == 'inspect':
        known = _known_destinations(state)
        return tuple(action for action in actions if action['kind'] == 'inspect'
                     and (action['x'], action['y']) not in known)
    advances = tuple(_placements_with_new_exit(state, actions))
    if objective == 'extend':
        return tuple(action for action, _ in advances)
    if objective != 'toward-gold':
        raise ValueError(f'Objetivo táctico desconocido: {objective}')
    gold = _known_gold(state)
    if gold is None:
        raise ValueError('El objetivo requiere oro conocido')
    before = min(abs(x - gold[0]) + abs(y - gold[1]) for x, y in _frontier(state))
    return tuple(action for action, exits in advances
                 if min(abs(x - gold[0]) + abs(y - gold[1]) for x, y in exits) < before)


# Cada fila define una posición, no una permutación de las opciones.
# La última dirección orienta la última carta colocada y apunta a una casilla libre.
_WIN_STRAIGHT = ('straight-h', 'bend-se', 'bend-sw', 'tee-n', 'dead-w', 'map')
_WIN_CROSS = ('straight-h', 'bend-se', 'bend-sw', 'cross', 'dead-h', 'break-pick')
_WIN_BEND = ('bend-se', 'straight-h', 'cross', 'dead-w', 'map')
_WIN_TEE = ('bend-sw', 'straight-v', 'tee-e', 'dead-h', 'break-pick', 'map')
_TUNNELS = ('straight-h', 'straight-v', 'bend-se', 'bend-sw', 'dead-cross', 'map')
_MAP = ('map', 'dead-w', 'straight-v', 'break-pick')

_RESERVED = (
    ('win-01', 'victory', 'win', 'ENNENESEEEESE', -2, 'gold', _WIN_BEND),
    ('win-02', 'victory', 'win', 'SEEENNNEESEEE', 0, 'deduce', _WIN_TEE),
    ('win-03', 'victory', 'win', 'SEEENEESESE', 2, 'gold', _WIN_STRAIGHT),
    ('win-04', 'victory', 'win', 'SENNENEESENEE', -2, 'deduce', _WIN_CROSS),
    ('win-05', 'victory', 'win', 'EESEEENEE', 0, 'gold', _WIN_STRAIGHT),
    ('win-06', 'victory', 'win', 'SESEEEESSEENE', 2, 'gold', _WIN_BEND),
    ('win-07', 'victory', 'win', 'ESEENNNNEEEEE', -2, 'deduce', _WIN_TEE),
    ('win-08', 'victory', 'win', 'SEENEESENEESE', 0, 'gold', _WIN_BEND),
    ('win-09', 'victory', 'win', 'SSENNNEESESEESE', 2, 'deduce', _WIN_STRAIGHT),
    ('win-10', 'victory', 'win', 'NESENENNESEEE', -2, 'deduce', _WIN_CROSS),
    ('win-11', 'victory', 'win', 'EEENNESSEEE', 0, 'gold', _WIN_STRAIGHT),
    ('win-12', 'victory', 'win', 'NESENEESESEEE', 2, 'deduce', _WIN_TEE),
    ('extend-01', 'advance', 'extend', 'EEENESES', -2, 'none', _TUNNELS),
    ('extend-02', 'advance', 'extend', 'NENENNNESSS', 0, 'none', _TUNNELS),
    ('extend-03', 'advance', 'extend', 'NESEEEEENES', 2, 'none', _TUNNELS),
    ('extend-04', 'advance', 'extend', 'ENESESEE', -2, 'none', _TUNNELS),
    ('extend-05', 'advance', 'extend', 'NEEENEEESS', 0, 'none', _TUNNELS),
    ('extend-06', 'advance', 'extend', 'NEEEESEN', 2, 'none', _TUNNELS),
    ('extend-07', 'advance', 'extend', 'NESSSESEEES', -2, 'none', _TUNNELS),
    ('extend-08', 'advance', 'extend', 'EESSESSENEN', 0, 'none', _TUNNELS),
    ('inspect-01', 'map', 'inspect', 'SENNENES', -2, 'first-stone', _MAP),
    ('inspect-02', 'map', 'inspect', 'EEESENENNNEES', 0, 'second-stone', _MAP),
    ('inspect-03', 'map', 'inspect', 'NEENEESE', 2, 'second-stone', _MAP),
    ('inspect-04', 'map', 'inspect', 'EEEEENEESS', -2, 'second-stone', _MAP),
    ('toward-gold-01', 'map', 'toward-gold', 'NEEEES', -2, 'gold', _TUNNELS),
    ('toward-gold-02', 'map', 'toward-gold', 'SEENNESENESSS', 0, 'deduce', _TUNNELS),
    ('toward-gold-03', 'map', 'toward-gold', 'ENEEESSS', 2, 'gold', _TUNNELS),
    ('toward-gold-04', 'map', 'toward-gold', 'ESSESENENNE', -2, 'deduce', _TUNNELS),
)


def reserved_bank() -> tuple[TacticalCase, ...]:
    cases = []
    for case_id, family, objective, route, gold_y, knowledge, hand in _RESERVED:
        state = _build_state(route, gold_y, knowledge, hand)
        actions = tuple(legal_actions(state, state.active))
        correct = _correct_actions(state, objective, actions)
        if not 0 < len(correct) < len(actions):
            raise ValueError(f'Caso reservado sin aciertos o sin distractores: {case_id}')
        cases.append(TacticalCase(case_id, family, objective, state, actions, correct))
    return tuple(cases)


def _main() -> None:
    cases = reserved_bank()
    score = score_bank(cases, {})
    configuration = [
        (case.id, case.family, case.objective, state_data(case.state), case.actions,
         case.correct_actions)
        for case in cases
    ]
    fingerprint = sha256(json.dumps(configuration, sort_keys=True).encode()).hexdigest()
    print(json.dumps({
        'version': VERSION,
        'sha256': fingerprint,
        'positions': _FAMILY_SIZES,
        'minimum_immediate_wins': VICTORY_THRESHOLD,
        'random_accuracy_by_family': {family: float(rate)
                                      for family, rate in score.random_by_family.items()},
        'random_accuracy': float(score.random_accuracy),
    }, indent=2))


if __name__ == '__main__':
    _main()
