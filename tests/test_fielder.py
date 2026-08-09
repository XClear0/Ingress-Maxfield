import unittest

import networkx as nx
import numpy as np

from maxfield.field import Field, SearchLimitError
from maxfield.fielder import Fielder, anchor_variants, rank_field_candidates


def make_graph(num_portals, keys=None):
    graph = nx.DiGraph()
    keys = keys or {}
    for portal in range(num_portals):
        graph.add_node(
            portal, keys=keys.get(portal, 0), sbul=False)
    graph.link_order = []
    graph.firstgen_fields = []
    return graph


class FielderLookaheadTests(unittest.TestCase):
    def test_candidate_attempt_budget_stops_unbounded_retries(self):
        graph = make_graph(3)
        fielder = Fielder(
            graph, np.zeros((3, 2)), max_attempts=1)

        fielder.begin_attempt()

        with self.assertRaisesRegex(SearchLimitError, 'attempt budget'):
            fielder.begin_attempt()

    def test_anchor_variants_try_each_portal_once(self):
        variants = anchor_variants([4, 7, 9])

        self.assertEqual(variants, [
            [4, 7, 9],
            [7, 9, 4],
            [9, 4, 7],
        ])
        self.assertEqual({variant[0] for variant in variants}, {4, 7, 9})
        self.assertTrue(all(set(variant) == {4, 7, 9}
                            for variant in variants))

    def test_trial_ranking_does_not_mutate_live_graph(self):
        portals_gno = np.array([
            [0.0, 0.0],
            [10.0, 0.0],
            [0.0, 10.0],
            [2.0, 2.0],
        ])
        graph = make_graph(4)
        candidates = [
            Field([0, 1, 2], exterior=True),
            Field([1, 2, 0], exterior=True),
            Field([2, 0, 1], exterior=True),
        ]
        for candidate in candidates:
            candidate.get_contents(portals_gno)
            candidate.split(3)

        ranked = rank_field_candidates(
            graph, portals_gno, candidates)

        self.assertEqual(len(ranked), 3)
        self.assertEqual(graph.number_of_edges(), 0)
        self.assertEqual(graph.link_order, [])
        self.assertEqual(graph.firstgen_fields, [])

    def test_ranking_accounts_for_keys_already_held(self):
        portals_gno = np.array([
            [0.0, 0.0],
            [10.0, 0.0],
            [0.0, 10.0],
            [2.0, 2.0],
        ])
        graph = make_graph(4, keys={0: 10})
        candidates = [
            Field([0, 1, 2], exterior=True),
            Field([1, 2, 0], exterior=True),
        ]
        for candidate in candidates:
            candidate.get_contents(portals_gno)
            candidate.split(3)

        ranked = rank_field_candidates(
            graph, portals_gno, candidates)

        # Rooting at portal 0 makes it the fixed origin of an interior jet
        # link, wasting its stocked-key advantage. Another root lets the
        # reversible links target portal 0 instead.
        self.assertEqual(ranked[0].vertices[0], 1)

    def test_field_contents_are_vectorized_and_cached_by_vertices(self):
        portals_gno = np.array([
            [0.0, 0.0],
            [10.0, 0.0],
            [0.0, 10.0],
            [2.0, 2.0],
            [8.0, 8.0],
        ])
        cache = {}
        first = Field([0, 1, 2])
        reversed_field = Field([2, 1, 0])

        first.get_contents(portals_gno, cache)
        reversed_field.get_contents(portals_gno, cache)

        self.assertEqual(first.contents, [3])
        self.assertEqual(reversed_field.contents, [3])
        self.assertEqual(cache[(0, 1, 2)], (3,))


if __name__ == '__main__':
    unittest.main()
