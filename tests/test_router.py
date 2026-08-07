import re
import unittest
from pathlib import Path

import networkx as nx
import numpy as np

from maxfield.field import Field
from maxfield.generator import Generator, reset
from maxfield.plan import Plan
from maxfield.router import Router, _COMMTIME


class RouterDependencyTests(unittest.TestCase):
    def test_non_adjacent_dependency_is_enforced(self):
        graph = nx.DiGraph()
        links = [(0, 1), (2, 3), (4, 5)]
        for order, link in enumerate(links):
            graph.add_edge(*link, order=order, reversible=False,
                           fields=[], depends=[])
        graph.edges[links[2]]['depends'].append(links[0])

        router = Router(graph, np.zeros((6, 6), dtype=int),
                        num_agents=2, max_route_solutions=100,
                        max_route_runtime=2)
        assignments = router.route_agents()
        router.validate_assignments(assignments)

        assignments_by_link = {
            (assignment['location'], assignment['link']): assignment
            for assignment in assignments
        }
        prerequisite = assignments_by_link[links[0]]
        dependent = assignments_by_link[links[2]]
        self.assertGreaterEqual(
            dependent['arrive'], prerequisite['depart'] + _COMMTIME)

    def test_validator_rejects_more_than_two_fields_per_link(self):
        graph = nx.DiGraph()
        links = [
            (0, 2), (1, 2),
            (0, 3), (1, 3),
            (0, 4), (1, 4),
            (0, 1),
        ]
        for order, link in enumerate(links):
            graph.add_edge(*link, order=order, reversible=False,
                           fields=[], depends=[])
        graph.firstgen_fields = [
            Field([0, 1, 2]),
            Field([0, 1, 3]),
            Field([0, 1, 4]),
        ]
        graph.num_fields = 3

        assignments = []
        for order, link in enumerate(links):
            assignments.append({
                'agent': 0,
                'location': link[0],
                'arrive': order * 30,
                'link': link[1],
                'depart': (order + 1) * 30,
            })

        router = Router(graph, np.zeros((5, 5), dtype=int))
        with self.assertRaisesRegex(ValueError,
                                    'more than two fields'):
            router.validate_assignments(assignments)


class RouterExampleIntegrationTests(unittest.TestCase):
    @staticmethod
    def read_example_portals():
        filename = (Path(__file__).parents[1] / 'example' /
                    'example_portals.txt')
        portals = []
        for raw_line in filename.read_text(encoding='utf-8').splitlines():
            parts = [part.strip() for part in raw_line.split(';')]
            coordinates = re.search(
                r'pll=([-0-9.]+),([-0-9.]+)', parts[1])
            portals.append({
                'name': parts[0],
                'lat': float(coordinates.group(1)),
                'lon': float(coordinates.group(2)),
                'keys': 0,
                'sbul': False,
            })
        return portals

    def test_three_agent_route_preserves_all_example_fields(self):
        np.random.seed(20260807)
        plan = Plan(self.read_example_portals(), num_agents=3)
        graph = Generator(plan).generate(0)
        self.assertEqual(graph.num_links, 45)
        self.assertEqual(graph.num_fields, 40)

        router = Router(graph, plan.portals_dists, num_agents=3,
                        max_route_solutions=100,
                        max_route_runtime=2)
        assignments = router.route_agents()
        self.assertTrue(router.validate_assignments(assignments))

        for order, assignment in enumerate(assignments):
            graph.edges[assignment['location'],
                        assignment['link']]['order'] = order
        reset(graph)

        completed_fields = [len(graph.edges[link]['fields'])
                            for link in graph.edges]
        self.assertEqual(sum(completed_fields), 40)
        self.assertLessEqual(max(completed_fields), 2)


if __name__ == '__main__':
    unittest.main()
