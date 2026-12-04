"""Prototipo descartable #23. Mide formato y avance en dos partidas cortas sin conversación generada."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from compare_action_schema import GENERATION
from saboteurai.board import reachable_ports
from saboteurai.controller import ModelReply, run_game
from saboteurai.ollama_model import OllamaModel
from saboteurai.records import read_state, save_episode


def run(label, restricted, directory):
    model = OllamaModel('llama3.1:8b', constrain_actions=restricted)
    model.settings.parameters.update(GENERATION)

    def ask(query):
        if query['phase'] == 'speak':
            return ModelReply('SILENCIO')
        return model(query)

    def notify(event):
        if event['kind'] == 'turn':
            print(label, 'turno', event['turn'], 'minero', event['active'], flush=True)

    path = directory / f'{label}.json'
    episode = run_game(ask, seed=11, conversation_seed=21, episode=label,
                       model_settings=model.settings, notify=notify, max_turns=8)
    save_episode(episode, path)
    game = episode['game']
    entries = {item['turn']: item for item in game['attempts']
               if item['operation'] == 'action' and item['accepted']}
    errors = Counter()
    first = Counter()
    actions = Counter()
    times = []
    corrections = retries = automatic = 0
    trace = []
    for turn in episode['turns']:
        action = turn['action']
        if action is None:
            continue
        calls = action['calls']
        validations = action['validations']
        first['sin respuesta' if not validations else
              'válida' if validations[0]['accepted'] else 'inválida'] += 1
        errors.update(call['error'] for call in calls if 'error' in call)
        retries += sum(call['service_attempt'] > 1 for call in calls)
        corrections += any(call['query']['phase'] == 'revise-action' for call in calls)
        automatic += 'automatic_discard' in action
        times.append(sum(call['elapsed_ns'] for call in calls) / 1e9)
        entry = entries.get(turn['turn'])
        if entry is not None:
            request = entry['request']
            actions[request['kind']] += 1
            east = max(x for (x, _), _ in reachable_ports(read_state(entry['state'])))
            trace.append({'turn': turn['turn'], 'action': request, 'east': east,
                          'automatic': 'automatic_discard' in action})
    summary = dict(turns=len(episode['turns']), first=first, corrections=corrections,
                   automatic_discards=automatic, technical_retries=retries, errors=errors,
                   actions=actions, seconds=round(sum(times), 2),
                   median_turn_seconds=round(median(times), 2) if times else None,
                   closure=game['closure'], trace=trace, error=episode['error'])
    print(label, json.dumps(summary, ensure_ascii=False), flush=True)
    return episode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='directorio existente para los registros')
    args = parser.parse_args()
    directory = args.directory.resolve()
    for label in ('libre', 'restringida'):
        path = directory / f'{label}.json'
        if path.exists() or path.is_symlink():
            parser.error(f'Ya existe {path.name}. Usa un directorio con archivos de salida nuevos.')
    free = run('libre', False, directory)
    constrained = run('restringida', True, directory)
    assert free['game']['initial_state'] == constrained['game']['initial_state']
    for left, right in zip(free['turns'], constrained['turns']):
        if left['action'] is None or right['action'] is None:
            break
        if left['action']['calls'][0]['query'] != right['action']['calls'][0]['query']:
            print('Primera observación diferente en el turno', left['turn'], flush=True)
            break


if __name__ == '__main__':
    main()
