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
import numpy as np
from .field import (DeadendError, Field, SearchLimitError,
                    add_link, can_originate_link)
from .fielder import Fielder
from .continuation import (continuous_order, edge_sets,
                           explore_topologies, improve_topology,
                           schedule_topology)
from .direction import DirectionError, optimize_link_directions
from .linkstate import (existing_links, planned_in_degree,
                        planned_links)
from .reorder import reorder_links_origin
from .reorder import reorder_links_depends
from .reorder import get_path_length

# Timeout link reordering after this many iterations
_N_REORDER_ATTEMPTS = 100

# AP gained for various actions
_AP_PER_PORTAL = 1750 # assuming capture and full resonator deployment
_AP_PER_LINK = 313
_AP_PER_FIELD = 1250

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
            The index of this Generator object, which is typically
            called via multiprocessing.Pool. Unused.

        Returns: graph
          graph :: nextworkx graph object
            A copy of self.plan.graph, now completed.
        """
        #
        # Copy the original graph for completion
        #
        graph = copy.deepcopy(self.plan.graph)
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

    def generate_continuation_fallback(self):
        """Extend retained Intel links with an AP-first executable plan.

        The legacy generator builds stacked field trees and can be unable to
        represent an already closed, disconnected Intel mesh. Start with a
        shortest-link planar completion, then use positive diagonal flips to
        increase the number of triangle Fields without changing the retained
        Intel state or total Link count. Every candidate is rebuilt in an
        order which completes no more than two Fields per Link, direction
        optimized, route reordered, and replay validated.
        """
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

        attempts = explore_topologies(
            len(topology_graph.nodes), retained_edges, improved_planned,
            self.plan.portals_gno, self.plan.portals_dists,
            initial_triangles=topology['initial_triangles'])
        if attempts:
            # Intensify from the strongest basin found in the first pass.
            # A separate deterministic seed is derived from that topology,
            # making this more reliable than one very long annealing walk.
            strongest_edges, _ = attempts[0]
            attempts = explore_topologies(
                len(topology_graph.nodes), retained_edges,
                strongest_edges, self.plan.portals_gno,
                self.plan.portals_dists,
                initial_triangles=topology['initial_triangles'],
                restarts=8, steps=400) + attempts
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
        for planned_edges, diagnostics in attempts:
            identity = frozenset(planned_edges)
            unique_attempts.setdefault(identity, diagnostics)
        attempts = sorted(
            [(set(identity), diagnostics)
             for identity, diagnostics in unique_attempts.items()],
            key=lambda item: (
                -item[1]['final_triangles'],
                tuple(sorted(item[0]))))

        for planned_edges, diagnostics in attempts:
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
        # undirected field geometry and AP while minimizing the largest
        # key shortage, subject to outbound-link limits.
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
        return graph
