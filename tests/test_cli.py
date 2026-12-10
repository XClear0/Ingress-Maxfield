import unittest
from unittest.mock import patch

from maxfield.cli import build_parser, main


class CommandLineTests(unittest.TestCase):
    def test_default_arguments_match_public_api(self):
        args = build_parser().parse_args(['portals.txt'])

        self.assertEqual(args.filename, 'portals.txt')
        self.assertEqual(args.num_agents, 1)
        self.assertIsNone(args.outdir)
        self.assertIsNone(args.num_field_iterations)
        self.assertIsNone(args.num_cpus)
        self.assertIsNone(args.splitter_beam_width)
        self.assertIsNone(args.route_candidate_plans)
        self.assertIsNone(args.max_field_attempts)
        self.assertIsNone(args.topology_search_runtime)
        self.assertIsNone(args.skip_step_plots)
        self.assertEqual(args.map_provider, 'auto')

    def test_step_plot_flags_override_automatic_default(self):
        forced = build_parser().parse_args(
            ['portals.txt', '--step_plots'])
        skipped = build_parser().parse_args(
            ['portals.txt', '--skip_step_plots'])

        self.assertFalse(forced.skip_step_plots)
        self.assertTrue(skipped.skip_step_plots)

    def test_help_labels_resource_aware_defaults_as_auto(self):
        help_text = build_parser().format_help()

        self.assertIn('input size and available resources.', help_text)
        self.assertNotIn('input size and available resources. (default: None)',
                         help_text)
        self.assertIn('(default: auto)', help_text)
        self.assertIn('/workspace/output/<plan name>/', help_text)

    @patch('maxfield.cli.maxfield_module.maxfield')
    def test_main_forwards_parsed_arguments(self, run_maxfield):
        main([
            'portals.txt',
            '--num_agents', '3',
            '--map_provider', 'none',
            '--skip_plots',
        ])

        run_maxfield.assert_called_once()
        arguments = run_maxfield.call_args.kwargs
        self.assertEqual(arguments['filename'], 'portals.txt')
        self.assertEqual(arguments['num_agents'], 3)
        self.assertEqual(arguments['map_provider'], 'none')
        self.assertTrue(arguments['skip_plots'])


if __name__ == '__main__':
    unittest.main()
