import time
import unittest
from unittest.mock import patch

import networkx as nx
import numpy as np

from maxfield.continuation import (_flip_candidates, continuous_order,
                                   explore_topologies, improve_topology,
                                   schedule_topology, triangle_set)


class ContinuationTopologyTests(unittest.TestCase):
    def setUp(self):
        # A local planar patch whose 0-1 diagonal has two face neighbors,
        # while the opposite 3-4 diagonal participates in four triangles.
        self.coords = np.array([
            [-97.5067, 422.1520],
            [-108.5251, 455.0658],
            [-186.7954, 496.0978],
            [-196.2952, 451.9536],
            [-75.5639, 452.8416],
            [-26.5496, 385.2349],
        ])
        differences = self.coords[:, None, :] - self.coords[None, :, :]
        self.distances = np.rint(
            np.sqrt(np.sum(differences ** 2, axis=2)) * 100).astype(int)
        self.retained = set()
        self.planned = {
            (0, 1), (0, 3), (0, 4), (0, 5),
            (1, 2), (1, 3), (1, 4),
            (2, 3), (2, 4), (3, 5), (4, 5),
        }

    def test_positive_flip_increases_fields_and_remains_schedulable(self):
        improved, diagnostics = improve_topology(
            6, self.retained, self.planned,
            self.coords, self.distances, max_flips=1)

        self.assertEqual(diagnostics['triangle_gain'], 2)
        self.assertIn((3, 4), improved)
        self.assertNotIn((0, 1), improved)
        schedule = schedule_topology(
            6, self.retained, improved, self.distances)
        self.assertIsNotNone(schedule)
        self.assertTrue(all(len(common) <= 2
                            for _, common in schedule))
        self.assertEqual(sum(len(common) for _, common in schedule), 8)

    def test_incremental_flip_delta_matches_full_triangle_count(self):
        candidates = _flip_candidates(
            6, self.retained, self.planned,
            self.coords, self.distances)
        delta, old_link, new_link, _ = next(
            candidate for candidate in candidates
            if candidate[1:3] == ((0, 1), (3, 4)))
        trial = (self.planned - {old_link}) | {new_link}

        self.assertEqual(delta, 2)
        self.assertEqual(
            len(triangle_set(6, trial)) -
            len(triangle_set(6, self.planned)),
            delta)

    def test_expired_deadline_stops_randomized_search(self):
        candidates = explore_topologies(
            6, self.retained, self.planned,
            self.coords, self.distances,
            restarts=100, steps=1000,
            deadline=time.monotonic()-1)

        self.assertEqual(candidates, [])

    def test_restarts_are_dispatched_across_requested_workers(self):
        class FakePool:
            processes = None
            job_count = None

            def __init__(self, processes):
                self.__class__.processes = processes

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def map(self, function, jobs, chunksize=1):
                jobs = list(jobs)
                self.__class__.job_count = len(jobs)
                return [function(job) for job in jobs]

        with patch('maxfield.continuation.mp.Pool', FakePool):
            with patch(
                    'maxfield.continuation._explore_topology_restart',
                    return_value=[]):
                explore_topologies(
                    6, self.retained, self.planned,
                    self.coords, self.distances,
                    restarts=4, steps=1, num_workers=3)

        self.assertEqual(FakePool.processes, 3)
        self.assertEqual(FakePool.job_count, 4)


class ContinuationRouteTests(unittest.TestCase):
    def test_continuous_order_groups_nearby_legal_origins(self):
        graph = nx.DiGraph()
        for portal in range(6):
            graph.add_node(portal, keys=0, sbul=False)
        links = [(0, 1), (2, 3), (0, 4), (2, 5)]
        for order, link in enumerate(links):
            graph.add_edge(
                *link, order=order, reversible=True,
                fields=[], depends=[], existing=False)
        graph.link_order = list(links)
        graph.firstgen_fields = []
        graph.preexisting_fields = []
        distances = np.zeros((6, 6), dtype=int)
        distances[0, 2] = distances[2, 0] = 1000

        ordered = continuous_order(graph, distances)
        origins = [link[0] for link in ordered]

        self.assertIn(origins, ([0, 0, 2, 2], [2, 2, 0, 0]))


if __name__ == '__main__':
    unittest.main()
