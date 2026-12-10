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
from pathlib import Path

from .plan import Plan
from .results import Results
from . import tuning

__version__ = '4.0'


def _report_search_configuration(plan, settings, interior_count,
                                 auto_search):
    """Print only search settings which the selected planner will use."""
    if plan.prefer_continuation_planner:
        print("Planner selection: constrained existing-Link continuation "
              "(dense closed mesh detected).")
        print("Legacy field-search parameters --num_field_iterations, "
              "--splitter_beam_width, and --max_field_attempts are "
              "bypassed for this plan.")
        print("Adaptive multi-seed AP topology budget: {0} seconds "
              "across up to {1} parallel restart worker(s) "
              "(deadline-driven).".
              format(settings['topology_search_runtime'],
                     settings['num_cpus']))
        print()
        return
    if not auto_search:
        return
    print("Auto-tuned search: {0} iterations, {1} CPU(s), "
          "beam width {2}, {3} route candidate(s), "
          "{4} attempts/candidate "
          "({5} interior portals, {6} available memory).".
          format(
              settings['num_field_iterations'], settings['num_cpus'],
              settings['splitter_beam_width'],
              settings['route_candidate_plans'],
              settings['max_field_attempts'], interior_count,
              tuning.format_memory(settings['memory_bytes'])))
    print()

def read_plan_file(filename):
    """
    Read portals and optional existing-link directives from a plan file.

    Inputs:
      filename :: string
        The filename for the portal list

    Returns: portals, existing_links
      portals :: N-length array of dictionaries
        For each portal:
        'name' the portal name
        'lon' the longitude in degrees
        'lat' the latitude in degrees
        'keys' the number of keys in hand for this portal
        'sbul' True if portal has SBUL
      existing_links :: list of (origin, destination) portal indices
        Directed links which already exist and must remain in Intel.
    """
    #
    # Loop over lines in portal file, determine portal coordinates
    # and other properties
    #
    portals = []
    existing_link_ids = []
    with open(filename, 'r', encoding='utf-8-sig') as fin:
        for line_number, line in enumerate(fin, 1):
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
            parts = [part.strip() for part in line.split(';')]
            if parts[0].upper() == 'EXISTING_LINK':
                if (len(parts) != 3 or not parts[1] or not parts[2]):
                    raise ValueError(
                        "Line {0}: EXISTING_LINK requires an origin and "
                        "destination Portal ID.".format(line_number))
                existing_link_ids.append(
                    (parts[1], parts[2], line_number))
                continue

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
    existing_links = []
    undirected_links = set()
    for origin_text, destination_text, line_number in existing_link_ids:
        try:
            origin = int(origin_text)
            destination = int(destination_text)
        except ValueError as error:
            raise ValueError(
                "Line {0}: EXISTING_LINK endpoints must be integer "
                "Portal IDs.".format(line_number)) from error
        for portal_id in (origin, destination):
            if portal_id < 0 or portal_id >= len(portals):
                if portals:
                    valid_ids = "0 through {0}".format(len(portals)-1)
                else:
                    valid_ids = "none (the planning Portal list is empty)"
                raise ValueError(
                    "Line {0}: existing Link Portal ID {1} is not in the "
                    "planning Portal list. Valid Portal IDs are {2}; both "
                    "Link endpoints must be planning Portals.".
                    format(line_number, portal_id, valid_ids))
        if origin == destination:
            raise ValueError(
                "Line {0}: an existing Link cannot connect a Portal to "
                "itself.".format(line_number))
        identity = frozenset((origin, destination))
        if identity in undirected_links:
            raise ValueError(
                "Line {0}: duplicate existing Link between Portal IDs {1} "
                "and {2}.".format(line_number, origin, destination))
        undirected_links.add(identity)
        existing_links.append((origin, destination))
    return portals, existing_links


def read_portal_file(filename):
    """Read only Portal rows, preserving the historical public API."""
    portals, _ = read_plan_file(filename)
    return portals

def maxfield(filename, num_agents=1, num_field_iterations=None,
             num_cpus=None, max_route_solutions=1000,
             max_route_runtime=60,
             outdir=None, skip_plots=False, skip_step_plots=None,
             res_colors=False, google_api_key=None,
             google_api_secret=None, output_csv=False, verbose=False,
             splitter_beam_width=None, route_candidate_plans=None,
             max_field_attempts=None, topology_search_runtime=None,
             map_provider='auto',
             amap_api_key=None, prefer_key_portal=None):
    """
    Given a portal list file, determine a linking and fielding strategy that
    maximizes generated Fields/AP and minimizes actual operation completion
    time among equal-AP plans.

    Inputs:
      filename :: string
        The filename containing the properly-formatted portal list.
      num_agents :: integer
        The number of agents in this fielding operation
      prefer_key_portal :: integer or None
        Zero-based Portal ID whose keys should be used as much as possible
        among equal-AP executable candidates, before comparing routes.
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
        Number of equal-AP plans evaluated using actual
        multi-agent completion time. None selects an input-aware default.
      max_field_attempts :: integer
        Maximum recursive retries within each independently generated field
        candidate. None selects an input-size-aware bound.
      topology_search_runtime :: integer
        Wall-clock seconds for adaptive existing-Link AP topology search.
        None selects an input-scaled default below thirty minutes. Zero keeps
        only greedy positive flips.
      max_route_solutions :: integer
        Approximate total solution budget divided among retained field plans.
      max_route_runtime :: integer
        Approximate total routing runtime in seconds, divided among retained
        field plans before selecting the fastest actual route.
      outdir :: string
        The directory where results are stored. Created recursively if it
        doesn't exist. None uses /workspace/output/<input filename stem>/.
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
    portals, existing_links = read_plan_file(filename)
    if outdir is None:
        outdir = '/workspace/output/{0}'.format(Path(filename).stem)
    if verbose:
        print("Found {0} portals and {1} existing links in plan file: {2}".
              format(len(portals), len(existing_links), filename))
        print()
    #
    # Initialize Plan
    #
    plan = Plan(
        portals, num_agents=num_agents, verbose=verbose,
        existing_links=existing_links, prefer_key_portal=prefer_key_portal)
    if plan.prefer_continuation_planner:
        auto_search = topology_search_runtime is None
    else:
        auto_search = any(value is None for value in (
            num_field_iterations, num_cpus, splitter_beam_width,
            route_candidate_plans, max_field_attempts))
    interior_count = len(portals)-len(plan.perim_portals)
    settings = tuning.resolve_runtime_defaults(
        portal_count=len(portals), interior_count=interior_count,
        num_agents=num_agents,
        num_field_iterations=num_field_iterations,
        num_cpus=num_cpus,
        splitter_beam_width=splitter_beam_width,
        route_candidate_plans=route_candidate_plans,
        max_field_attempts=max_field_attempts,
        topology_search_runtime=topology_search_runtime,
        existing_link_count=len(existing_links))
    num_field_iterations = settings['num_field_iterations']
    num_cpus = settings['num_cpus']
    splitter_beam_width = settings['splitter_beam_width']
    route_candidate_plans = settings['route_candidate_plans']
    max_field_attempts = settings['max_field_attempts']
    topology_search_runtime = settings['topology_search_runtime']
    _report_search_configuration(
        plan, settings, interior_count, auto_search)
    #
    # Optimize Plan
    #
    plan.optimize(num_field_iterations=num_field_iterations,
                  num_cpus=num_cpus,
                  splitter_beam_width=splitter_beam_width,
                  route_candidate_plans=route_candidate_plans,
                  max_field_attempts=max_field_attempts,
                  topology_search_runtime=topology_search_runtime)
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
    results.drawtools()
    if not skip_plots:
        results.portal_map()
        results.link_map()
        if not skip_step_plots:
            results.step_plots()
    print("Results saved to: {0}".format(results.outdir))
    end_time = time.time()
    if verbose:
        print("Total maxfield runtime: {0:.1f} seconds".
              format(end_time-start_time))
