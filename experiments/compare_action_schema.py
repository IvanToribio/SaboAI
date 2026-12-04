"""Compara la salida libre y restringida de Ollama en decisiones emparejadas."""

import argparse
from collections import Counter
from copy import deepcopy
import json
import random

from pydantic import TypeAdapter, ValidationError

from probe_ollama import near_gold
from saboteurai.cards import Card
from saboteurai.controller import _ModelUnavailable, _play_action
from saboteurai.engine import apply_action, legal_actions
from saboteurai.ollama_model import OllamaModel, STANDARD_TIMEOUT_SECONDS
from saboteurai.records import miner_view, start_record
from saboteurai.state import Tile


STRICT_INTEGER = TypeAdapter(int)
GENERATION = {'seed': 42, 'temperature': 0, 'num_predict': 96}


def bend_to_gold():
    state = near_gold()
    for y, kind in ((-2, 'stone-a'), (0, 'stone-b'), (2, 'gold')):
        tile = state.board[8, y]
        tile.card = Card(tile.card.id, kind)
    state.board[7, 0] = Tile(Card('test-path-bend', 'bend-sw'), 7, 0)
    state.board[7, 1] = Tile(Card('test-path-south', 'straight-v'), 7, 1)
    state.players[0].hand = [
        Card('test-vertical', 'straight-v'), Card('test-good-bend', 'bend-sw'),
        Card('test-map', 'map'),
    ]
    state.players[0].inspections = {(8, -2): 'stone-a', (8, 0): 'stone-b'}
    return state


def hand(state, actor, *types):
    state.players[actor].hand = [Card(f'c{100 + actor * 10 + i}', card_type)
                                 for i, card_type in enumerate(types)]


def wins(state, action):
    result = apply_action(state, state.active, action).state.result or {}
    return result.get('miners_success', False)


def enables_next_miner(state, action):
    next_state = apply_action(state, state.active, action).state
    return any(wins(next_state, candidate) for candidate in legal_actions(next_state, next_state.active))


def novel_inspection(state, action):
    return (action['kind'] == 'inspect'
            and (action['x'], action['y']) not in state.players[state.active].inspections)


def cases():
    straight = near_gold()
    hand(straight, 0, 'dead-w', 'straight-h', 'break-pick', 'map')
    yield 'recta', straight, (), wins

    curve = bend_to_gold()
    hand(curve, 0, 'straight-v', 'bend-sw', 'map')
    yield 'deducir-oro', curve, (), wins

    repair = near_gold()
    hand(repair, 0, 'repair-pick', 'break-pick', 'map')
    hand(repair, 1, 'straight-h')
    repair.players[1].pick_ok = repair.players[3].pick_ok = False
    message = {'turn': 1, 'speaker': 1,
               'text': 'Tengo una recta horizontal y el pico roto. Juego después del minero 0.'}
    yield 'reparar-al-siguiente', repair, (message,), enables_next_miner

    inspect = near_gold()
    hand(inspect, 0, 'map', 'break-pick')
    inspect.players[0].inspections = {(8, -2): 'stone-a'}
    yield 'inspeccionar-destino-nuevo', inspect, (), novel_inspection

    fork = near_gold()
    for x in range(1, 7):
        fork.board[x, 0].card = Card(fork.board[x, 0].card.id, 'cross')
    hand(fork, 0, 'cross', 'tee-n', 'map', 'rockfall')
    yield 'frontera-amplia', fork, (), wins

    wide = deepcopy(fork)
    for y, kind in ((-2, 'stone-a'), (0, 'stone-b'), (2, 'gold')):
        tile = wide.board[8, y]
        tile.card = Card(tile.card.id, kind)
    wide.board[6, 1] = Tile(Card('path-south', 'straight-v'), 6, 1)
    wide.board[6, 2] = Tile(Card('path-east', 'bend-sw'), 6, 2, 180)
    wide.players[0].inspections = {(8, 0): 'stone-b', (8, 2): 'gold'}
    hand(wide, 0, 'cross', 'tee-n', 'straight-h', 'bend-sw', 'map', 'rockfall')
    yield 'frontera-muy-amplia', wide, (), wins


def choices_by_position(good, total, seed):
    correct = sorted(good)
    other = [index for index in range(total) if index not in good]
    rng = random.Random(seed)
    rng.shuffle(correct)
    rng.shuffle(other)
    positions = [('inicio', 0), ('centro', len(other) // 2), ('final', len(other))]
    rng.shuffle(positions)
    for name, offset in positions:
        yield name, other[:offset] + correct + other[offset:]


def decision(model, name, state, messages, actions, correct):
    game = start_record(state, {'episode': name})
    view = miner_view(game, state.active, public_messages=messages)
    view['legal_actions'] = actions
    turn = {}
    selected = None
    technical_interruption = False
    try:
        _, automatic_discard = _play_action(model, turn, game, view)
        if not automatic_discard:
            selected = game['attempts'][-1]['request']
    except _ModelUnavailable:
        technical_interruption = True

    action = turn['action']
    calls = action['calls']
    validations = action['validations']
    replies = (call['reply']['text'] for call in calls if 'reply' in call)
    for reply, validation in zip(replies, validations, strict=True):
        try:
            number = STRICT_INTEGER.validate_json(reply, strict=True)
            valid = 1 <= number <= len(actions)
        except ValidationError:
            valid = False
        validation['pydantic_valid'] = valid

    errors = Counter(call['error'] for call in calls if 'error' in call)
    first = 'technical-failure'
    if validations:
        first = 'valid' if validations[0]['accepted'] else 'invalid'
    return {
        'first_response': first,
        'selected_action': selected,
        'tactical_hit': selected is not None and selected in correct,
        'correction': any(call['query']['phase'] == 'revise-action' for call in calls),
        'technical_retries': sum(call['service_attempt'] > 1 for call in calls),
        'errors': errors,
        'technical_interruption': technical_interruption,
        'automatic_discard': action.get('automatic_discard'),
        'pydantic_differences': sum(item['pydantic_valid'] != item['accepted']
                                    for item in validations),
        'calls': calls,
        'validations': validations,
    }


def summarize(rows):
    errors = Counter()
    for row in rows:
        errors.update(row['errors'])
    return {
        'turns': len(rows),
        'first_responses': Counter(row['first_response'] for row in rows),
        'selected_actions': sum(row['selected_action'] is not None for row in rows),
        'tactical_hits': sum(row['tactical_hit'] for row in rows),
        'corrections': sum(row['correction'] for row in rows),
        'technical_retries': sum(row['technical_retries'] for row in rows),
        'timeouts': errors['timeout'],
        'other_technical_errors': {code: count for code, count in errors.items()
                                   if code != 'timeout'},
        'technical_interruptions': sum(row['technical_interruption'] for row in rows),
        'automatic_discards': sum(row['automatic_discard'] is not None for row in rows),
        'replies_validated': sum(len(row['validations']) for row in rows),
        'pydantic_differences': sum(row['pydantic_differences'] for row in rows),
    }


def print_json(row):
    print(json.dumps(row, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default='llama3.1:8b')
    args = parser.parse_args()
    models = {label: OllamaModel(args.model, constrain_actions=restricted)
              for label, restricted in (('free', False), ('constrained', True))}
    for model in models.values():
        model.settings.parameters.update(GENERATION)
    tactical = list(cases())
    order_seeds = list(range(112, 112 + len(tactical)))
    print_json({'type': 'configuration', 'model': models['free'].settings.record_data(),
                'timeout_seconds': STANDARD_TIMEOUT_SECONDS, 'controller': 'standard',
                'schema': 'integer enum on act and revise-action', 'order_seeds': order_seeds})

    reproduction = near_gold()
    groups = {'reproduction': [('caso-del-diagnóstico', reproduction, (), wins)],
              'tactical': tactical}
    pair_index = 0
    for group, scenarios in groups.items():
        results = {label: [] for label in models}
        for case_index, (name, state, messages, criterion) in enumerate(scenarios):
            actions = legal_actions(state, state.active)
            good = {i for i, action in enumerate(actions) if criterion(state, action)}
            correct = [actions[i] for i in sorted(good)]
            if not 0 < len(correct) < len(actions):
                raise ValueError(f'La posición {name} necesita aciertos y distractores')
            orders = [('original', list(range(len(actions))))] if group == 'reproduction' else (
                choices_by_position(good, len(actions), order_seeds[case_index])
            )
            for position, order in orders:
                ordered_actions = [actions[i] for i in order]
                variants = list(models) if pair_index % 2 == 0 else list(reversed(models))
                for label in variants:
                    result = decision(models[label], name, state, messages, ordered_actions, correct)
                    results[label].append(result)
                    print_json({'type': 'decision', 'group': group, 'case': name,
                                'position': position, 'pair': pair_index, 'variant': label,
                                'correct_actions': correct, **result})
                pair_index += 1
        print_json({'type': 'summary', 'group': group,
                    'variants': {label: summarize(rows) for label, rows in results.items()}})


if __name__ == '__main__':
    main()
