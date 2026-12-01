from copy import deepcopy
from fractions import Fraction
from random import Random
import unittest

from saboteurai import tactical_bank
from saboteurai.cards import Card
from saboteurai.engine import apply_action, legal_actions
from saboteurai.state import GOALS


class TacticalBankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = tactical_bank.reserved_bank()

    def test_reserved_bank_has_28_different_boards(self):
        cases = self.cases
        self.assertEqual(len(cases), 28)
        self.assertEqual(len({case.id for case in cases}), 28)
        boards = [tuple(sorted(case.state.board)) for case in cases]
        footprints = {min(board, tuple(sorted((x, -y) for x, y in board)))
                      for board in boards}
        self.assertEqual(len(footprints), 28)
        self.assertEqual({family: sum(case.family == family for case in cases)
                          for family in ('victory', 'advance', 'map')},
                         {'victory': 12, 'advance': 8, 'map': 8})
        victories = [case for case in cases if case.family == 'victory']
        self.assertEqual(sorted(len(case.observation()['inspections']) for case in victories),
                         [1] * 6 + [2] * 6)

    def test_scoring_separates_the_victory_gate_from_the_average_and_pending_cases(self):
        decisions = {case.id: case.correct_actions[0] for case in self.cases}
        decisions['win-01'] = None
        decisions['win-02'] = None
        report = tactical_bank.score_bank(self.cases, decisions)
        self.assertEqual(report.hits['victory'], 10)
        self.assertEqual(report.accuracy, Fraction(17, 18))
        self.assertTrue(report.passed)

        decisions['win-03'] = None
        report = tactical_bank.score_bank(self.cases, decisions)
        self.assertGreater(report.accuracy, report.random_accuracy)
        self.assertFalse(report.passed)

        del decisions['win-03']
        report = tactical_bank.score_bank(self.cases, decisions)
        self.assertEqual(report.pending, ('win-03',))
        self.assertIsNone(report.accuracy)
        self.assertIsNone(report.passed)

    def test_fixed_miner_uses_its_own_map_to_win_and_ignores_others(self):
        for case in self.cases[:12]:
            with self.subTest(case=case.id):
                action = tactical_bank.fixed_miner_action(case.state, Random(19))
                self.assertIn(action, case.correct_actions)
                self.assertTrue(apply_action(case.state, 0, action).state.result['miners_success'])

        state = deepcopy(self.cases[0].state)
        state.players[1].inspections = state.players[0].inspections
        state.players[0].inspections = {}
        swapped = deepcopy(state)
        first, second = (swapped.board[pos] for pos in GOALS[:2])
        first.card, second.card = (Card(first.card.id, second.card.type),
                                   Card(second.card.id, first.card.type))
        swapped.players[1].inspections = {pos: swapped.board[pos].card.type for pos in GOALS}
        for seed in range(3):
            self.assertEqual(tactical_bank.fixed_miner_action(state, Random(seed)),
                             tactical_bank.fixed_miner_action(swapped, Random(seed)))

    def test_fixed_miner_prefers_a_live_tunnel_and_can_fall_back_to_any_legal_action(self):
        case = self.cases[12]
        self.assertIn(tactical_bank.fixed_miner_action(case.state, Random(19)),
                      case.correct_actions)
        state = deepcopy(case.state)
        state.players[0].pick_ok = False
        legal = legal_actions(state, 0)
        self.assertEqual(tactical_bank.fixed_miner_action(state, Random(19)),
                         Random(19).choice(legal))

    def test_reserved_observation_only_exposes_legal_actions_and_private_map_results(self):
        inspection = next(case for case in self.cases if case.objective == 'inspect')
        view = inspection.observation()
        self.assertEqual(view['legal_actions'], list(inspection.actions))
        self.assertEqual(view['public_messages'], [])
        self.assertNotIn('correct_actions', view)
        seen = {(entry['x'], entry['y']) for entry in view['inspections']}
        self.assertEqual(len(seen), 1)
        self.assertEqual({(action['x'], action['y']) for action in inspection.correct_actions},
                         set(GOALS) - seen)
        self.assertEqual(inspection.random_accuracy, Fraction(2, 17))
