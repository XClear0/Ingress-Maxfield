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

    def test_retired_export_options_are_absent(self):
        help_text = build_parser().format_help()
        for flag in ('--map_provider', '--amap_api_key', '--google_api_key',
                     '--skip_plots', '--skip_step_plots', '--step_plots'):
            self.assertNotIn(flag, help_text)

    def test_help_labels_resource_aware_defaults_as_auto(self):
        help_text = build_parser().format_help()

        self.assertIn('input size and available resources.', help_text)
        self.assertNotIn('input size and available resources. (default: None)',
                         help_text)
        self.assertIn('(default: auto)', help_text)
        self.assertIn('output/<plan name>/', ' '.join(help_text.split()))

    @patch('maxfield.cli.maxfield_module.maxfield')
    def test_main_forwards_parsed_arguments(self, run_maxfield):
        main([
            'portals.txt',
            '--num_agents', '3',
            '--output_csv',
            '--res_colors',
        ])

        run_maxfield.assert_called_once()
        arguments = run_maxfield.call_args.kwargs
        self.assertEqual(arguments['filename'], 'portals.txt')
        self.assertEqual(arguments['num_agents'], 3)
        self.assertTrue(arguments['output_csv'])
        self.assertTrue(arguments['res_colors'])


if __name__ == '__main__':
    unittest.main()
