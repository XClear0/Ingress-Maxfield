import unittest
from types import SimpleNamespace

from maxfield.plan import _result_priority


class PlanPriorityTests(unittest.TestCase):
    def test_equal_ap_prefers_keys_before_distance(self):
        short_but_key_heavy = SimpleNamespace(
            ap=1000, max_keys=5, length=100)
        longer_but_executable = SimpleNamespace(
            ap=1000, max_keys=3, length=120)

        best = min(
            [short_but_key_heavy, longer_but_executable],
            key=_result_priority)

        self.assertIs(best, longer_but_executable)

    def test_ap_remains_primary_objective(self):
        lower_ap = SimpleNamespace(ap=999, max_keys=1, length=10)
        higher_ap = SimpleNamespace(ap=1000, max_keys=5, length=100)

        best = min([lower_ap, higher_ap], key=_result_priority)

        self.assertIs(best, higher_ap)


if __name__ == '__main__':
    unittest.main()
