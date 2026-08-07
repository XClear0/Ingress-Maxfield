import unittest

import networkx as nx
import numpy as np

from maxfield.field import Field
from maxfield.splitter import plan_field_splits


class SplitterBeamSearchTests(unittest.TestCase):
    def test_complete_plans_use_every_interior_portal_once(self):
        portals_gno = np.array([
            [0.0, 0.0],
            [10.0, 0.0],
            [0.0, 10.0],
            [2.0, 2.0],
            [6.0, 1.0],
            [1.0, 6.0],
            [3.2, 2.7],
        ])
        graph = nx.DiGraph()
        for portal in range(len(portals_gno)):
            graph.add_node(portal, keys=0, sbul=False)
        graph.link_order = []

        np.random.seed(1)
        plans = plan_field_splits(
            Field([0, 1, 2], exterior=True),
            graph, portals_gno, beam_width=4)

        self.assertEqual(len(plans), 4)
        for root in plans:
            fields = [root]
            splitters = []
            num_fields = 0
            while fields:
                field = fields.pop()
                num_fields += 1
                if field.splitter is not None:
                    splitters.append(field.splitter)
                fields.extend(field.children)

            self.assertEqual(set(splitters), {3, 4, 5, 6})
            self.assertEqual(len(splitters), 4)
            # One root field plus three new children per splitter.
            self.assertEqual(num_fields, 13)

    def test_empty_triangle_needs_no_search(self):
        portals_gno = np.array([
            [0.0, 0.0],
            [10.0, 0.0],
            [0.0, 10.0],
        ])
        graph = nx.DiGraph()
        for portal in range(3):
            graph.add_node(portal, keys=0, sbul=False)

        plans = plan_field_splits(
            Field([0, 1, 2], exterior=True),
            graph, portals_gno, beam_width=4)

        self.assertEqual(len(plans), 1)
        self.assertIsNone(plans[0].splitter)
        self.assertEqual(plans[0].children, [])

    def test_zero_width_disables_beam_search(self):
        portals_gno = np.array([
            [0.0, 0.0],
            [10.0, 0.0],
            [0.0, 10.0],
            [2.0, 2.0],
        ])
        graph = nx.DiGraph()
        for portal in range(4):
            graph.add_node(portal, keys=0, sbul=False)

        plans = plan_field_splits(
            Field([0, 1, 2], exterior=True),
            graph, portals_gno, beam_width=0)

        self.assertEqual(plans, [])


if __name__ == '__main__':
    unittest.main()
