#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ingress Maxfield - maxfield.py

GNU Public License
http://www.gnu.org/licenses/
Copyright(C) 2020 by
Trey Wenger; tvwenger@gmail.com

Maxfield is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

Maxfield is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with Maxfield.  If not, see <http://www.gnu.org/licenses/>.

Original concept by jpeterbaker
January 2020 - A complete re-write of original Ingress Maxfield.
"""

import time

from .plan import Plan
from .results import Results
from . import tuning

__version__ = '4.0'

def read_portal_file(filename):
    """
    Read a formatted portal file and return a list of portal
    coordinates

    Inputs:
      filename :: string
        The filename for the portal list

    Returns: portals
      portals :: N-length array of dictionaries
        For each portal:
        'name' the portal name
        'lon' the longitude in degrees
        'lat' the latitude in degrees
        'keys' the number of keys in hand for this portal
        'sbul' True if portal has SBUL
    """
    #
    # Loop over lines in portal file, determine portal coordinates
    # and other properties
    #
    portals = []
    with open(filename, 'r') as fin:
        for line in fin:
            #
            # Skip commented/empty lines, remove comments and newline
            #
            line = line.strip()
            if not line:
                continue
            if line[0] == '#':
                continue
            line = line.split('#')[0]
            line = line.strip()
            #
            # Split line on delimiter
            # parts[0] is always portal name
            # remaining parts are Intel URL, number of keys, and/or
            # SBUL
            #
            parts = line.split(';')
            name = parts[0]
            lon = None
            lat = None
            keys = 0
            sbul = False
            for part in parts[1:]:
                part = part.strip()
                if not part:
                    # skip empty
                    continue
                if part == 'undefined':
                    # skip undefined
                    continue
                if 'pll' in part:
                    if lon is not None:
                        raise ValueError(
                            "Portal {0} has multiple Intel URLs.".
                            format(name))
                    #
                    # Get coords from formated URL
                    #
                    coord_parts = part.split('pll=')
                    if len(coord_parts) != 2:
                        raise ValueError(
                            "Portal {0} incorrect Intel URL. Did you "
                            "select a portal before clicking the link button?".format(name))
                    lat, lon = coord_parts[1].split(',')
                    lat = float(lat)
                    lon = float(lon)
                    continue
                #
                # See if this is number of keys
                #
                try:
                    try_keys = int(part.strip())
                    if keys > 0:
                        raise ValueError(
                            "Portal {0} has multiple key entries".
                            format(name))
                    keys = try_keys
                    continue
                except ValueError:
                    # not keys
                    pass
                #
                # See if this is SBUL
                #
                try_sbul = part.strip().lower() == 'sbul'
                if try_sbul and sbul:
                    raise ValueError(
                        "Portal {0} has multiple SBUL entries".
                        format(name))
                if try_sbul:
                    sbul = try_sbul
                    continue
                #
                # If we get here, something is wrong!
                #
                raise ValueError(
                    "Portal {0} is improperly formatted. Unknown property: {1}".format(name, part))
            #
            # Check that longitude and latitude were obtained
            #
            if lon is None or lat is None:
                raise ValueError(
                    "Portal {0} is missing Intel URL. Did you remove all semi-colons and pound (hashtag) symbols from the portal name?".format(name))
            #
            # Check that longitude and latitude don't match a portal
            # already
            #
            skip_line = False
            for p in portals:
                if lon == p['lon'] and lat == p['lat']:
                    print("Portal list contains a duplicate URL. Skipping this duplicate line:")
                    print(line)
                    skip_line = True
                    break
            if skip_line:
                continue
            #
            # Populate portal dict and append
            #
            portals.append({'name':name, 'lon':lon, 'lat':lat,
                            'keys': keys, 'sbul': sbul})
    return portals

def maxfield(filename, num_agents=1, num_field_iterations=None,
             num_cpus=None, max_route_solutions=1000,
             max_route_runtime=60,
             outdir='.', skip_plots=False, skip_step_plots=None,
             res_colors=False, google_api_key=None,
             google_api_secret=None, output_csv=False, verbose=False,
             splitter_beam_width=None, route_candidate_plans=None,
             map_provider='auto', amap_api_key=None):
    """
    Given a portal list file, determine the optimal linking and
    fielding strategy to maximize AP, minimize the maximum number of
    keys needed, and minimize actual operation completion time.

    Inputs:
      filename :: string
        The filename containing the properly-formatted portal list.
      num_agents :: integer
        The number of agents in this fielding operation
      num_field_iterations :: integer
        The number of field-plan candidates to generate before choosing
        the best. None selects a resource-aware default.
      num_cpus :: integer
        The number of CPUs used to generate field plans.
        None selects a resource-aware default. If < 1, use all available
        CPUs. Otherwise, use this many CPUs.
      splitter_beam_width :: integer
        Number of recursive splitter plans retained during beam search.
        None selects an input-aware default. Set to 0 to use only randomized
        splitter selection.
      route_candidate_plans :: integer
        Number of equal-AP, equal-key plans evaluated using actual
        multi-agent completion time. None selects an input-aware default.
      max_route_solutions :: integer
        Approximate total solution budget divided among retained field plans.
      max_route_runtime :: integer
        Approximate total routing runtime in seconds, divided among retained
        field plans before selecting the fastest actual route.
      outdir :: string
        The directory where results are stored. Created if it doesn't
        exist. Default is current directory.
      skip_plots :: boolean
        If True, don't generate any figures
      skip_step_plots :: boolean
        If True, don't generate link-by-link figures. If None, skip them when
        the estimated GIF working set is unsafe for available memory.
      res_colors :: boolean
        If True, use resistance color scheme, otherwise enlightened
      google_api_key :: string
        If not None, use this as an API key for google maps. If None,
        do not use google maps.
      google_api_secret :: string
        If not None, use this as a signature secret for google maps.
        If None, do not use a google API signature.
      map_provider :: string
        Background map provider: auto, none, google, or amap. Auto uses
        AMap when an AMap key is supplied, otherwise Google when a Google
        key is supplied.
      amap_api_key :: string
        AMap Web Service key. AMap display coordinates are converted to
        GCJ-02 without changing the WGS-84 planning coordinates.
      output_csv :: boolean
        If True, also output machine readable CSV files.
      verbose :: boolean
        If True, display helpful information along the way

    Returns: Nothing
    """
    start_time = time.time()
    #
    # Read portal file
    #
    portals = read_portal_file(filename)
    if verbose:
        print("Found {0} portals in portal file: {1}".
              format(len(portals), filename))
        print()
    #
    # Initialize Plan
    #
    plan = Plan(portals, num_agents=num_agents, verbose=verbose)
    auto_search = any(value is None for value in (
        num_field_iterations, num_cpus, splitter_beam_width,
        route_candidate_plans))
    interior_count = len(portals)-len(plan.perim_portals)
    settings = tuning.resolve_runtime_defaults(
        portal_count=len(portals), interior_count=interior_count,
        num_agents=num_agents,
        num_field_iterations=num_field_iterations,
        num_cpus=num_cpus,
        splitter_beam_width=splitter_beam_width,
        route_candidate_plans=route_candidate_plans)
    num_field_iterations = settings['num_field_iterations']
    num_cpus = settings['num_cpus']
    splitter_beam_width = settings['splitter_beam_width']
    route_candidate_plans = settings['route_candidate_plans']
    if auto_search:
        print("Auto-tuned search: {0} iterations, {1} CPU(s), "
              "beam width {2}, {3} route candidate(s) "
              "({4} interior portals, {5} available memory).".
              format(
                  num_field_iterations, num_cpus, splitter_beam_width,
                  route_candidate_plans, interior_count,
                  tuning.format_memory(settings['memory_bytes'])))
        print()
    #
    # Optimize Plan
    #
    plan.optimize(num_field_iterations=num_field_iterations,
                  num_cpus=num_cpus,
                  splitter_beam_width=splitter_beam_width,
                  route_candidate_plans=route_candidate_plans)
    #
    # Determine agent link assignments
    #
    plan.route_agents(max_route_solutions=max_route_solutions,
                      max_route_runtime=max_route_runtime)
    if not skip_plots and skip_step_plots is None:
        step_default = tuning.step_plot_default(
            plan.assignments, plan.num_agents,
            memory_bytes=settings['memory_bytes'])
        skip_step_plots = not step_default['generate']
        if skip_step_plots:
            print("Auto-skipping step plots: about {0} frames would need "
                  "approximately {1} while {2} is available. Use "
                  "--step_plots to force GIF generation.".
                  format(
                      step_default['frames'],
                      tuning.format_memory(
                          step_default['estimated_memory_bytes']),
                      tuning.format_memory(
                          step_default['available_memory_bytes'])))
            print()
        elif verbose:
            print("Auto-enabled step plots: approximately {0} frames.".
                  format(step_default['frames']))
            print()
    #
    # Generate plan output files and plots
    #
    results = Results(plan, outdir=outdir, res_colors=res_colors,
                      google_api_key=google_api_key,
                      google_api_secret=google_api_secret,
                      output_csv=output_csv, verbose=verbose,
                      map_provider=map_provider,
                      amap_api_key=amap_api_key)
    results.key_prep()
    results.ownership_prep()
    results.agent_key_prep()
    results.agent_assignments()
    if not skip_plots:
        results.portal_map()
        results.link_map()
        if not skip_step_plots:
            results.step_plots()
    end_time = time.time()
    if verbose:
        print("Total maxfield runtime: {0:.1f} seconds".
              format(end_time-start_time))
