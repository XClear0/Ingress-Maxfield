#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Command-line interface for Ingress Maxfield."""

import argparse

from . import maxfield as maxfield_module


def build_parser():
    """Build and return the Maxfield command-line parser."""
    parser = argparse.ArgumentParser(
        description=(
            'Ingress Maxfield: An Ingress Linking and Fielding '
            'Strategy Generator.'),
        prog='maxfield-plan',
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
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
        '--num_field_iterations', type=int, default=1000,
        help=('The number of field-plan candidates to '
              'generate before selecting the best.'))
    parser.add_argument(
        '-c', '--num_cpus', type=int, default=1,
        help=('The number of CPUs used to generate '
              'field plans. If <1, use maximum.'))
    parser.add_argument(
        '--splitter_beam_width', type=int, default=8,
        help=('Recursive splitter plans retained by beam search. '
              'Set to 0 for randomized splitters only.'))
    parser.add_argument(
        '--route_candidate_plans', type=int, default=3,
        help=('Equal-AP, equal-key field plans compared using actual '
              'multi-agent completion time. Ignored with one agent.'))
    parser.add_argument(
        '--max_route_solutions', type=int, default=1000,
        help=('Approximate total route-solution budget divided among '
              'retained field plans.'))
    parser.add_argument(
        '--max_route_runtime', type=int, default=60,
        help=('Approximate total routing runtime in seconds, divided '
              'among retained field plans.'))
    parser.add_argument(
        '-o', '--outdir', type=str, default='.',
        help=('The directory where results are '
              'saved. Created if necessary.'))
    parser.add_argument(
        '--skip_plots', action='store_true',
        help='Skip generating plots.')
    parser.add_argument(
        '--skip_step_plots', action='store_true',
        help='Skip generating step-by-step linking plots.')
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
