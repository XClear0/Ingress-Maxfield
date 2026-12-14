import copy
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import networkx as nx
import numpy as np

from maxfield.cli import main
from maxfield.direction import optimize_link_directions
from maxfield.generator import Generator
from maxfield.linkstate import planned_in_degree, preferred_key_count
from maxfield.plan import (Plan, _executable_upper_bound_signature,
                           _select_executable_route_candidates,
                           _select_route_candidates)
from maxfield.results import Results
from maxfield.router import Router


def make_graph(edges, preferred=0, ap=1000, length=100):
    graph = nx.DiGraph()
    graph.graph['prefer_key_portal'] = preferred
    for order, (origin, target) in enumerate(edges):
        graph.add_edge(origin, target, order=order, reversible=True,
                       fields=[], depends=[])
    nx.set_node_attributes(graph, False, 'sbul')
    nx.set_node_attributes(graph, 0, 'keys')
    graph.firstgen_fields = []
    graph.link_order = list(edges)
    graph.ap = ap
    graph.length = length
    return graph


def make_portals():
    return [
        dict(name=name, lat=lat, lon=lon, keys=0, sbul=False)
        for name, lat, lon in (
            ('A', 0.0, 0.0), ('B', 0.0, 0.01),
            ('C', 0.01, 0.0), ('Center', 0.002, 0.002))
    ]


class PreferredKeyTests(unittest.TestCase):
    def test_orientation_targets_preferred_portal_instead_of_originating(self):
        graph = make_graph([(0, 1), (0, 2), (0, 3)])
        result = optimize_link_directions(graph, prefer_key_portal=0)

        self.assertEqual(result['flips'], 3)
        self.assertEqual(preferred_key_count(graph), 3)
        self.assertEqual(set(graph.edges), {(1, 0), (2, 0), (3, 0)})
        self.assertEqual(graph.link_order, [(1, 0), (2, 0), (3, 0)])

    def test_inventory_does_not_cap_preferred_key_usage(self):
        graph = make_graph([(0, 1), (0, 2), (0, 3)])
        graph.nodes[0]['keys'] = 1
        optimize_link_directions(graph, prefer_key_portal=0)

        self.assertEqual(preferred_key_count(graph), 3)

    def test_existing_links_stay_fixed_and_do_not_use_new_keys(self):
        graph = make_graph([(0, 1), (0, 2), (3, 0)])
        graph.edges[0, 1]['existing'] = True
        graph.edges[3, 0]['existing'] = True
        optimize_link_directions(graph, prefer_key_portal=0)

        self.assertTrue(graph.has_edge(0, 1))
        self.assertTrue(graph.has_edge(3, 0))
        self.assertEqual(preferred_key_count(graph), 1)

    def test_preference_respects_source_outbound_capacity(self):
        graph = make_graph([(1, target) for target in range(2, 10)] + [(0, 1)])
        for target in range(2, 10):
            graph.edges[1, target]['reversible'] = False
        optimize_link_directions(graph, prefer_key_portal=0)

        self.assertTrue(graph.has_edge(0, 1))
        self.assertEqual(graph.out_degree(1), 8)
        self.assertEqual(preferred_key_count(graph), 0)

    def test_preference_respects_long_links_under_existing_fields(self):
        graph = make_graph([(0, 1)])
        graph.nodes[1]['under_existing_field'] = True
        graph.graph['portals_dists'] = np.array([[0, 3000], [3000, 0]])
        optimize_link_directions(graph, prefer_key_portal=0)

        self.assertTrue(graph.has_edge(0, 1))

    def test_ap_ranks_before_key_usage_and_key_usage_before_distance(self):
        more_keys = make_graph([(1, 0), (2, 0)], length=200)
        shorter = make_graph([(1, 0), (0, 2)], length=10)
        lower_ap = make_graph([(1, 0), (2, 0), (3, 0)], ap=999)

        self.assertEqual(
            _select_route_candidates([shorter, lower_ap, more_keys], 3),
            [more_keys])

    def test_invalid_preferred_tier_keeps_executable_same_ap_fallback(self):
        invalid = make_graph([(1, 0), (2, 0)])
        executable = make_graph([(1, 0), (0, 2)])

        with patch('maxfield.plan.Router') as router:
            router.return_value.route_agents.side_effect = [
                ValueError('invalid field order'), []]
            selected = _select_executable_route_candidates(
                [executable, invalid], 2, np.zeros((3, 3), dtype=int))

        self.assertEqual(selected, [executable])

    def test_ap_bound_does_not_stop_secondary_key_search(self):
        graph = make_graph([(1, 0)])
        self.assertIsNone(_executable_upper_bound_signature(graph, 1000, None))

    def test_portal_id_validation_includes_zero_and_rejects_invalid_ids(self):
        self.assertEqual(Plan(make_portals(), prefer_key_portal=0).
                         graph.graph['prefer_key_portal'], 0)
        for invalid in (-1, 4, '0', 1.5, True):
            with self.subTest(portal_id=invalid):
                with self.assertRaisesRegex(ValueError, 'Portal ID'):
                    Plan(make_portals(), prefer_key_portal=invalid)

    def test_unsafe_preferred_orientation_retains_original(self):
        plan = Plan(make_portals(), prefer_key_portal=0)
        graph = make_graph([(0, 1), (0, 2)])
        original_edges = set(graph.edges)

        with patch('maxfield.router.Router') as router:
            router.return_value.route_agents.side_effect = ValueError('unsafe')
            with patch('maxfield.generator.continuous_order', return_value=None):
                result = Generator(plan)._prefer_portal_keys(graph)

        self.assertIs(result, graph)
        self.assertEqual(set(graph.edges), original_edges)

    def test_multi_agent_finish_time_does_not_override_key_preference(self):
        plan = Plan(make_portals(), num_agents=2, prefer_key_portal=0)
        more_keys = make_graph([(1, 0), (2, 0)], length=200)
        fewer_keys = make_graph([(1, 0), (0, 2)], length=100)
        plan.route_candidates = [fewer_keys, more_keys]

        class FakeRouter:
            def __init__(self, graph, *args, **kwargs):
                self.graph = graph
                self.used_safe_fallback = False
                self.validation_error = None

            def route_agents(self):
                return [
                    dict(agent=0, location=origin, link=target,
                         arrive=index * self.graph.length,
                         depart=(index + 1) * self.graph.length)
                    for index, (origin, target) in enumerate(self.graph.edges)
                ]

        with patch('maxfield.plan.Router', FakeRouter):
            with redirect_stdout(io.StringIO()):
                plan.route_agents()

        self.assertIs(plan.graph, more_keys)

    def test_existing_triangle_plan_uses_center_keys_and_reports_usage(self):
        plan = Plan(make_portals(), existing_links=[(0, 1), (1, 2), (2, 0)],
                    prefer_key_portal=3)
        with redirect_stdout(io.StringIO()):
            plan.optimize(num_field_iterations=4, num_cpus=1,
                          splitter_beam_width=0, max_field_attempts=16,
                          topology_search_runtime=0)
            plan.route_agents()

        self.assertEqual(preferred_key_count(plan.graph), 3)
        self.assertEqual(plan.graph.ap, plan.ap_bound['ap'])
        self.assertEqual(plan.graph.num_fields, 3)
        Router(plan.graph, plan.portals_dists).validate_assignments(plan.assignments)
        self.assertEqual(
            sum(action['link'] == 3 for action in plan.assignments), 3)

        with tempfile.TemporaryDirectory() as directory:
            Results(plan, outdir=directory).key_prep()
            report = Path(directory, 'key_preparation.txt').read_text()
        self.assertIn('Preferred key Portal #3: 3 keys used', report)

    def test_default_direction_behavior_stays_inventory_independent(self):
        graph = make_graph([(0, 1), (0, 2), (0, 3)])
        original = copy.deepcopy(graph)
        optimize_link_directions(graph)

        self.assertEqual(set(graph.edges), set(original.edges))
        self.assertEqual(planned_in_degree(graph, 0), 0)

    @patch('maxfield.cli.maxfield_module.maxfield')
    def test_cli_passes_zero_based_preference(self, run_maxfield):
        main(['portals.txt', '--prefer_key_portal', '0'])
        self.assertEqual(run_maxfield.call_args.kwargs['prefer_key_portal'], 0)

    def test_public_entry_point_with_parallel_candidates(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, '-B', str(root / 'bin' / 'maxfield-plan'),
                 str(root / 'example' / 'example_portals.txt'),
                 '--prefer_key_portal', '0', '--num_cpus', '2',
                 '--num_field_iterations', '4', '--splitter_beam_width', '0',
                 '--max_field_attempts', '16', '--topology_search_runtime', '0',
                 '--outdir', directory],
                cwd=root, env=dict(os.environ, PYTHONPATH=str(root)),
                capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('Preferred key Portal #0', result.stdout)
            report = Path(directory, 'key_preparation.txt').read_text()
            self.assertIn('Preferred key Portal #0', report)


if __name__ == '__main__':
    unittest.main()
