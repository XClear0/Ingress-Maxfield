#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Command-line interface for Ingress Maxfield."""

import argparse

from . import maxfield as maxfield_module


class _AutoDefaultFormatter(argparse.ArgumentDefaultsHelpFormatter):
    """Render resource-aware ``None`` defaults as ``auto`` in help."""

    _AUTO_DESTINATIONS = {
        'num_field_iterations', 'num_cpus', 'splitter_beam_width',
        'route_candidate_plans', 'max_field_attempts',
        'topology_search_runtime', 'skip_step_plots',
    }

    def _get_help_string(self, action):
        if action.dest == 'outdir' and action.default is None:
            return action.help + ' (default: /workspace/output/<plan name>/)'
        if (action.dest in self._AUTO_DESTINATIONS and
                action.default is None and
                '%(default)' not in action.help):
            return action.help + ' (default: auto)'
        return super(_AutoDefaultFormatter, self)._get_help_string(action)


def build_parser():
    """Build and return the Maxfield command-line parser."""
    parser = argparse.ArgumentParser(
        description=(
            'Ingress Maxfield: An Ingress Linking and Fielding '
            'Strategy Generator.'),
        prog='maxfield-plan',
        formatter_class=_AutoDefaultFormatter)
    parser.add_argument(
        'filename', type=str,
        help='The properly formatted portal file.')
    parser.add_argument(
        '--version', action='version',
        version='Ingress Maxfield v{0}'.format(
            maxfield_module.__version__))
    parser.add_argument(
        '-n', '--num_agents', type=int, default=1,
        help='The number of agents in the operation.')
    parser.add_argument(
        '--prefer_key_portal', type=int, default=None, metavar='ID',
        help=('Prefer consuming keys of this zero-based Portal ID by '
              'targeting it with new links. AP and execution legality '
              'take priority; route efficiency breaks remaining ties.'))
    parser.add_argument(
        '--num_field_iterations', type=int, default=None,
        help=('The number of field-plan candidates to '
              'generate before selecting the best. By default this is '
              'tuned from input size and available resources.'))
    parser.add_argument(
        '-c', '--num_cpus', type=int, default=None,
        help=('The number of CPUs used for independent field candidates '
              'and topology basin-hopping restarts. By default this is '
              'resource-aware; '
              'values below 1 force all available CPUs.'))
    parser.add_argument(
        '--splitter_beam_width', type=int, default=None,
        help=('Recursive splitter plans retained by beam search. '
              'By default this decreases as the number of interior '
              'portals grows. Set to 0 for randomized splitters only.'))
    parser.add_argument(
        '--route_candidate_plans', type=int, default=None,
        help=('Equal-AP field plans compared using actual '
              'multi-agent completion time. By default this decreases '
              'for large inputs and is 1 with one agent.'))
    parser.add_argument(
        '--max_field_attempts', type=int, default=None,
        help=('Maximum recursive retry attempts within each field-plan '
              'candidate. By default this is bounded from input size.'))
    parser.add_argument(
        '--topology_search_runtime', type=int, default=None,
        help=('Wall-clock seconds for adaptive multi-seed AP topology '
              'search. The automatic input-scaled budget remains below '
              '30 minutes; 0 keeps only greedy positive flips.'))
    parser.add_argument(
        '--max_route_solutions', type=int, default=1000,
        help=('Approximate total route-solution budget divided among '
              'retained field plans.'))
    parser.add_argument(
        '--max_route_runtime', type=int, default=60,
        help=('Approximate total routing runtime in seconds, divided '
              'among retained field plans.'))
    parser.add_argument(
        '-o', '--outdir', type=str, default=None,
        help=('The directory where results are '
              'saved. Created recursively if necessary.'),
        metavar='DIRECTORY')
    parser.add_argument(
        '--skip_plots', action='store_true',
        help='Skip generating plots.')
    step_group = parser.add_mutually_exclusive_group()
    step_group.add_argument(
        '--skip_step_plots', dest='skip_step_plots', action='store_true',
        help=('Keep static maps but skip frames and GIF generation. '
              'This overrides automatic memory protection.'))
    step_group.add_argument(
        '--step_plots', dest='skip_step_plots', action='store_false',
        help=('Force frames and GIF generation even when automatic '
              'memory protection would skip them.'))
    parser.set_defaults(skip_step_plots=None)
    parser.add_argument(
        '-r', '--res_colors', action='store_true',
        help='Use Resistance color scheme.')
    parser.add_argument(
        '--map_provider', type=str, default='auto',
        choices=('auto', 'none', 'google', 'amap'),
        help=('Background map provider. Auto prefers AMap when its key '
              'is set, then Google, then no background.'))
    parser.add_argument(
        '--amap_api_key', type=str, default=None,
        help=('An AMap Web Service key. AMap uses an independent GCJ-02 '
              'display layer and leaves planning coordinates unchanged.'))
    parser.add_argument(
        '--google_api_key', type=str, default=None,
        help=('A Google Maps API key. If set, make '
              'plots on top of Google Maps background.'))
    parser.add_argument(
        '--google_api_secret', type=str, default=None,
        help=('A Google Maps API signature secret. If '
              'not set, do not use signature.'))
    parser.add_argument(
        '--output_csv', action='store_true',
        help='Output machine-readable CSV files.')
    parser.add_argument(
        '-v', '--verbose', action='store_true',
        help='Print information along the way.')
    return parser


def main(argv=None):
    """Parse command-line arguments and run Maxfield."""
    args = vars(build_parser().parse_args(argv))
    return maxfield_module.maxfield(**args)
