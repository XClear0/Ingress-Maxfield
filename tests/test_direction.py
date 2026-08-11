import unittest

import networkx as nx

from maxfield.direction import optimize_link_directions


def make_graph(num_portals, keys=None):
    graph = nx.DiGraph()
    keys = keys or {}
    for portal in range(num_portals):
        graph.add_node(
            portal, keys=keys.get(portal, 0), sbul=False)
    graph.link_order = []
    return graph


def add_link(graph, origin, target, reversible, order):
    graph.add_edge(
        origin, target, order=order, reversible=reversible,
        fields=[], depends=[])
    graph.link_order.append((origin, target))


class DirectionOptimizationTests(unittest.TestCase):
    def test_preserves_feasible_directions_without_key_balancing(self):
        graph = make_graph(4)
        add_link(graph, 1, 0, True, 0)
        add_link(graph, 2, 0, True, 1)
        add_link(graph, 3, 0, True, 2)

        result = optimize_link_directions(graph)

        self.assertEqual(result['max_keys'], 3)
        self.assertEqual(result['max_indegree'], 3)
        self.assertEqual(result['flips'], 0)
        self.assertEqual(graph.number_of_edges(), 3)
        self.assertEqual(max(dict(graph.in_degree()).values()), 3)
        self.assertEqual(sorted(graph.edges[edge]['order']
                                for edge in graph.edges), [0, 1, 2])
        self.assertEqual(set(graph.link_order), set(graph.edges))

    def test_key_inventory_does_not_change_orientation(self):
        without_keys = make_graph(4)
        with_keys = make_graph(4, keys={0: 3, 1: 20})
        for graph in (without_keys, with_keys):
            add_link(graph, 1, 0, True, 0)
            add_link(graph, 2, 0, True, 1)
            add_link(graph, 3, 0, True, 2)

        optimize_link_directions(without_keys)
        optimize_link_directions(with_keys)

        self.assertEqual(set(without_keys.edges), set(with_keys.edges))

    def test_respects_fixed_outbound_limit(self):
        graph = make_graph(10)
        for target in range(1, 9):
            add_link(graph, 0, target, False, target-1)
        add_link(graph, 9, 0, True, 8)

        result = optimize_link_directions(graph)

        self.assertEqual(result['flips'], 0)
        self.assertTrue(graph.has_edge(9, 0))
        self.assertEqual(graph.out_degree(0), 8)


if __name__ == '__main__':
    unittest.main()
