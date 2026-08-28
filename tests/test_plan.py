import unittest
from types import SimpleNamespace
from unittest.mock import patch

import networkx as nx
import numpy as np

from maxfield.generator import _field_candidate_seed
from maxfield.plan import (Plan, _result_priority, _select_route_candidates,
                           _select_executable_route_candidates)


def make_result(ap, max_keys, length, ordered_links):
    graph = nx.DiGraph()
    for order, link in enumerate(ordered_links):
        graph.add_edge(*link, order=order, reversible=False,
                       fields=[], depends=[])
    graph.firstgen_fields = []
    graph.ap = ap
    graph.max_keys = max_keys
    graph.length = length
    return graph


class PlanPriorityTests(unittest.TestCase):
    def test_field_candidate_indices_have_distinct_reproducible_seeds(self):
        first = _field_candidate_seed(0, 22, 9)
        second = _field_candidate_seed(1, 22, 9)

        self.assertNotEqual(first, second)
        self.assertEqual(first, _field_candidate_seed(0, 22, 9))

    def test_equal_ap_ignores_keys_and_prefers_distance(self):
        short_but_key_heavy = SimpleNamespace(
            ap=1000, max_keys=5, length=100)
        longer_but_executable = SimpleNamespace(
            ap=1000, max_keys=3, length=120)

        best = min(
            [short_but_key_heavy, longer_but_executable],
            key=_result_priority)

        self.assertIs(best, short_but_key_heavy)

    def test_ap_remains_primary_objective(self):
        lower_ap = SimpleNamespace(ap=999, max_keys=1, length=10)
        higher_ap = SimpleNamespace(ap=1000, max_keys=5, length=100)

        best = min([lower_ap, higher_ap], key=_result_priority)

        self.assertIs(best, higher_ap)

    def test_route_shortlist_keeps_max_ap_regardless_of_keys(self):
        best_first = make_result(1000, 3, 200, [(0, 1), (1, 2)])
        best_second = make_result(1000, 3, 300, [(0, 2), (2, 1)])
        lower_ap = make_result(999, 1, 10, [(1, 0)])
        more_keys = make_result(1000, 4, 20, [(2, 0)])

        selected = _select_route_candidates(
            [lower_ap, more_keys, best_second, best_first], 3)

        self.assertEqual(selected, [more_keys, best_first, best_second])

    def test_route_shortlist_removes_duplicate_ordered_plans(self):
        first = make_result(1000, 3, 100, [(0, 1), (1, 2)])
        duplicate = make_result(1000, 3, 110, [(0, 1), (1, 2)])
        different = make_result(1000, 3, 120, [(1, 2), (0, 1)])

        selected = _select_route_candidates(
            [first, duplicate, different], 3)

        self.assertEqual(selected, [first, different])

    def test_route_shortlist_rejects_failed_generation(self):
        failed = make_result(-1, np.inf, np.inf, [])

        with self.assertRaisesRegex(ValueError, 'no valid plans'):
            _select_route_candidates([failed], 3)

    def test_executable_shortlist_falls_back_to_lower_ap_tier(self):
        invalid_high_ap = make_result(1000, 3, 100, [(0, 1)])
        executable_lower_ap = make_result(900, 3, 200, [(1, 0)])
        invalid_high_ap.reject_route = True

        class FakeRouter:
            def __init__(self, graph, portals_dists, num_agents=1):
                self.graph = graph

            def route_agents(self):
                if getattr(self.graph, 'reject_route', False):
                    raise ValueError('Link closes too many Fields')
                return []

        with patch('maxfield.plan.Router', FakeRouter):
            selected = _select_executable_route_candidates(
                [executable_lower_ap, invalid_high_ap], 1,
                np.zeros((2, 2), dtype=int))

        self.assertEqual(selected, [executable_lower_ap])
        self.assertEqual(
            invalid_high_ap.validation_error,
            'Link closes too many Fields')

    def test_invalid_duplicate_does_not_hide_executable_candidate(self):
        invalid = make_result(1000, 3, 100, [(0, 1)])
        executable = make_result(1000, 3, 110, [(0, 1)])
        invalid.reject_route = True

        class FakeRouter:
            def __init__(self, graph, portals_dists, num_agents=1):
                self.graph = graph

            def route_agents(self):
                if getattr(self.graph, 'reject_route', False):
                    raise ValueError('invalid generated metadata')
                return []

        with patch('maxfield.plan.Router', FakeRouter):
            selected = _select_executable_route_candidates(
                [invalid, executable], 1,
                np.zeros((2, 2), dtype=int))

        self.assertEqual(selected, [executable])

    def test_actual_multi_agent_time_selects_final_graph(self):
        shorter_walk = make_result(1000, 3, 100, [(0, 1)])
        faster_agents = make_result(1000, 3, 120, [(0, 1)])
        shorter_walk.test_build_time = 200
        faster_agents.test_build_time = 140

        class FakeRouter:
            budgets = []

            def __init__(self, graph, portals_dists, num_agents,
                         max_route_solutions, max_route_runtime):
                self.graph = graph
                self.used_safe_fallback = False
                self.validation_error = None
                self.budgets.append(
                    (max_route_solutions, max_route_runtime))

            def route_agents(self):
                return [{
                    'agent': 0,
                    'location': 0,
                    'arrive': self.graph.test_build_time - 30,
                    'link': 1,
                    'depart': self.graph.test_build_time,
                }]

        plan = Plan.__new__(Plan)
        plan.graph = shorter_walk
        plan.route_candidates = [shorter_walk, faster_agents]
        plan.portals_dists = np.zeros((2, 2), dtype=int)
        plan.num_agents = 2
        plan.verbose = False
        plan.assignments = None
        plan.build_time = np.inf

        with patch('maxfield.plan.Router', FakeRouter):
            plan.route_agents(max_route_solutions=20,
                              max_route_runtime=10)

        self.assertIs(plan.graph, faster_agents)
        self.assertEqual(plan.build_time, 140)
        self.assertEqual(plan.assignments[0]['depart'], 140)
        self.assertEqual(FakeRouter.budgets, [(10, 5), (10, 5)])


if __name__ == '__main__':
    unittest.main()
