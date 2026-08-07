import unittest
from unittest.mock import patch

from maxfield.cli import build_parser, main


class CommandLineTests(unittest.TestCase):
    def test_default_arguments_match_public_api(self):
        args = build_parser().parse_args(['portals.txt'])

        self.assertEqual(args.filename, 'portals.txt')
        self.assertEqual(args.num_agents, 1)
        self.assertEqual(args.num_field_iterations, 1000)
        self.assertEqual(args.map_provider, 'auto')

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
