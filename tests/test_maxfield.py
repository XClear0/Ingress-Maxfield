import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace

from maxfield.maxfield import _report_search_configuration


def settings():
    return {
        'num_field_iterations': 64,
        'num_cpus': 16,
        'splitter_beam_width': 0,
        'route_candidate_plans': 1,
        'max_field_attempts': 464,
        'topology_search_runtime': 1650,
        'memory_bytes': 4 * 1024 ** 3,
    }


class SearchConfigurationDisplayTests(unittest.TestCase):
    def capture(self, continuation, auto_search=True):
        plan = SimpleNamespace(
            prefer_continuation_planner=continuation)
        output = io.StringIO()
        with redirect_stdout(output):
            _report_search_configuration(
                plan, settings(), interior_count=105,
                auto_search=auto_search)
        return output.getvalue()

    def test_dense_mesh_reports_bypass_instead_of_unused_auto_values(self):
        output = self.capture(continuation=True)

        self.assertIn('constrained existing-Link continuation', output)
        self.assertIn('are bypassed for this plan', output)
        self.assertNotIn('Auto-tuned search', output)
        self.assertNotIn('64 iterations', output)
        self.assertIn('1650 seconds', output)
        self.assertIn('16 parallel restart worker(s)', output)
        self.assertIn('deadline-driven', output)

    def test_dense_mesh_reports_bypass_for_explicit_values_too(self):
        output = self.capture(
            continuation=True, auto_search=False)

        self.assertIn('are bypassed for this plan', output)

    def test_regular_planner_keeps_auto_tuning_summary(self):
        output = self.capture(continuation=False)

        self.assertIn('Auto-tuned search: 64 iterations', output)
        self.assertIn('464 attempts/candidate', output)

    def test_regular_explicit_configuration_needs_no_auto_summary(self):
        output = self.capture(
            continuation=False, auto_search=False)

        self.assertEqual(output, '')


if __name__ == '__main__':
    unittest.main()
