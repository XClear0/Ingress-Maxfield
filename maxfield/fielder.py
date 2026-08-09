#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ingress Maxfield - fielder.py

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
from collections import Counter

import numpy as np

from .direction import DirectionError, optimize_link_directions
from .field import (Field, DeadendError, SearchLimitError,
                    outbound_limit)
from .linkstate import planned_in_degree
from .splitter import plan_field_splits

# Number of attempts to complete a field in the event of a deadend
_N_FIELD_ATTEMPTS = 100

# Default number of recursive splitter trees retained at each beam step.
_DEFAULT_SPLITTER_BEAM_WIDTH = 8

# Trial only the strongest few splitter trees for each anchor. Testing every
# retained tree adds substantial runtime with little improvement in final key
# pressure because the beam score has already filtered the weaker trees.
_ANCHOR_SPLITTER_TRIALS = 2


def anchor_variants(vertices):
    """Return the three triangle rotations, one for each root anchor."""
    vertices = list(vertices)
    if len(vertices) != 3:
        raise ValueError("A field must have exactly three vertices.")
    return [vertices[offset:] + vertices[:offset]
            for offset in range(3)]


def _graph_pressure_score(graph, direction_result):
    """Rank a trial graph by current key and outbound-link pressure."""
    shortages = [
        planned_in_degree(graph, portal) -
        graph.nodes[portal].get('keys', 0)
        for portal in graph.nodes]
    outbound_pressure = [
        graph.out_degree(portal) / outbound_limit(graph, portal)
        for portal in graph.nodes]

    return (
        direction_result['max_keys'],
        direction_result['max_indegree'],
        sum(max(0, shortage) ** 2 for shortage in shortages),
        max(outbound_pressure, default=0),
        sum(graph.out_degree(portal) ** 2 for portal in graph.nodes),
    )


def rank_field_candidates(graph, portals_gno, candidates):
    """Trial-build and rank complete field trees without mutating graph.

    Root-anchor choice fixes the direction of many non-reversible jet links.
    Each candidate is therefore built on a private graph copy, its reversible
    links are optimally oriented, and its observed portal pressure is used for
    ranking. Candidates that cannot be built are discarded.
    """
    ranked = []
    for index, candidate in enumerate(candidates):
        trial_graph = copy.deepcopy(graph)
        trial_field = copy.deepcopy(candidate)
        try:
            trial_field.build_links(trial_graph, portals_gno)
            trial_field.build_final_links(trial_graph, portals_gno)
            direction_result = optimize_link_directions(trial_graph)
        except (DeadendError, DirectionError):
            continue
        score = _graph_pressure_score(trial_graph, direction_result)
        ranked.append((score, index, candidate))

    ranked.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in ranked]


class Fielder:
    """
    The Fielder object handles the field generation for a plan.
    """
    def __init__(self, graph, portals_gno,
                 splitter_beam_width=_DEFAULT_SPLITTER_BEAM_WIDTH,
                 max_attempts=None):
        """
        Create a new Fielder object.

        Inputs:
          graph :: networkx.DiGraph object
            The graph we are fielding
          portals_gno :: (N,2) array of scalars
            The gnomonic projection coordinates of N portals
          splitter_beam_width :: integer
            Number of recursive splitter plans retained during beam search.
            Set to 0 to use only randomized splitter selection.
          max_attempts :: integer or None
            Maximum total randomized field-build attempts for this candidate.
            None retains unbounded legacy behavior.

        Returns: fielder
          fielder :: fielder.Fielder object
            A new Fielder object.
        """
        self.graph = graph
        self.portals_gno = portals_gno
        self.splitter_beam_width = splitter_beam_width
        self.max_attempts = max_attempts
        self.attempts = 0
        self.failure_counts = Counter()
        if max_attempts is not None:
            self.graph.graph['_field_search_budget'] = {
                'limit': max_attempts * 32,
                'used': 0,
            }

    def begin_attempt(self):
        """Consume one candidate-wide retry allowance."""
        if (self.max_attempts is not None and
                self.attempts >= self.max_attempts):
            raise SearchLimitError(
                "Field candidate exhausted its {0} attempt budget.".
                format(self.max_attempts))
        self.attempts += 1

    def reset(self, num_links, num_firstgen):
        """
        In the event that we reach a DeadendError whilst fielding,
        this function will return the graph state to its previous
        state.

        Inputs:
          num_links :: integer
            The number of links in the previous graph state
          num_firstgen :: integer
            The number of first generation fields in the previous
            graph state

        Returns: Nothing
        """
        # remove links
        for link in self.graph.link_order[num_links:]:
            self.graph.remove_edge(link[0], link[1])
        # update link order
        self.graph.link_order = \
            self.graph.link_order[:num_links]
        # update firsgen_fields
        self.graph.firstgen_fields = \
            self.graph.firstgen_fields[:num_firstgen]

    def make_fields(self, perim_portals):
        """
        Recursively generate fields to fill the graph. Do so by
        starting with a random perimeter portal and its neighbors as
        the vertices of the initial field. Build fields within that
        initial field until all interior portals are used. Then, move
        on to neighboring portals and recursively call this function.

        Inputs:
          perim_portals :: M-length array of scalars
            The indices of M portals along the convex hull

        Returns: success
          success :: boolean
            True if fielding converged
        """
        #
        # Check if we've reached the end of recursion
        #
        num_perim = len(perim_portals)
        if num_perim < 3:
            return True
        #
        # Get initial number of links and fields in graph in case we
        # need to reset. These attributes may not exist if we've
        # just started
        #
        try:
            num_links = len(self.graph.link_order)
        except AttributeError:
            num_links = 0
            self.graph.link_order = []
        try:
            num_firstgen = len(self.graph.firstgen_fields)
        except AttributeError:
            num_firstgen = 0
            self.graph.firstgen_fields = []
        #
        # Loop over random permutation of perimeter portals
        #
        for i in np.random.permutation(range(len(perim_portals))):
            #
            # Build initial field from neighboring perimeter portals
            #
            triangle = list(perim_portals[
                [i, i-1, (i+1) % num_perim]])
            vertices = np.random.permutation(triangle)
            beam_fields = []
            if self.splitter_beam_width:
                candidates = []
                for anchored_vertices in anchor_variants(triangle):
                    fld_template = Field(
                        anchored_vertices, exterior=True)
                    anchor_plans = plan_field_splits(
                        fld_template, self.graph, self.portals_gno,
                        beam_width=self.splitter_beam_width)
                    candidates.extend(
                        anchor_plans[:_ANCHOR_SPLITTER_TRIALS])
                beam_fields = rank_field_candidates(
                    self.graph, self.portals_gno, candidates)
            #
            # Try to build fields within this field
            #
            for attempt in range(_N_FIELD_ATTEMPTS):
                self.begin_attempt()
                # Try the best complete beam plans first. If link-direction
                # constraints reject all of them, retain the original random
                # construction as a robust fallback.
                if attempt < len(beam_fields):
                    fld = beam_fields[attempt]
                else:
                    fld = Field(vertices, exterior=True)
                try:
                    fld.build_links(
                        self.graph, self.portals_gno)
                    fld.build_final_links(
                        self.graph, self.portals_gno)
                    break
                except DeadendError as error:
                    self.failure_counts[error.explain] += 1
                    self.reset(num_links, num_firstgen)
            else:
                # build did not succeed, move on to next permutation
                continue
            #
            # Build succeeded, so now let's move on to neighboring
            # perimeter portals
            #
            new_perim_portals = \
                perim_portals[perim_portals != perim_portals[i]]
            if not self.make_fields(new_perim_portals):
                self.failure_counts[
                    'Neighboring perimeter recursion failed.'] += 1
                self.reset(num_links, num_firstgen)
                # move on to next permutation
                continue
            #
            # This field and the neighbors succeeded
            #
            self.graph.firstgen_fields.append(fld)
            return True
        #
        # There was no solution
        #
        return False
