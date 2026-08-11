import unittest

from maxfield import tuning


GIB = 1024 ** 3


class RuntimeTuningTests(unittest.TestCase):
    def test_small_input_keeps_wide_beam_and_search_diversity(self):
        settings = tuning.resolve_runtime_defaults(
            portal_count=20, interior_count=8, num_agents=1,
            cpu_count=8, memory_bytes=8 * GIB)

        self.assertEqual(settings['num_cpus'], 8)
        self.assertEqual(settings['splitter_beam_width'], 8)
        self.assertEqual(settings['num_field_iterations'], 320)
        self.assertEqual(settings['route_candidate_plans'], 1)
        self.assertEqual(settings['max_field_attempts'], 240)
        self.assertEqual(settings['topology_search_runtime'], 10)

    def test_large_input_uses_bounded_randomized_search(self):
        settings = tuning.resolve_runtime_defaults(
            portal_count=77, interior_count=64, num_agents=1,
            cpu_count=16, memory_bytes=8 * GIB)

        self.assertEqual(settings['num_cpus'], 16)
        self.assertEqual(settings['splitter_beam_width'], 0)
        self.assertEqual(settings['num_field_iterations'], 128)
        self.assertEqual(settings['route_candidate_plans'], 1)
        self.assertEqual(settings['max_field_attempts'], 308)
        self.assertEqual(settings['topology_search_runtime'], 600)

    def test_memory_constrains_automatic_workers(self):
        settings = tuning.resolve_runtime_defaults(
            portal_count=150, interior_count=120, num_agents=3,
            cpu_count=32, memory_bytes=2 * GIB)

        self.assertEqual(settings['num_cpus'], 5)
        self.assertEqual(settings['num_field_iterations'], 32)
        self.assertEqual(settings['splitter_beam_width'], 0)
        self.assertEqual(settings['route_candidate_plans'], 1)

    def test_explicit_search_values_always_win(self):
        settings = tuning.resolve_runtime_defaults(
            portal_count=77, interior_count=64, num_agents=2,
            num_field_iterations=7, num_cpus=0,
            splitter_beam_width=5, route_candidate_plans=4,
            max_field_attempts=19, topology_search_runtime=77,
            cpu_count=16, memory_bytes=2 * GIB)

        self.assertEqual(settings['num_field_iterations'], 7)
        self.assertEqual(settings['num_cpus'], 16)
        self.assertEqual(settings['splitter_beam_width'], 5)
        self.assertEqual(settings['route_candidate_plans'], 4)
        self.assertEqual(settings['max_field_attempts'], 19)
        self.assertEqual(settings['topology_search_runtime'], 77)

    def test_invalid_explicit_search_values_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'num_field_iterations'):
            tuning.resolve_runtime_defaults(
                portal_count=10, interior_count=2, num_agents=1,
                num_field_iterations=0, cpu_count=4,
                memory_bytes=4 * GIB)
        with self.assertRaisesRegex(ValueError, 'max_field_attempts'):
            tuning.resolve_runtime_defaults(
                portal_count=10, interior_count=2, num_agents=1,
                max_field_attempts=0, cpu_count=4,
                memory_bytes=4 * GIB)
        with self.assertRaisesRegex(ValueError, 'topology_search_runtime'):
            tuning.resolve_runtime_defaults(
                portal_count=10, interior_count=2, num_agents=1,
                topology_search_runtime=-1, cpu_count=4,
                memory_bytes=4 * GIB)

    def test_large_topology_budget_leaves_total_runtime_headroom(self):
        settings = tuning.resolve_runtime_defaults(
            portal_count=113, interior_count=98, num_agents=1,
            existing_link_count=101,
            cpu_count=16, memory_bytes=8 * GIB)

        self.assertEqual(settings['topology_search_runtime'], 1650)
        self.assertLess(settings['topology_search_runtime'], 30 * 60)


class StepPlotTuningTests(unittest.TestCase):
    def test_frame_estimate_matches_move_and_link_frames(self):
        assignments = [
            {'agent': 0, 'location': 0, 'arrive': 0},
            {'agent': 0, 'location': 1, 'arrive': 10},
            {'agent': 0, 'location': 1, 'arrive': 20},
        ]

        self.assertEqual(
            tuning.estimate_step_plot_frames(assignments, 1), 5)

    def test_large_gif_is_skipped_for_eight_gibibytes(self):
        assignments = [
            {'agent': 0, 'location': index % 2, 'arrive': index}
            for index in range(215)
        ]

        decision = tuning.step_plot_default(
            assignments, 1, memory_bytes=8 * GIB)

        self.assertFalse(decision['generate'])
        self.assertEqual(decision['frames'], 430)

    def test_small_gif_remains_enabled(self):
        assignments = [
            {'agent': 0, 'location': index % 2, 'arrive': index}
            for index in range(20)
        ]

        decision = tuning.step_plot_default(
            assignments, 1, memory_bytes=8 * GIB)

        self.assertTrue(decision['generate'])
        self.assertEqual(decision['frames'], 40)


if __name__ == '__main__':
    unittest.main()
