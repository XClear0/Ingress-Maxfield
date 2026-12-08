#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ingress Maxfield - plan.py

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
import multiprocessing as mp
import numpy as np
import networkx as nx
from scipy.spatial import ConvexHull
from . import geometry
from .bounds import theoretical_ap_upper_bound
from .field import Field
from .generator import Generator, reset
from .linkstate import ordered_planned_links, preferred_key_count
from .router import Router

# AP gained for various actions
_AP_PER_PORTAL = 1750 # assuming capture and full resonator deployment
_AP_PER_LINK = 313
_AP_PER_FIELD = 1250


def _result_priority(result):
    """Rank by AP, optional preferred-key use, then walking distance."""
    return (-result.ap, -preferred_key_count(result), result.length)


def _graph_route_signature(graph):
    """Return the ordered directed links that determine route behavior."""
    return tuple(ordered_planned_links(graph))


def _select_route_candidates(results, limit):
    """Keep diverse maximum-AP plans for actual route evaluation."""
    if limit < 1:
        raise ValueError("route_candidate_plans must be at least 1")
    results = [result for result in results if result.ap >= 0]
    if not results:
        raise ValueError("Field generation produced no valid plans")

    best_score = max((result.ap, preferred_key_count(result))
                     for result in results)
    eligible = sorted(
        [result for result in results
         if (result.ap, preferred_key_count(result)) == best_score],
        key=lambda result: result.length)

    selected = []
    signatures = set()
    for result in eligible:
        signature = _graph_route_signature(result)
        if signature in signatures:
            continue
        signatures.add(signature)
        selected.append(result)
        if len(selected) == limit:
            break
    return selected


def _select_executable_route_candidates(results, limit, portals_dists):
    """Keep the highest-AP plans whose generated order is executable.

    Field generation can occasionally produce a high-scoring topology whose
    stored Link order violates a runtime rule (for example, one Link closing
    more than two Fields).  Validate candidates one AP tier at a time so an
    invalid high-AP result cannot discard a lower-AP executable fallback.
    Within each AP tier, prefer explicit key usage before route efficiency.
    """
    if limit < 1:
        raise ValueError("route_candidate_plans must be at least 1")
    generated = [result for result in results if result.ap >= 0]
    if not generated:
        raise ValueError("Field generation produced no valid plans")

    validation_errors = []
    tiers = sorted({(result.ap, preferred_key_count(result))
                    for result in generated}, reverse=True)
    for ap, key_count in tiers:
        eligible = sorted(
            [result for result in generated
             if (result.ap, preferred_key_count(result)) == (ap, key_count)],
            key=lambda result: result.length)
        selected = []
        signatures = set()
        for result in eligible:
            signature = _graph_route_signature(result)
            if signature in signatures:
                continue
            try:
                # A serialized replay is deterministic and validates the
                # generated Link order without invoking the route optimizer.
                Router(result, portals_dists, num_agents=1).route_agents()
            except ValueError as error:
                result.validation_error = str(error)
                validation_errors.append((ap, str(error)))
                continue
            signatures.add(signature)
            selected.append(result)
            if len(selected) == limit:
                break
        if selected:
            return selected

    raise ValueError(
        "Field generation produced no executable plans: {0}".
        format(validation_errors))


def _executable_upper_bound_signature(result, ap_upper_bound,
                                      portals_dists):
    """Return a route signature only when a result reaches a valid bound."""
    if result.ap != ap_upper_bound:
        return None
    # The AP bound does not bound preferred-key usage. Keep searching the
    # configured candidates when this secondary objective is enabled.
    if result.graph.get('prefer_key_portal') is not None:
        return None
    try:
        Router(result, portals_dists, num_agents=1).route_agents()
    except ValueError as error:
        result.validation_error = str(error)
        return None
    return _graph_route_signature(result)


class Plan:
    """
    The Plan object handles the generation of the optimal fielding
    plan.
    """
    def __init__(self, portals, num_agents=1, verbose=False,
                 existing_links=None, prefer_key_portal=None):
        """
        Initialize a new Plan object.

        Inputs:
          portals :: N-length list of dictionaries
            The portals read from maxfield.read_portal_file()
            Each dict has keys:
            "name" :: string :: the portal name
            "lon" :: scalar :: the longitude in degrees
            "lat" :: scalar :: the latitude in degrees
            "keys" :: integer :: the number of keys collected
            "sbul" :: boolean :: True if portal has SBUL
          num_agents :: integer
            The number of agents in this fielding operation
          verbose :: boolean
            If True, print information along the way
          existing_links :: list of (origin, destination) tuples
            Directed links which already exist and must remain in Intel.
          prefer_key_portal :: integer or None
            Zero-based Portal ID preferred as a new Link destination.

        Returns: a new Planner object
        """
        if prefer_key_portal is not None:
            if (isinstance(prefer_key_portal, bool) or
                    not isinstance(prefer_key_portal, (int, np.integer)) or
                    not 0 <= prefer_key_portal < len(portals)):
                raise ValueError(
                    "prefer_key_portal must be a Portal ID between 0 and {0}.".
                    format(len(portals) - 1))
        self.portals = portals
        self.existing_links = list(existing_links or [])
        self.num_agents = num_agents
        self.verbose = verbose
        self.splitter_beam_width = 8
        self.route_candidate_plans = 1
        self.max_field_attempts = None
        #
        # Storage for agent link assignments and total build time.
        #
        self.assignments = None
        self.build_time = np.inf
        self.route_candidates = []
        self.ap_bound = None
        #
        # Get portal coordinates
        #
        self.portals_ll = np.column_stack(
            (np.deg2rad([portal['lon'] for portal in self.portals]),
             np.deg2rad([portal['lat'] for portal in self.portals])))
        #
        # Compute distance along sphere between each portal and each
        # other portal. Round to nearest meter.
        #
        self.portals_dists = \
            geometry.calc_spherical_distances(self.portals_ll)
        self.portals_dists = np.round(self.portals_dists)
        self.portals_dists = np.array(self.portals_dists, dtype=int)
        #
        # Convert coordinates via gnonomic projection and web
        # mercator projection. Also get the ideal zoom level and
        # center position for web mercator projection.
        #
        self.portals_gno = geometry.gnomonic_proj(self.portals_ll)
        self.portals_mer, self.zoom, self.LL_center = \
            geometry.web_mercator_proj(self.portals_ll)
        # Plotting has an independent coordinate layer. Map providers may
        # replace these display-only values without changing field geometry,
        # distances, link legality, or routing calculations.
        self.portals_display_ll = self.portals_ll.copy()
        self.portals_display_mer = self.portals_mer.copy()
        self.display_zoom = self.zoom
        self.display_LL_center = list(self.LL_center)
        #
        # Find perimeter portals (portals along convex hull)
        #
        hull = ConvexHull(self.portals_gno)
        self.perim_portals = hull.vertices
        #
        # Initialize graph
        #
        self.graph = nx.DiGraph()
        if prefer_key_portal is not None:
            self.graph.graph['prefer_key_portal'] = int(prefer_key_portal)
        self.graph.graph['portals_gno'] = self.portals_gno
        self.graph.graph['portals_dists'] = self.portals_dists
        self.graph.link_order = []
        self.graph.firstgen_fields = []
        for i, portal in enumerate(self.portals):
            self.graph.add_node(i)
            self.graph.nodes[i]['sbul'] = portal['sbul']
            self.graph.nodes[i]['keys'] = portal['keys']
            self.graph.nodes[i]['under_existing_field'] = False

        seen_links = set()
        normalized_existing_links = []
        for existing_order, raw_link in enumerate(self.existing_links):
            try:
                origin, destination = map(int, raw_link)
            except (TypeError, ValueError) as error:
                raise ValueError(
                    "Existing links must contain two Portal indices.") \
                    from error
            if (origin not in self.graph or destination not in self.graph):
                raise ValueError(
                    "Existing Link {0} references a Portal outside the "
                    "input list.".format(raw_link))
            if origin == destination:
                raise ValueError(
                    "An existing Link cannot connect a Portal to itself.")
            identity = frozenset((origin, destination))
            if identity in seen_links:
                raise ValueError(
                    "Duplicate existing Link: {0}".format(raw_link))
            for other in seen_links:
                if geometry.links_cross(
                        self.portals_gno, tuple(identity), tuple(other)):
                    raise ValueError(
                        "Existing Link {0} crosses another existing Link.".
                        format(raw_link))
            seen_links.add(identity)
            normalized_existing_links.append((origin, destination))
            self.graph.add_edge(
                origin, destination, order=-1, reversible=False,
                fields=[], depends=[], existing=True,
                existing_order=existing_order)
        self.existing_links = normalized_existing_links

        existing_graph = nx.Graph()
        existing_graph.add_nodes_from(self.graph.nodes)
        existing_graph.add_edges_from(self.existing_links)
        existing_field_vertices = set()
        for anchor in existing_graph.nodes:
            neighbors = sorted(existing_graph.neighbors(anchor))
            for offset, portal1 in enumerate(neighbors):
                for portal2 in neighbors[offset+1:]:
                    if existing_graph.has_edge(portal1, portal2):
                        existing_field_vertices.add(
                            tuple(sorted((anchor, portal1, portal2))))

        self.graph.preexisting_fields = []
        contents_cache = self.graph.graph.setdefault(
            '_field_contents_cache', {})
        for vertices in sorted(existing_field_vertices):
            field = Field(vertices, exterior=True)
            field.get_contents(self.portals_gno, contents_cache)
            self.graph.preexisting_fields.append(field)
            for portal in field.contents:
                self.graph.nodes[portal]['under_existing_field'] = True

        # A dense, already-closed mesh is a poor fit for the legacy stacked
        # field tree: its recursive splitter repeatedly proposes spokes which
        # the retained links make impossible. Detect that topology so optimize
        # can use the constrained continuation planner directly.
        self.prefer_continuation_planner = False
        if len(self.graph.preexisting_fields) >= 8:
            for component in nx.connected_components(existing_graph):
                if len(component) < 4:
                    continue
                component_edges = existing_graph.subgraph(
                    component).number_of_edges()
                if component_edges >= 2 * len(component) - 3:
                    self.prefer_continuation_planner = True
                    break
        self.ap_bound = theoretical_ap_upper_bound(
            self.graph, len(self.perim_portals))

    def optimize(self, num_field_iterations=100, num_cpus=1,
                 splitter_beam_width=8, route_candidate_plans=3,
                 max_field_attempts=None,
                 topology_search_runtime=None):
        """
        Generate many fielding plans, retain those that maximize Fields/AP,
        then use single-agent walking distance to build a bounded shortlist.
        Multi-agent routing later selects the final graph by actual
        completion time.

        Inputs:
          num_field_iterations :: integer
            The number of random field plans to generate before
            choosing the best. A larger number of iterations will
            mean the plan is more likely, or closer to, optimal, but
            it also increases runtime.
          num_cpus :: integer
            If 1, do not use multiprocessing.
            If < 1, use maximum available CPUs.
            Otherwise, use this many CPUs.
          splitter_beam_width :: integer
            Number of recursive splitter plans retained during beam search.
            Set to 0 to use only randomized splitter selection.
          route_candidate_plans :: integer
            Number of equal-AP field plans retained for actual
            multi-agent route evaluation. Single-agent plans retain one.
          max_field_attempts :: integer or None
            Candidate-wide randomized retry limit. None is unbounded.
          topology_search_runtime :: integer or None
            Wall-clock seconds for adaptive existing-Link topology search.
            None selects an input-scaled default below thirty minutes. Zero
            disables basin hopping while retaining greedy positive flips.

        Returns: Nothing
        """
        #
        # Generate many field plans using a Generator
        #
        if splitter_beam_width < 0:
            raise ValueError("splitter_beam_width cannot be negative")
        if route_candidate_plans < 1:
            raise ValueError("route_candidate_plans must be at least 1")
        if max_field_attempts is not None and max_field_attempts < 1:
            raise ValueError("max_field_attempts must be at least 1")
        if (topology_search_runtime is not None and
                topology_search_runtime < 0):
            raise ValueError("topology_search_runtime cannot be negative")
        if num_cpus < 1:
            num_cpus = mp.cpu_count()
        self.splitter_beam_width = splitter_beam_width
        self.route_candidate_plans = route_candidate_plans
        self.max_field_attempts = max_field_attempts
        candidate_limit = (route_candidate_plans
                           if self.num_agents > 1 else 1)
        upper_bound_signatures = set()
        ap_upper_reached = False
        generator = Generator(self)
        continuation_result = None
        if self.prefer_continuation_planner:
            if self.verbose:
                print("Starting constrained continuation planning.")
                start_time = time.time()
            continuation_result = \
                generator.generate_continuation_fallback(
                    topology_search_runtime=topology_search_runtime,
                    num_cpus=num_cpus)
            if continuation_result.ap >= 0:
                # A serialized replay is cheap and proves the generated order
                # satisfies dependencies, the two-fields-per-link invariant,
                # and the current link-under-field rule before selection.
                try:
                    Router(
                        continuation_result, self.portals_dists,
                        num_agents=1).route_agents()
                except ValueError as error:
                    continuation_result.ap = -1
                    continuation_result.length = np.inf
                    continuation_result.max_keys = np.inf
                    continuation_result.validation_error = str(error)
            if self.verbose:
                print("Continuation planning runtime: {0:.1f} seconds.".
                      format(time.time()-start_time))
                print()

        if (continuation_result is not None and
                continuation_result.ap >= 0):
            results = [continuation_result]
        elif num_cpus == 1:
            #
            # No multiprocessing
            #
            if self.verbose:
                print("Starting field generation with 1 CPU.")
                start_time = time.time()
            results = []
            progress_step = max(1, num_field_iterations // 10)
            for index in range(num_field_iterations):
                result = generator.generate(index)
                results.append(result)
                completed = index + 1
                if (self.verbose and
                        (completed == num_field_iterations or
                         completed % progress_step == 0)):
                    print("  field candidates: {0}/{1}".
                          format(completed, num_field_iterations))
                signature = _executable_upper_bound_signature(
                    result, self.ap_bound['ap'], self.portals_dists)
                if signature is not None:
                    upper_bound_signatures.add(signature)
                if len(upper_bound_signatures) >= candidate_limit:
                    ap_upper_reached = True
                    if self.verbose:
                        print("  theoretical AP upper bound reached; "
                              "stopping field generation early.")
                    break
            if self.verbose:
                print("Field generation runtime: {0:.1f} seconds.".
                      format(time.time()-start_time))
                print()
        else:
            #
            # multiprocessing
            #
            with mp.Pool(num_cpus) as pool:
                if self.verbose:
                    print("Starting field generation with {0} CPUs.".
                          format(num_cpus))
                    start_time = time.time()
                chunksize = max(
                    1, num_field_iterations // (num_cpus * 4))
                # Return candidates as soon as any worker completes. Ordered
                # imap can look frozen behind one pathological early task
                # even while later candidates have already finished.
                generated = pool.imap_unordered(
                    generator.generate,
                    range(num_field_iterations), chunksize=chunksize)
                results = []
                progress_step = max(1, num_field_iterations // 10)
                for result in generated:
                    results.append(result)
                    completed = len(results)
                    if (self.verbose and
                            (completed == num_field_iterations or
                             completed % progress_step == 0)):
                        print("  field candidates: {0}/{1}".
                              format(completed, num_field_iterations))
                    signature = _executable_upper_bound_signature(
                        result, self.ap_bound['ap'], self.portals_dists)
                    if signature is not None:
                        upper_bound_signatures.add(signature)
                    if len(upper_bound_signatures) >= candidate_limit:
                        ap_upper_reached = True
                        if self.verbose:
                            print("  theoretical AP upper bound reached; "
                                  "stopping field generation early.")
                        break
                if self.verbose:
                    print("Field generation runtime: {0:.1f} seconds.".
                          format(time.time()-start_time))
                    print()

        # Retain a general, deterministic baseline whenever existing links
        # are present. For sparse inputs it competes with randomized stacked
        # field candidates; for incompatible closed meshes it guarantees that
        # bounded legacy search can still return a real, executable plan.
        if (self.existing_links and continuation_result is None and
                not ap_upper_reached):
            if self.verbose:
                print("Generating constrained existing-Link continuation "
                      "candidate.")
                start_time = time.time()
            continuation_result = generator.generate_continuation_fallback(
                topology_search_runtime=topology_search_runtime,
                num_cpus=num_cpus)
            if continuation_result.ap >= 0:
                try:
                    Router(
                        continuation_result, self.portals_dists,
                        num_agents=1).route_agents()
                except ValueError as error:
                    continuation_result.ap = -1
                    continuation_result.length = np.inf
                    continuation_result.max_keys = np.inf
                    continuation_result.validation_error = str(error)
            results.append(continuation_result)
            if self.verbose:
                print("Continuation planning runtime: {0:.1f} seconds.".
                      format(time.time()-start_time))
                print()
        #
        # Retain a bounded, diverse shortlist from the highest AP tier that
        # passes an exact serialized execution replay. Multi-agent plans are
        # selected later using actual routed completion time; single-agent
        # distance remains the cheap prefilter within each AP tier.
        limited_candidates = sum(
            bool(getattr(result, 'field_search_limited', False))
            for result in results)
        if self.verbose and limited_candidates:
            print("  field candidates stopped at retry budget: {0}/{1}".
                  format(limited_candidates, len(results)))
            print()

        try:
            self.route_candidates = _select_executable_route_candidates(
                results, candidate_limit, self.portals_dists)
        except ValueError as error:
            if limited_candidates:
                raise ValueError(
                    "No valid field plan completed within the per-candidate "
                    "retry budget. Increase --max_field_attempts or reduce "
                    "the Portal/existing-Link set.") from error
            raise
        self.graph = self.route_candidates[0]
        if self.graph.ap > self.ap_bound['ap']:
            raise ValueError(
                "Generated AP exceeds the mathematical upper bound; "
                "the plan statistics are inconsistent.")
        self.graph.ap_upper_bound = self.ap_bound['ap']
        self.graph.ap_upper_gap = self.ap_bound['ap'] - self.graph.ap
        print("==============================")
        print("Maxfield Plan Results:")
        print("    portals         = {0}".
              format(len(self.portals_gno)))
        print("    existing links  = {0}".
              format(self.graph.num_existing_links))
        print("    planned links   = {0}".
              format(self.graph.num_links))
        print("    existing fields = {0}".
              format(self.graph.num_existing_fields))
        print("    new fields      = {0}".
              format(self.graph.num_fields))
        if (hasattr(self.graph, 'continuation_topology') and
                self.graph.continuation_topology.get('triangle_gain', 0)):
            topology = self.graph.continuation_topology
            print("    AP topology gain = +{0} fields ({1})".
                  format(
                      topology.get('triangle_gain', 0),
                      topology.get('method', 'positive edge flips')))
        print("    AP from new portals = {0}".
              format(self.graph.ap_portals))
        print("    AP from links   = {0}".
              format(self.graph.ap_links))
        print("    AP from fields  = {0}".
              format(self.graph.ap_fields))
        print("    TOTAL AP        = {0}".
              format(self.graph.ap))
        print("    theoretical AP upper bound = {0}".
              format(self.graph.ap_upper_bound))
        gap_percentage = (
            100. * self.graph.ap_upper_gap / self.graph.ap_upper_bound
            if self.graph.ap_upper_bound else 0.)
        print("    maximum possible AP gap <= {0} ({1:.2f}%)".
              format(self.graph.ap_upper_gap, gap_percentage))
        if self.graph.ap_upper_gap == 0:
            print("    AP conclusion   = theoretical upper bound reached; "
                  "maximum AP proven")
        else:
            print("    AP conclusion   = true optimum is between current AP "
                  "and the theoretical upper bound")
        if (hasattr(self.graph, 'route_length_before') and
                self.graph.length < self.graph.route_length_before):
            print("    route walk      = {0:.1f} km (before {1:.1f} km)".
                  format(
                      self.graph.length / 1000.,
                      self.graph.route_length_before / 1000.))
        print("==============================")
        print()

    def route_agents(self, max_route_solutions=100,
                     max_route_runtime=60):
        """
        Determine optimal agent link assignments and routes to
        minimize build time. The assignments and build times are
        saved as attributes to the plan.

        Inputs:
          max_route_solutions :: integer
            Approximate total solution budget, divided among retained field
            plans before choosing the fastest actual route.
          max_route_runtime :: integer
            Approximate total routing runtime in seconds, divided among
            retained field plans.

        Returns: Nothing
        """
        candidates = self.route_candidates or [self.graph]
        num_candidates = len(candidates)
        route_solutions = max(1, max_route_solutions // num_candidates)
        route_runtime = max(1, max_route_runtime // num_candidates)

        if self.verbose:
            print("Optimizing agent link assignments for {0} field plan(s).".
                  format(num_candidates))
            start = time.time()

        routed_candidates = []
        route_errors = []
        for index, graph in enumerate(candidates):
            router = Router(
                graph, self.portals_dists, self.num_agents,
                max_route_solutions=route_solutions,
                max_route_runtime=route_runtime)
            try:
                assignments = router.route_agents()
            except ValueError as error:
                route_errors.append((index, str(error)))
                continue
            build_time = max(
                (assignment['depart'] for assignment in assignments),
                default=0)
            routed_candidates.append({
                'graph': graph,
                'assignments': assignments,
                'build_time': build_time,
                'fallback': router.used_safe_fallback,
                'validation_error': router.validation_error,
                'index': index,
            })
            if self.verbose:
                print("  candidate {0}: {1:.1f} minutes{2}".
                      format(index + 1, build_time / 60.,
                             " (safe fallback)"
                             if router.used_safe_fallback else ""))

        if not routed_candidates:
            raise ValueError(
                "No retained field plan produced a valid agent route: {0}".
                format(route_errors))

        best = min(
            routed_candidates,
            key=lambda result: (
                -result['graph'].ap,
                -preferred_key_count(result['graph']),
                result['build_time'], result['graph'].length,
                result['index']))
        self.graph = best['graph']
        assignments = best['assignments']
        self.build_time = best['build_time']

        if self.verbose and best['fallback']:
            print("Selected route uses the safe fallback.")
            print("Validation error: {0}".
                  format(best['validation_error']))
        if self.verbose:
            print("Route optimization runtime: {0:.1f} seconds".
                  format(time.time()-start))
            print()
            print("Total plan build time: {0:.1f} minutes".
                  format(self.build_time/60.))
            print()
        #
        # Route optimization may have changed the build order, so
        # we should update the link and field dependencies
        #
        for i, ass in enumerate(assignments):
            self.graph.edges[ass['location'],ass['link']]['order'] = i
        reset(self.graph, self.portals_dists)
        #
        # Save attributes
        #
        self.assignments = assignments
        self.route_candidates = [self.graph]
        preferred = self.graph.graph.get('prefer_key_portal')
        if preferred is not None:
            print("Preferred key Portal #{0} ({1}): {2} keys used by new Links.".
                  format(preferred, self.portals[preferred]['name'],
                         preferred_key_count(self.graph)))
