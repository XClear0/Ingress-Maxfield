#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ingress Maxfield - generator.py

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

import copy
import itertools
import time
import numpy as np
from . import tuning
from .field import (DeadendError, Field, SearchLimitError,
                    add_link, can_originate_link)
from .fielder import Fielder
from .continuation import (continuous_order, edge_sets,
                           explore_topologies, improve_topology,
                           schedule_topology)
from .direction import DirectionError, optimize_link_directions
from .linkstate import (existing_links, planned_in_degree,
                        planned_links, preferred_key_count)
from .reorder import reorder_links_origin
from .reorder import reorder_links_depends
from .reorder import get_path_length

# Timeout link reordering after this many iterations
_N_REORDER_ATTEMPTS = 100

# AP gained for various actions
_AP_PER_PORTAL = 1750 # assuming capture and full resonator deployment
_AP_PER_LINK = 313
_AP_PER_FIELD = 1250


def _field_candidate_seed(index, portal_count, existing_link_count):
    """Return a deterministic, distinct NumPy seed for one candidate."""
    return int((
        (int(index) + 1) * 2654435761 +
        int(portal_count) * 2246822519 +
        int(existing_link_count) * 3266489917
    ) & 0xffffffff)

def reset(graph, portals_dists=None):
    """
    After re-ordering links in the plan, we must reset the
    link field assignments and dependencies.

    Inputs:
      graph :: networkx.DiGraph object
        The graph we are resetting
      portals_dists :: (N,N) array of scalars or None
        Portal distances used to apply the link-under-field rule.

    Returns: Nothing
    """
    for link in graph.edges:
        graph.edges[link]['depends'] = []
        graph.edges[link]['fields'] = []
    for fld in graph.firstgen_fields:
        fld.assign_fields_to_links(graph, portals_dists)

class Generator:
    """
    The Generator object handles the field generation for a plan.
    """
    def __init__(self, plan):
        """
        Create a new Generator object.

        Inputs:
          plan :: plan.Plan object
            The plan for which we are creating fields.

        Returns: generator
          generator :: generator.Generator object
            A new Generator object.
        """
        self.plan = plan

    def generate(self, num):
        """
        Generate a fielding plan for this graph and re-order links
        to optimize single-agent walking distance. Several attributes
        are added to the returned graph.

        N.B. Ideally we would like to re-order links in this plan to
        minimize the total plan time. Unfortunately, that requires
        determining agent assignments, which is slow. Instead, we
        re-order links to minimize the total walking distance assuming
        1 agent, which should be okay.

        Inputs:
          num :: integer
            Candidate index used as an independent deterministic random seed.

        Returns: graph
          graph :: nextworkx graph object
            A copy of self.plan.graph, now completed.
        """
        #
        # Copy the original graph for completion
        #
        graph = copy.deepcopy(self.plan.graph)
        random_seed = _field_candidate_seed(
            num, len(self.plan.portals), len(self.plan.existing_links))
        # Fielder and splitter currently use NumPy's module-level random API.
        # Reseeding per task prevents forked workers from exploring identical
        # candidates while preserving reproducibility across worker counts.
        np.random.seed(random_seed)
        graph.random_seed = random_seed
        #
        # Initialize fielder
        #
        fielder = Fielder(
            graph, self.plan.portals_gno,
            splitter_beam_width=self.plan.splitter_beam_width,
            max_attempts=self.plan.max_field_attempts)
        #
        # Attempt to generate fields to fill the graph
        #
        try:
            success = fielder.make_fields(self.plan.perim_portals)
        except SearchLimitError:
            success = False
            graph.field_search_limited = True
        graph.field_attempts = fielder.attempts
        graph.field_search_work = graph.graph.get(
            '_field_search_budget', {}).get('used', 0)
        graph.field_failure_counts = dict(fielder.failure_counts)
        if not success:
            #
            # No valid solution.
            #
            graph.ap = -1
            graph.length = np.inf
            graph.max_keys = np.inf
            return graph
        return self._finalize_graph(graph, reorder=True)

    def generate_continuation_fallback(self, topology_search_runtime=None,
                                       num_cpus=1):
        """Extend retained Intel links with an AP-first executable plan.

        The legacy generator builds stacked field trees and can be unable to
        represent an already closed, disconnected Intel mesh. Start with a
        shortest-link planar completion, then use positive diagonal flips to
        increase the number of triangle Fields without changing the retained
        Intel state or total Link count. Every candidate is rebuilt in an
        order which completes no more than two Fields per Link, direction
        optimized, route reordered, and replay validated.
        """
        search_started = time.monotonic()
        if topology_search_runtime is None:
            topology_search_runtime = tuning.auto_topology_search_runtime(
                len(self.plan.graph.nodes), len(self.plan.existing_links))
        topology_search_runtime = max(0, int(topology_search_runtime))
        topology_workers = max(1, int(num_cpus or 1))
        preferred = self.plan.graph.graph.get('prefer_key_portal')
        hard_deadline = search_started + topology_search_runtime
        validation_reserve = (
            min(
                30.0,
                max(
                    topology_search_runtime * 0.05,
                    min(5.0, topology_search_runtime * 0.25)))
            if topology_search_runtime else 0.0)
        search_deadline = max(
            search_started, hard_deadline - validation_reserve)

        topology_graph = copy.deepcopy(self.plan.graph)
        topology_graph.firstgen_fields = []
        neighbors = {portal: set() for portal in topology_graph.nodes}
        for portal1, portal2 in topology_graph.edges:
            neighbors[portal1].add(portal2)
            neighbors[portal2].add(portal1)

        candidates = sorted(
            (self.plan.portals_dists[portal1, portal2], portal1, portal2)
            for portal1, portal2 in itertools.combinations(
                topology_graph.nodes, 2)
            if portal2 not in neighbors[portal1])
        for _distance, portal1, portal2 in candidates:
            if portal2 in neighbors[portal1]:
                continue
            common_neighbors = sorted(
                neighbors[portal1] & neighbors[portal2])
            if len(common_neighbors) > 2:
                continue
            previous_links = len(topology_graph.link_order)
            try:
                add_link(
                    topology_graph, portal1, portal2, reversible=True)
            except DeadendError:
                continue
            if len(topology_graph.link_order) == previous_links:
                continue
            neighbors[portal1].add(portal2)
            neighbors[portal2].add(portal1)

        retained_edges, base_planned = edge_sets(topology_graph)
        improved_planned, topology = improve_topology(
            len(topology_graph.nodes), retained_edges, base_planned,
            self.plan.portals_gno, self.plan.portals_dists)

        attempts = []
        archive = {}
        best_score = topology['final_triangles']
        field_score_upper = (
            self.plan.ap_bound['existing_field_count'] +
            self.plan.ap_bound['new_field_upper'])
        wave = 0
        measured_steps_per_second = None
        last_report = search_started

        if (self.plan.verbose and topology_search_runtime and
                topology_workers > 1):
            print("  topology basin hopping: up to {0} parallel restart "
                  "worker(s).".format(topology_workers))

        while (topology_search_runtime and
               (best_score < field_score_upper or preferred is not None) and
               time.monotonic() < search_deadline):
            ranked_archive = sorted(
                archive.values(),
                key=lambda item: (
                    -item[1]['final_triangles'],
                    tuple(sorted(item[0]))))
            if wave == 0 or not ranked_archive:
                starting_edges = improved_planned
            else:
                frontier = ranked_archive[:12]
                starting_edges = frontier[(wave - 1) % len(frontier)][0]

            if wave == 0:
                restarts = None
                steps = None
                seed_offset = 0
            elif wave == 1:
                # Preserve the strong deterministic intensification pass
                # which establishes a useful incumbent before diversification.
                restarts = 8
                steps = 400
                seed_offset = 0
            else:
                restarts = 2
                remaining = max(0.1, search_deadline-time.monotonic())
                target_wave_seconds = min(30.0, remaining)
                if measured_steps_per_second is None:
                    steps = min(
                        800, max(90, len(topology_graph.nodes) * 4))
                else:
                    steps = min(1200, max(
                        90, int(
                            measured_steps_per_second *
                            target_wave_seconds / restarts)))
                seed_offset = (wave - 1) * 104729

            wave_started = time.monotonic()
            found = explore_topologies(
                len(topology_graph.nodes), retained_edges,
                starting_edges, self.plan.portals_gno,
                self.plan.portals_dists,
                initial_triangles=topology['initial_triangles'],
                restarts=restarts, steps=steps,
                candidate_limit=32, seed_offset=seed_offset,
                deadline=search_deadline,
                minimum_score=max(
                    topology['final_triangles'] + int(preferred is None),
                    best_score - 3),
                maximum_score=(field_score_upper if preferred is None
                               else None),
                num_workers=topology_workers)
            wave_elapsed = max(0.001, time.monotonic()-wave_started)
            used_restarts = (restarts if restarts is not None else
                             min(7, max(
                                 3, len(topology_graph.nodes) // 24 + 2)))
            used_steps = (steps if steps is not None else
                          min(360, max(
                              90, len(topology_graph.nodes) * 3)))
            observed_rate = used_restarts * used_steps / wave_elapsed
            if measured_steps_per_second is None:
                measured_steps_per_second = observed_rate
            else:
                measured_steps_per_second = (
                    0.65 * measured_steps_per_second +
                    0.35 * observed_rate)

            previous_best = best_score
            for planned_edges, diagnostics in found:
                identity = frozenset(planned_edges)
                archive.setdefault(
                    identity, (set(planned_edges), diagnostics))
                best_score = max(
                    best_score, diagnostics['final_triangles'])
            if len(archive) > 96:
                keep = sorted(
                    archive.items(),
                    key=lambda item: (
                        -item[1][1]['final_triangles'],
                        tuple(sorted(item[0]))))[:96]
                archive = dict(keep)

            now = time.monotonic()
            if self.plan.verbose and best_score > previous_best:
                print("  topology search: +{0} Fields after {1:.1f}s "
                      "({2} search wave(s))".
                      format(
                          best_score-topology['initial_triangles'],
                          now-search_started, wave+1))
                last_report = now
            elif self.plan.verbose and now-last_report >= 60:
                print("  topology search: best +{0} Fields, {1:.0f}s "
                      "of {2}s used ({3} wave(s))".
                      format(
                          best_score-topology['initial_triangles'],
                          now-search_started, topology_search_runtime,
                          wave+1))
                last_report = now
            wave += 1

        attempts.extend(archive.values())
        attempts.append((improved_planned, topology))
        attempts.append((base_planned, {
            'method': 'shortest_planar_completion',
            'flips': [],
            'triangle_gain': 0,
            'initial_triangles': topology['initial_triangles'],
            'final_triangles': topology['initial_triangles'],
        }))

        # Full gameplay validation is more expensive than geometric search.
        # Deduplicate candidates, then try them strictly by Field/AP score so
        # no route or key statistic can displace a higher-Field topology.
        unique_attempts = {}
        search_elapsed = time.monotonic() - search_started
        for planned_edges, diagnostics in attempts:
            diagnostics = dict(diagnostics)
            diagnostics.update({
                'search_budget_seconds': topology_search_runtime,
                'search_elapsed_seconds': round(search_elapsed, 3),
                'search_waves': wave,
                'search_candidates': len(archive),
                'search_workers': topology_workers,
            })
            identity = frozenset(planned_edges)
            unique_attempts.setdefault(identity, diagnostics)
        attempts = sorted(
            [(set(identity), diagnostics)
             for identity, diagnostics in unique_attempts.items()],
            key=lambda item: (
                -item[1]['final_triangles'],
                -sum(preferred in link for link in item[0]),
                tuple(sorted(item[0]))))

        attempted = set()
        best_graph = None
        for planned_edges, diagnostics in attempts:
            if (topology_search_runtime and
                    time.monotonic() >= hard_deadline):
                break
            if (best_graph is not None and diagnostics['final_triangles'] <
                    best_graph.num_fields + best_graph.num_existing_fields):
                break
            attempted.add(frozenset(planned_edges))
            graph = self._build_continuation_candidate(
                retained_edges, planned_edges, diagnostics)
            if graph is not None:
                if preferred is None:
                    return graph
                if (best_graph is None or
                        (graph.ap, preferred_key_count(graph), -graph.length) >
                        (best_graph.ap, preferred_key_count(best_graph),
                         -best_graph.length)):
                    best_graph = graph

        if best_graph is not None:
            return best_graph

        # Always retain a deterministic executable fallback, even when the
        # AP search consumed its full budget while higher candidates failed
        # direction or field-order validation.
        for planned_edges, diagnostics in (
                (improved_planned, topology),
                (base_planned, {
                    'method': 'shortest_planar_completion',
                    'flips': [],
                    'triangle_gain': 0,
                    'initial_triangles': topology['initial_triangles'],
                    'final_triangles': topology['initial_triangles'],
                })):
            if frozenset(planned_edges) in attempted:
                continue
            graph = self._build_continuation_candidate(
                retained_edges, planned_edges, diagnostics)
            if graph is not None:
                return graph

        graph = copy.deepcopy(self.plan.graph)
        graph.ap = -1
        graph.length = np.inf
        graph.max_keys = np.inf
        return graph

    def _build_continuation_candidate(
            self, retained_edges, planned_edges, diagnostics):
        """Materialize, orient, route-optimize, and validate one topology."""
        schedule = schedule_topology(
            len(self.plan.graph.nodes), retained_edges, planned_edges,
            self.plan.portals_dists)
        if schedule is None:
            return None

        graph = copy.deepcopy(self.plan.graph)
        graph.firstgen_fields = []
        generated_fields = []
        for (portal1, portal2), common_neighbors in schedule:
            if can_originate_link(graph, portal1, portal2):
                origin, target = portal1, portal2
            elif can_originate_link(graph, portal2, portal1):
                origin, target = portal2, portal1
            else:
                return None
            order = len(graph.link_order)
            graph.add_edge(
                origin, target, order=order, reversible=True,
                fields=[], depends=[], existing=False)
            graph.link_order.append((origin, target))
            for neighbor in common_neighbors:
                field = Field(
                    [portal1, portal2, neighbor], exterior=False)
                field.get_contents(
                    self.plan.portals_gno,
                    graph.graph.setdefault('_field_contents_cache', {}))
                generated_fields.append(field)

        graph.firstgen_fields = generated_fields
        graph.continuation_fallback = True
        graph.continuation_topology = diagnostics
        graph = self._finalize_graph(graph, reorder=False)
        if graph.ap < 0:
            return None

        # The triangle-incidence schedule proves the two-Fields-per-Link
        # invariant, but it may activate a Field before a long outbound Link
        # from its interior. Try the field-aware continuity scheduler even
        # when that baseline order fails Router validation.
        from .router import Router
        baseline = copy.deepcopy(graph)
        baseline.route_length_before = graph.length
        baseline_valid = True
        try:
            Router(
                baseline, self.plan.portals_dists,
                num_agents=1).route_agents()
        except ValueError:
            baseline_valid = False
        graph.route_length_before = graph.length

        order = continuous_order(graph, self.plan.portals_dists)
        if order is not None:
            for link_order, link in enumerate(order):
                graph.edges[link]['order'] = link_order
            graph.link_order = list(order)
            reset(graph, self.plan.portals_dists)
            graph.num_fields = np.sum([
                len(graph.edges[link]['fields'])
                for link in planned_links(graph)])
            graph.length = get_path_length(
                graph, self.plan.portals_dists)
            try:
                Router(
                    graph, self.plan.portals_dists,
                    num_agents=1).route_agents()
            except ValueError:
                pass
            else:
                graph.route_continuity_optimized = True
                graph.route_length_after = graph.length
                return graph
        if baseline_valid:
            return baseline
        return None

    def _finalize_graph(self, graph, reorder):
        """Orient, order, score, and return a completed candidate graph."""
        #
        # Assign fields and link dependencies to all links in graph
        #
        for fld in graph.firstgen_fields:
            fld.assign_fields_to_links(
                graph, self.plan.portals_dists)
        #
        # Re-arrange links to minimize build time by grouping links with
        # common origins.
        #
        if reorder:
            reorder_links_origin(graph)
        #
        # Optimize all reversible link directions. This preserves the
        # undirected field geometry and AP while satisfying outbound limits.
        #
        try:
            graph.direction_optimization = optimize_link_directions(graph)
        except DirectionError:
            graph.ap = -1
            graph.length = np.inf
            graph.max_keys = np.inf
            return graph
        #
        # Re-ordering and direction optimization may have altered fields
        # and dependencies, so reset and re-determine
        #
        reset(graph, self.plan.portals_dists)
        #
        # Re-arrange links to minimize build time by moving blocks
        # of links around. Do so until there is no further
        # improvement or we timeout.
        #
        if reorder:
            num_tries = 0
            while (reorder_links_depends(graph, self.plan.portals_dists)
                   and num_tries < _N_REORDER_ATTEMPTS):
                # Re-ordering may have altered fields and dependencies, so
                # reset and re-determine.
                reset(graph, self.plan.portals_dists)
                num_tries += 1
        #
        # Determine the maximum number of keys needed for any portal
        #
        graph.max_keys = np.max([
            planned_in_degree(graph, i)-portal['keys']
            for i, portal in enumerate(self.plan.portals)])
        #
        # Save link and field numbers to graph
        #
        graph.num_existing_links = len(existing_links(graph))
        graph.num_links = len(planned_links(graph))
        graph.num_existing_fields = len(
            getattr(graph, 'preexisting_fields', []))
        graph.num_fields = np.sum([
            len(graph.edges[link]['fields'])
            for link in planned_links(graph)])
        #
        # Get final walking length if this plan for one agent
        #
        graph.length = get_path_length(graph, self.plan.portals_dists)
        #
        # Save attributes to graph and return
        #
        linked_portals = {
            portal for link in existing_links(graph) for portal in link}
        graph.num_existing_portals = len(linked_portals)
        graph.ap_portals = _AP_PER_PORTAL * (
            len(self.plan.portals_gno)-graph.num_existing_portals)
        graph.ap_links = _AP_PER_LINK * graph.num_links
        graph.ap_fields = _AP_PER_FIELD * graph.num_fields
        graph.ap = graph.ap_portals + graph.ap_links + graph.ap_fields
        return self._prefer_portal_keys(graph)

    def _prefer_portal_keys(self, graph):
        """Keep a preferred orientation only after replaying a legal route."""
        preferred = graph.graph.get('prefer_key_portal')
        if preferred is None:
            return graph

        candidate = copy.deepcopy(graph)
        candidate.direction_optimization = optimize_link_directions(
            candidate, prefer_key_portal=preferred)
        if preferred_key_count(candidate) <= preferred_key_count(graph):
            return graph

        from .router import Router
        reset(candidate, self.plan.portals_dists)
        try:
            Router(candidate, self.plan.portals_dists, num_agents=1).route_agents()
        except ValueError:
            # Reversing long links can introduce new field-order dependencies.
            # Try a field-aware schedule, retaining the original if it fails.
            order = continuous_order(candidate, self.plan.portals_dists)
            if order is None:
                return graph
            for index, link in enumerate(order):
                candidate.edges[link]['order'] = index
            candidate.link_order = list(order)
            reset(candidate, self.plan.portals_dists)
            try:
                Router(candidate, self.plan.portals_dists,
                       num_agents=1).route_agents()
            except ValueError:
                return graph

        candidate.length = get_path_length(candidate, self.plan.portals_dists)
        candidate.max_keys = max(
            planned_in_degree(candidate, portal) - data['keys']
            for portal, data in enumerate(self.plan.portals))
        return candidate
