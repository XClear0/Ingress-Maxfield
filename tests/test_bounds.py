import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import networkx as nx

from maxfield.bounds import theoretical_ap_upper_bound
from maxfield.generator import Generator
from maxfield.plan import Plan


def portal(name, lat, lon):
    return {
        'name': name,
        'lat': lat,
        'lon': lon,
        'keys': 0,
        'sbul': False,
    }


class APUpperBoundTests(unittest.TestCase):
    def test_one_interior_portal_planar_upper_bound(self):
        graph = nx.DiGraph()
        for item in range(4):
            graph.add_node(item, sbul=False)
        graph.preexisting_fields = []

        bound = theoretical_ap_upper_bound(graph, hull_portal_count=3)

        self.assertEqual(bound['new_link_upper'], 6)
        self.assertEqual(bound['new_field_upper'], 4)
        self.assertEqual(bound['ap'], 4 * 1750 + 6 * 313 + 4 * 1250)

    def test_existing_triangle_ap_is_not_counted_again(self):
        graph = nx.DiGraph()
        for item in range(4):
            graph.add_node(item, sbul=False)
        for order, link in enumerate(((0, 1), (1, 2), (2, 0))):
            graph.add_edge(
                *link, existing=True, existing_order=order)
        graph.preexisting_fields = [object()]

        bound = theoretical_ap_upper_bound(graph, hull_portal_count=3)

        self.assertEqual(bound['new_portal_count'], 1)
        self.assertEqual(bound['new_link_upper'], 3)
        self.assertEqual(bound['new_field_upper'], 3)
        self.assertEqual(bound['ap'], 1750 + 3 * 313 + 3 * 1250)

    def test_result_reports_zero_gap_when_bound_is_reached(self):
        portals = [
            portal('A', 0.0, 0.0),
            portal('B', 0.0, 0.01),
            portal('C', 0.01, 0.0),
        ]
        plan = Plan(portals)

        output = io.StringIO()
        with redirect_stdout(output):
            plan.optimize(
                num_field_iterations=1, num_cpus=1,
                splitter_beam_width=0, max_field_attempts=16,
                topology_search_runtime=0)

        self.assertEqual(plan.graph.ap_upper_gap, 0)
        self.assertIn('maximum AP proven', output.getvalue())

    def test_field_generation_stops_after_executable_bound(self):
        portals = [
            portal('A', 0.0, 0.0),
            portal('B', 0.0, 0.01),
            portal('C', 0.01, 0.0),
        ]
        plan = Plan(portals)
        generator = Generator(plan)

        with patch.object(
                Generator, 'generate',
                side_effect=generator.generate) as generate:
            with redirect_stdout(io.StringIO()):
                plan.optimize(
                    num_field_iterations=20, num_cpus=1,
                    splitter_beam_width=0, max_field_attempts=16,
                    topology_search_runtime=0)

        self.assertEqual(generate.call_count, 1)
        self.assertEqual(plan.graph.ap_upper_gap, 0)


if __name__ == '__main__':
    unittest.main()
