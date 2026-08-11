import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import networkx as nx
import numpy as np

from maxfield.field import Field
from maxfield.direction import optimize_link_directions
from maxfield.generator import Generator
from maxfield.linkstate import (existing_links, is_existing_link,
                                planned_in_degree, planned_links)
from maxfield.maxfield import read_plan_file, read_portal_file
from maxfield.plan import Plan
from maxfield.router import Router


def portal(name, lat, lon, keys=0, sbul=False):
    return {
        'name': name,
        'lat': lat,
        'lon': lon,
        'keys': keys,
        'sbul': sbul,
    }


class ExistingLinkInputTests(unittest.TestCase):
    def write_plan(self, text):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        filename = Path(directory.name) / 'portals.txt'
        filename.write_text(text, encoding='utf-8-sig')
        return filename

    def test_existing_link_ids_resolve_after_all_portals_are_read(self):
        filename = self.write_plan(
            'EXISTING_LINK; 0; 1\n'
            'Alpha; https://intel.ingress.com/intel?pll=1.0,2.0; 3\n'
            'Beta; https://intel.ingress.com/intel?pll=1.1,2.1\n')

        portals, links = read_plan_file(filename)

        self.assertEqual([item['name'] for item in portals],
                         ['Alpha', 'Beta'])
        self.assertEqual(links, [(0, 1)])
        self.assertEqual(len(read_portal_file(filename)), 2)

    def test_existing_link_endpoint_outside_planning_list_is_rejected(self):
        filename = self.write_plan(
            'Alpha; https://intel.ingress.com/intel?pll=1.0,2.0\n'
            'EXISTING_LINK; 0; 1\n')

        with self.assertRaisesRegex(
                ValueError,
                'Portal ID 1 is not in the planning Portal list'):
            read_plan_file(filename)

    def test_existing_link_endpoint_must_be_an_integer_id(self):
        filename = self.write_plan(
            'Alpha; https://intel.ingress.com/intel?pll=1.0,2.0\n'
            'Beta; https://intel.ingress.com/intel?pll=1.1,2.1\n'
            'EXISTING_LINK; 0; Beta\n')

        with self.assertRaisesRegex(ValueError, 'integer Portal IDs'):
            read_plan_file(filename)

    def test_duplicate_portal_names_are_unambiguous_with_ids(self):
        filename = self.write_plan(
            'Same Name; https://intel.ingress.com/intel?pll=1.0,2.0\n'
            'Same Name; https://intel.ingress.com/intel?pll=1.1,2.1\n'
            'EXISTING_LINK; 0; 1\n')

        portals, links = read_plan_file(filename)

        self.assertEqual([item['name'] for item in portals],
                         ['Same Name', 'Same Name'])
        self.assertEqual(links, [(0, 1)])

    def test_duplicate_undirected_existing_link_is_rejected(self):
        filename = self.write_plan(
            'Alpha; https://intel.ingress.com/intel?pll=1.0,2.0\n'
            'Beta; https://intel.ingress.com/intel?pll=1.1,2.1\n'
            'EXISTING_LINK; 0; 1\n'
            'EXISTING_LINK; 1; 0\n')

        with self.assertRaisesRegex(ValueError, 'duplicate existing Link'):
            read_plan_file(filename)


class ExistingLinkPlanningTests(unittest.TestCase):
    def test_continuation_planner_preserves_links_and_is_executable(self):
        portals = [
            portal('A', 0.0, 0.0),
            portal('B', 0.0, 0.01),
            portal('C', 0.01, 0.0),
            portal('Inside', 0.003, 0.003),
            portal('Outside', 0.012, 0.012),
        ]
        retained = [(0, 1), (1, 2), (2, 0)]
        plan = Plan(portals, existing_links=retained)

        graph = Generator(plan).generate_continuation_fallback(
            topology_search_runtime=0)
        assignments = Router(graph, plan.portals_dists).route_agents()

        self.assertGreater(graph.ap, 0)
        self.assertTrue(graph.continuation_fallback)
        self.assertEqual(existing_links(graph), retained)
        self.assertEqual(len(assignments), graph.num_links)
        self.assertTrue(all(field.contents is not None
                            for field in graph.firstgen_fields))
        assigned_links = {
            (assignment['location'], assignment['link'])
            for assignment in assignments}
        self.assertTrue(set(retained).isdisjoint(assigned_links))

    def test_dense_existing_mesh_selects_continuation_directly(self):
        portals = [
            portal('A', 0.0, 0.0),
            portal('B', 0.0, 0.01),
            portal('C', 0.01, 0.0),
            portal('D', 0.0027, 0.0027),
            portal('E', 0.0008, 0.0040),
            portal('F', 0.00025, 0.0050),
            portal('Outside', 0.012, 0.012),
        ]
        retained = [
            (0, 1), (1, 2), (2, 0),
            (3, 0), (3, 1), (3, 2),
            (4, 0), (4, 1), (4, 3),
            (5, 0), (5, 1), (5, 4),
        ]
        plan = Plan(portals, existing_links=retained)

        self.assertTrue(plan.prefer_continuation_planner)
        with patch.object(
                Generator, 'generate',
                side_effect=AssertionError('legacy search was used')):
            plan.optimize(
                num_field_iterations=4, num_cpus=1,
                splitter_beam_width=0, max_field_attempts=8,
                topology_search_runtime=0)

        self.assertTrue(plan.graph.continuation_fallback)
        self.assertGreaterEqual(plan.graph.ap, 0)

    def test_existing_outbound_capacity_forces_new_link_direction(self):
        graph = nx.DiGraph()
        for item in range(10):
            graph.add_node(
                item, keys=0, sbul=False,
                under_existing_field=False)
        for order, destination in enumerate(range(1, 9)):
            graph.add_edge(
                0, destination, order=-1, reversible=False,
                fields=[], depends=[], existing=True,
                existing_order=order)
        graph.add_edge(
            0, 9, order=0, reversible=True,
            fields=[], depends=[], existing=False)
        graph.link_order = [(0, 9)]

        optimize_link_directions(graph)

        self.assertTrue(graph.has_edge(9, 0))
        self.assertEqual(graph.out_degree(0), 8)
        self.assertEqual(planned_in_degree(graph, 0), 1)

    def test_existing_outbound_over_current_limit_allows_only_inbound(self):
        graph = nx.DiGraph()
        for item in range(11):
            graph.add_node(
                item, keys=0, sbul=False,
                under_existing_field=False)
        for order, destination in enumerate(range(1, 10)):
            graph.add_edge(
                0, destination, order=-1, reversible=False,
                fields=[], depends=[], existing=True,
                existing_order=order)
        graph.add_edge(
            0, 10, order=0, reversible=True,
            fields=[], depends=[], existing=False)
        graph.link_order = [(0, 10)]

        optimize_link_directions(graph)

        self.assertTrue(graph.has_edge(10, 0))
        self.assertEqual(graph.out_degree(0), 9)
        self.assertEqual(planned_in_degree(graph, 0), 1)

    def test_existing_inbound_link_needs_no_additional_key(self):
        graph = nx.DiGraph()
        for item in range(3):
            graph.add_node(
                item, keys=0, sbul=False,
                under_existing_field=False)
        graph.add_edge(
            1, 0, order=-1, reversible=False,
            fields=[], depends=[], existing=True, existing_order=0)
        graph.add_edge(
            2, 0, order=0, reversible=False,
            fields=[], depends=[], existing=False)
        graph.link_order = [(2, 0)]

        result = optimize_link_directions(graph)

        self.assertEqual(result['max_keys'], 1)
        self.assertEqual(planned_in_degree(graph, 0), 1)

    def test_long_reversible_link_is_forced_inbound_under_existing_field(self):
        graph = nx.DiGraph()
        graph.add_node(
            0, keys=0, sbul=False, under_existing_field=True)
        graph.add_node(
            1, keys=0, sbul=False, under_existing_field=False)
        distances = np.array([[0, 2500], [2500, 0]])
        graph.graph['portals_dists'] = distances
        graph.add_edge(
            0, 1, order=0, reversible=True,
            fields=[], depends=[], existing=False)
        graph.link_order = [(0, 1)]

        optimize_link_directions(graph)

        self.assertTrue(graph.has_edge(1, 0))
        self.assertFalse(graph.has_edge(0, 1))

    def test_long_reversible_link_already_inbound_remains_valid(self):
        graph = nx.DiGraph()
        graph.add_node(
            0, keys=0, sbul=False, under_existing_field=True)
        graph.add_node(
            1, keys=0, sbul=False, under_existing_field=False)
        distances = np.array([[0, 2500], [2500, 0]])
        graph.graph['portals_dists'] = distances
        graph.add_edge(
            1, 0, order=0, reversible=True,
            fields=[], depends=[], existing=False)
        graph.link_order = [(1, 0)]

        optimize_link_directions(graph)

        self.assertTrue(graph.has_edge(1, 0))
        self.assertFalse(graph.has_edge(0, 1))

    def test_crossing_existing_links_are_rejected(self):
        portals = [
            portal('SW', 0.0, 0.0),
            portal('SE', 0.0, 0.01),
            portal('NE', 0.01, 0.01),
            portal('NW', 0.01, 0.0),
        ]

        with self.assertRaisesRegex(ValueError, 'crosses'):
            Plan(portals, existing_links=[(0, 2), (1, 3)])

    def test_existing_diagonal_is_reused_without_link_ap_or_keys(self):
        portals = [
            portal('SW', 0.0, 0.0),
            portal('SE', 0.0, 0.01),
            portal('NE', 0.01, 0.01),
            portal('NW', 0.01, 0.0),
        ]
        np.random.seed(20260808)
        plan = Plan(portals, existing_links=[(0, 2)])

        graph = Generator(plan).generate(0)

        self.assertGreaterEqual(graph.ap, 0)
        self.assertEqual(existing_links(graph), [(0, 2)])
        self.assertTrue(is_existing_link(graph, (0, 2)))
        self.assertEqual(graph.num_existing_links, 1)
        self.assertEqual(graph.num_links, 4)
        self.assertEqual(graph.num_fields, 2)
        self.assertEqual(graph.ap_links, 4 * 313)
        self.assertEqual(sum(planned_in_degree(graph, item)
                             for item in graph.nodes), 4)

        router = Router(graph, plan.portals_dists)
        assignments = router.route_agents()
        assigned_links = {
            (assignment['location'], assignment['link'])
            for assignment in assignments}
        self.assertEqual(len(assignments), 4)
        self.assertNotIn((0, 2), assigned_links)

    def test_existing_triangle_is_active_and_new_inner_fields_count(self):
        portals = [
            portal('A', 0.0, 0.0),
            portal('B', 0.0, 0.01),
            portal('C', 0.01, 0.0),
            portal('Inside', 0.003, 0.003),
        ]
        np.random.seed(20260808)
        plan = Plan(
            portals, existing_links=[(0, 1), (1, 2), (2, 0)])

        self.assertEqual(len(plan.graph.preexisting_fields), 1)
        self.assertTrue(plan.graph.nodes[3]['under_existing_field'])

        graph = Generator(plan).generate(0)

        self.assertGreaterEqual(graph.ap, 0)
        self.assertEqual(graph.num_existing_links, 3)
        self.assertEqual(graph.num_existing_fields, 1)
        self.assertEqual(graph.num_links, 3)
        self.assertEqual(graph.num_fields, 3)
        self.assertEqual(graph.num_existing_portals, 3)
        self.assertEqual(graph.ap_portals, 1750)
        self.assertEqual(len(planned_links(graph)), 3)

    def test_fully_existing_triangle_requires_no_new_actions(self):
        portals = [
            portal('A', 0.0, 0.0),
            portal('B', 0.0, 0.01),
            portal('C', 0.01, 0.0),
        ]
        plan = Plan(
            portals, existing_links=[(0, 1), (1, 2), (2, 0)])

        graph = Generator(plan).generate(0)
        assignments = Router(graph, plan.portals_dists).route_agents()

        self.assertEqual(graph.num_existing_links, 3)
        self.assertEqual(graph.num_existing_fields, 1)
        self.assertEqual(graph.num_existing_portals, 3)
        self.assertEqual(graph.num_links, 0)
        self.assertEqual(graph.num_fields, 0)
        self.assertEqual(graph.ap, 0)
        self.assertEqual(assignments, [])

    def test_existing_edges_can_close_a_new_field(self):
        graph = nx.DiGraph()
        for item in range(3):
            graph.add_node(item, keys=0, sbul=False)
        graph.add_edge(0, 1, order=-1, reversible=False,
                       fields=[], depends=[], existing=True)
        graph.add_edge(1, 2, order=-1, reversible=False,
                       fields=[], depends=[], existing=True)
        graph.add_edge(2, 0, order=0, reversible=False,
                       fields=[], depends=[], existing=False)
        field = Field([0, 1, 2])

        field.assign_fields_to_links(graph)

        self.assertEqual(graph.edges[2, 0]['fields'], [[0, 1, 2]])
        self.assertEqual(graph.edges[2, 0]['depends'], [])


class ExistingFieldRuleTests(unittest.TestCase):
    def test_long_link_from_inside_existing_field_is_rejected(self):
        graph = nx.DiGraph()
        for item in range(4):
            graph.add_node(item, keys=0, sbul=False)
        for order, link in enumerate(((0, 1), (1, 2), (2, 0))):
            graph.add_edge(*link, order=-1, reversible=False,
                           fields=[], depends=[], existing=True,
                           existing_order=order)
        graph.add_edge(3, 0, order=0, reversible=False,
                       fields=[], depends=[], existing=False)
        existing_field = Field([0, 1, 2])
        existing_field.contents = [3]
        graph.preexisting_fields = [existing_field]
        graph.firstgen_fields = []
        graph.num_fields = 0

        distances = np.zeros((4, 4), dtype=int)
        distances[3, 0] = 2000
        distances[0, 3] = 2000
        assignment = [{
            'agent': 0,
            'location': 3,
            'arrive': 0,
            'link': 0,
            'depart': 30,
        }]

        router = Router(graph, distances)
        with self.assertRaisesRegex(ValueError,
                                    'originates under active field'):
            router.validate_assignments(assignment)


if __name__ == '__main__':
    unittest.main()
