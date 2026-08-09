#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ingress Maxfield - field.py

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

import itertools
import numpy as np

from . import geometry
from .linkstate import is_existing_link
from .rules import link_allowed_under_field

_OUTGOING_LIMIT = 8
_OUTGOING_LIMIT_SBUL = 24  # assume deployed with two SBULs


class DeadendError(Exception):
    """
    Exception in case of failure to converge
    """

    def __init__(self, message):
        super(DeadendError, self).__init__(message)
        self.explain = message


class SearchLimitError(RuntimeError):
    """Raised when one field candidate exhausts its work budget."""


def consume_search_work(graph, units=1):
    """Charge deterministic work units to the current field candidate."""
    budget = graph.graph.get('_field_search_budget')
    if budget is None:
        return
    budget['used'] += units
    if budget['used'] > budget['limit']:
        raise SearchLimitError(
            "Field candidate exhausted its {0} work-unit budget.".
            format(budget['limit']))


def outbound_limit(graph, portal):
    """Return the maximum number of outbound links for a portal."""
    if graph.nodes[portal]['sbul']:
        return _OUTGOING_LIMIT_SBUL
    return _OUTGOING_LIMIT


def can_add_outbound(graph, portal):
    """
    Check if a link can be added outbound from a portal.

    Inputs:
      graph :: networkx.DiGraph object
        The graph for this plan
      portal :: integer
        The index of the origin portal

    Returns: can_add
      can_add :: boolean
        True if we can add another outgoing link from portal
    """
    return graph.out_degree(portal) < outbound_limit(graph, portal)


def can_originate_link(graph, origin, destination):
    """Return whether a new link may originate at this Portal now."""
    if not graph.nodes[origin].get('under_existing_field', False):
        return True
    portals_dists = graph.graph.get('portals_dists')
    if portals_dists is None:
        return True
    return link_allowed_under_field(portals_dists[origin, destination])


def link_crosses_graph(graph, portal1, portal2):
    """Return True when a proposed link crosses any retained graph link."""
    portals_gno = graph.graph.get('portals_gno')
    if portals_gno is None:
        return False
    proposed = (portal1, portal2)

    # Existing links never change during candidate construction. Cache the
    # result against that fixed set so randomized retries do not repeat the
    # same geometry checks hundreds of times.
    proposed_id = tuple(sorted(proposed))
    existing_crossings = graph.graph.setdefault(
        '_existing_link_crossings', {})
    if proposed_id not in existing_crossings:
        existing_crossings[proposed_id] = any(
            geometry.links_cross(portals_gno, proposed, link)
            for link in graph.edges
            if is_existing_link(graph, link))
    if existing_crossings[proposed_id]:
        return True

    # Planned links are dynamic and are therefore checked against the live
    # graph. Existing links were already handled by the fixed-set cache.
    return any(
        geometry.links_cross(portals_gno, proposed, link)
        for link in graph.edges
        if not is_existing_link(graph, link))


def _add_planned_edge(graph, origin, destination, order, reversible):
    graph.add_edge(
        origin, destination, order=order, reversible=reversible,
        fields=[], depends=[], existing=False)
    graph.link_order.append((origin, destination))


def add_link(graph, portal1, portal2, reversible=False):
    """
    Add a link to the graph from portal1 to portal2, if possible.
    Otherwise, try things in this order:
    - Adding link from portal2 to portal1
    - Reducing number of links originating from portal1
    - Reducing number of links originating from portal2
    If all fail, return DeadendError

    Inputs:
      graph :: nextworkx graph object
        The graph for this plan
      portal1 :: integer
        The index of portal portal1
      portal2 :: integer
        The index of portal portal2
      reversible :: boolean
        If True, this link can be reversed.

    Returns: Nothing
    """
    consume_search_work(graph)
    #
    # Check that edge doesn't already exist
    #
    if (graph.has_edge(portal1, portal2) or
            graph.has_edge(portal2, portal1)):
        return
    if link_crosses_graph(graph, portal1, portal2):
        raise DeadendError(
            "A planned Link would cross an existing or planned Link.")
    #
    # Check that we haven't already reached the outgoing link limit
    #
    num_links = len(graph.link_order)
    if (can_add_outbound(graph, portal1) and
            can_originate_link(graph, portal1, portal2)):
        #
        # Add the link from portal1 to portal2
        #
        _add_planned_edge(
            graph, portal1, portal2, num_links, reversible)
        return
    #
    # If link is reversible and portal2 hasn't reached outgoing link
    # limit, add link from portal2 to portal1
    #
    if (reversible and can_add_outbound(graph, portal2) and
            can_originate_link(graph, portal2, portal1)):
        _add_planned_edge(
            graph, portal2, portal1, num_links, reversible)
        return
    #
    # Try reducing number of links from portal1, then add link
    # from portal1 to portal2
    #
    try:
        is_reversible, p1other = \
            zip(*[((graph.edges[portal1, link[1]]['reversible'] and
                    can_add_outbound(graph, link[1]) and
                    can_originate_link(graph, link[1], portal1)), link[1])
                  for link in graph.edges(portal1)])
    except ValueError:
        # none are reversible
        is_reversible = []
    if (np.sum(is_reversible) > 0 and
            can_originate_link(graph, portal1, portal2)):
        #
        # Reverse one from portal1
        #
        p1other = p1other[np.where(is_reversible)[0][0]]
        graph.add_edge(p1other, portal1, **graph.edges[portal1, p1other])
        graph.remove_edge(portal1, p1other)
        old_order_idx = graph.link_order.index((portal1, p1other))
        graph.link_order[old_order_idx] = (p1other, portal1)
        #
        # Add link from portal1 to portal2
        #
        _add_planned_edge(
            graph, portal1, portal2, num_links, reversible)
        return
    #
    # If reversible, try reducing number of links from portal2,
    # then add link from portal2 to portal1
    #
    try:
        is_reversible, p2other = \
            zip(*[((graph.edges[portal2, link[1]]['reversible'] and
                    can_add_outbound(graph, link[1]) and
                    can_originate_link(graph, link[1], portal2)), link[1])
                  for link in graph.edges(portal2)])
    except ValueError:
        # none are reversible
        is_reversible = []
    if (reversible and np.sum(is_reversible) > 0 and
            can_originate_link(graph, portal2, portal1)):
        #
        # Reverse one from portal2
        #
        p2other = p2other[np.where(is_reversible)[0][0]]
        graph.add_edge(p2other, portal2, **graph.edges[portal2, p2other])
        graph.remove_edge(portal2, p2other)
        old_order_idx = graph.link_order.index((portal2, p2other))
        graph.link_order[old_order_idx] = (p2other, portal2)
        #
        # Add new one
        #
        _add_planned_edge(
            graph, portal2, portal1, num_links, reversible)
        return
    #
    # No options
    #
    raise DeadendError("All portals have maximum outgoing links.")


class Field:
    """
    A container for fields.
    """

    def __init__(self, vertices, exterior=False):
        """
        Initialize a new Field object.

        Inputs:
          vertices :: 3-length array of integers
            The indices of the portals at the vertices of this field.
            vertices[0] is the "anchor" or "nose" portal.
          exterior :: boolean
            If True, this is an exterior field or can be treated as
            one.

        Returns: Nothing
        """
        self.vertices = list(vertices)
        self.exterior = exterior
        # storage for the fields contained within this one
        self.children = []
        # storage for the portals contained within this one
        self.contents = []
        # storage for the interior portal used to split this field
        # into children
        self.splitter = None

    def get_contents(self, portals_gno, cache=None):
        """
        Find portals within this field, and update self.contents

        Inputs:
          portals_gno :: (N,2) array of scalars
            The gnomonic projection of N portals

        Returns: Nothing
        """
        cache_key = tuple(sorted(int(vertex) for vertex in self.vertices))
        if cache is not None and cache_key in cache:
            self.contents = list(cache[cache_key])
            return

        # Get coordinates of vertices and area of field.
        v_gno = portals_gno[self.vertices]
        area = 0.5*(-v_gno[1, 1]*v_gno[2, 0] +
                    v_gno[0, 1]*(-v_gno[1, 0] + v_gno[2, 0]) +
                    v_gno[0, 0]*(v_gno[1, 1] - v_gno[2, 1]) +
                    v_gno[1, 0]*v_gno[2, 1])
        #
        # Determine sign of area and other useful quantities for
        # barycentric coordinates
        #
        sign = 1
        if area < 0:
            sign = -1
        s_parts = [v_gno[0, 1]*v_gno[2, 0] - v_gno[0, 0]*v_gno[2, 1],
                   v_gno[2, 1] - v_gno[0, 1],
                   v_gno[0, 0] - v_gno[2, 0]]
        t_parts = [v_gno[0, 0]*v_gno[1, 1] - v_gno[0, 1]*v_gno[1, 0],
                   v_gno[0, 1] - v_gno[1, 1],
                   v_gno[1, 0] - v_gno[0, 0]]
        # Evaluate every Portal in one NumPy operation. This method is called
        # very frequently during randomized backtracking, so avoiding a
        # Python loop materially reduces large-plan runtime.
        sbary = sign*(s_parts[0] + s_parts[1]*portals_gno[:, 0] +
                      s_parts[2]*portals_gno[:, 1])
        tbary = sign*(t_parts[0] + t_parts[1]*portals_gno[:, 0] +
                      t_parts[2]*portals_gno[:, 1])
        inside = ((sbary > 0) & (tbary > 0) &
                  (sbary + tbary < 2.*area*sign))
        inside[self.vertices] = False
        self.contents = np.flatnonzero(inside).tolist()
        if cache is not None:
            cache[cache_key] = tuple(self.contents)

    def split(self, splitter=None):
        """
        Split this field on an interior portal, and update self.splitter
        and self.children. Choose randomly when no splitter is supplied.

        Inputs:
          splitter :: integer or None
            Interior portal to use. If None, choose one randomly.

        Returns: Nothing
        """
        #
        # Skip if there are no interior portals
        #
        if not self.contents:
            return
        if splitter is not None and splitter not in self.contents:
            raise ValueError("Splitter is not inside this field.")
        self.splitter = (np.random.choice(self.contents)
                         if splitter is None else splitter)
        #
        # Generate children
        #
        # First is the field opposite to our anchor portal, so we can
        # treat it as an exterior field (it is the "tail").
        fld0 = Field([self.splitter, self.vertices[1], self.vertices[2]],
                     exterior=True)
        fld1 = Field([self.vertices[0], self.vertices[1], self.splitter],
                     exterior=False)
        fld2 = Field([self.vertices[0], self.vertices[2], self.splitter],
                     exterior=False)
        self.children = [fld0, fld1, fld2]

    def choose_visible_splitter(self, graph):
        """Choose an interior Portal whose three spokes do not cross links.

        Existing-link-heavy inputs are pathological for a blind random
        splitter: most choices can be discovered invalid only after a large
        subtree has been built. Filter them before recursion and prefer a
        Portal which reuses the most existing spokes.
        """
        candidates = []
        for splitter in self.contents:
            consume_search_work(graph)
            compatible = True
            existing_spokes = 0
            for vertex in self.vertices:
                if (graph.has_edge(splitter, vertex) or
                        graph.has_edge(vertex, splitter)):
                    existing_spokes += 1
                    continue
                if link_crosses_graph(graph, splitter, vertex):
                    compatible = False
                    break
            if compatible:
                candidates.append((existing_spokes, splitter))

        if not candidates:
            raise DeadendError(
                "No interior Portal can split this field without crossing "
                "an existing or planned Link.")
        best_reuse = max(item[0] for item in candidates)
        best = [splitter for reuse, splitter in candidates
                if reuse == best_reuse]
        return int(np.random.choice(best))

    def build_links(self, graph, portals_gno):
        """
        Build all links within this field, except for the final
        links ("jet" links).

        Inputs:
          graph :: nextworkx graph object
            The graph for this plan
          portals_gno :: (N,2) array of scalars
            The gnomonic projection of N portals

        Returns: Nothing

        Raises:
          DeadendError :: Unable to build fields
        """
        #
        # Check that this field hasn't already been completed by
        # neighbors
        #
        anchor_links = []
        for target in self.vertices[1:]:
            if graph.has_edge(self.vertices[0], target):
                anchor_links.append((self.vertices[0], target))
            elif graph.has_edge(target, self.vertices[0]):
                anchor_links.append((target, self.vertices[0]))
        if (len(anchor_links) == 2 and
                not all(is_existing_link(graph, link)
                        for link in anchor_links)):
            raise DeadendError("Final vertex completed by neighbor(s)")
        #
        # Find portals within this field, and split into children
        #
        if not self.contents:
            self.get_contents(
                portals_gno,
                graph.graph.setdefault('_field_contents_cache', {}))
        if self.splitter is None:
            if self.contents:
                self.split(self.choose_visible_splitter(graph))
            else:
                self.split()
        #
        # If no children, add reversible edge
        #
        if not self.children:
            add_link(graph, self.vertices[2], self.vertices[1],
                     reversible=True)
        #
        # Otherwise, recursively build children
        #
        else:
            # child 0 is opposite to our anchor portal, so we can
            # build that graph entirely
            self.children[0].build_links(graph, portals_gno)
            self.children[0].build_final_links(graph, portals_gno)
            # other children
            self.children[1].build_links(graph, portals_gno)
            self.children[2].build_links(graph, portals_gno)

    def build_final_links(self, graph, portals_gno):
        """
        Build final links for this field ("jet" links).

        Inputs:
          graph :: nextworkx graph object
            The graph for this plan
          portals_gno :: (N,2) array of scalars
            The gnomonic projection of N portals

        Returns: Nothing

        Raises:
          DeadendError :: Unable to build fields
        """
        #
        # Add jet links for this field, which can be reversible if
        # it is exterior.
        #
        if self.exterior:
            add_link(graph, self.vertices[1], self.vertices[0],
                     reversible=True)
            add_link(graph, self.vertices[2], self.vertices[0],
                     reversible=True)
        else:
            add_link(graph, self.vertices[0], self.vertices[1],
                     reversible=False)
            add_link(graph, self.vertices[0], self.vertices[2],
                     reversible=False)
        #
        # Build jet links for children
        #
        if self.children:
            self.children[1].build_final_links(graph, portals_gno)
            self.children[2].build_final_links(graph, portals_gno)

    def assign_fields_to_links(self, graph, portals_dists=None):
        """
        For each link in this field and its children, assign the list
        of fields that the link completes. Also assign dependencies
        to the links.

        Inputs:
          graph :: networkx.DiGraph object
            The graph for this plan
          portals_dists :: (N,N) array of scalars or None
            Portal distances in meters. When supplied, outbound links
            shorter than the link-under-field limit do not need to precede
            the containing field. None retains the legacy conservative
            dependency behavior.

        Returns: Nothing
        """
        #
        # Get all three links for this field
        #
        links = [link for link in itertools.permutations(self.vertices, 2)
                 if graph.has_edge(link[0], link[1])]
        if len(links) != 3:
            raise ValueError("Field does not have three edges!")
        planned_links = [link for link in links
                         if not is_existing_link(graph, link)]
        #
        # Determine which new link is last and completes this field. If all
        # three links already exist, the field is active before the operation
        # and contributes neither a new action nor AP.
        #
        lastlink = None
        if planned_links:
            link_orders = [graph.edges[link]['order']
                           for link in planned_links]
            lastlink = planned_links[np.argmax(link_orders)]
            graph.edges[lastlink]['fields'].append(self.vertices)
        #
        # If not exterior, the last link depends on the other two.
        # Childless, exterior fields can be built in any order.
        #
        if lastlink is not None and not self.exterior:
            dependencies = [link for link in planned_links
                            if link != lastlink]
            graph.edges[lastlink]['depends'].extend(dependencies)
        #
        # Otherwise, if the field has children, only the link
        # opposite to the anchor portal is a dependency
        #
        elif lastlink is not None and self.children:
            #
            # Determine which link is opposite. It is the one not
            # containing the anchor portal
            #
            opplink = [link for link in planned_links
                       if self.vertices[0] not in link]
            if opplink:
                graph.edges[lastlink]['depends'].append(opplink[0])
        #
        # Assign fields to childrens' links
        #
        for child in self.children:
            child.assign_fields_to_links(graph, portals_dists)
        #
        # All links starting from within this field have to be
        # completed first
        #
        if lastlink is None:
            return
        if portals_dists is None:
            graph.edges[lastlink]['depends'].extend(self.contents)
        else:
            # A Portal under a Control Field may now originate links shorter
            # than 2,000 m. Retain a per-link prerequisite only for outbound
            # links that are too long to use that rule. This is deliberately
            # directional: an inbound link does not originate at the Portal
            # contained by this field.
            long_outbound_links = []
            for portal in self.contents:
                for target in graph.successors(portal):
                    if is_existing_link(graph, (portal, target)):
                        continue
                    if not link_allowed_under_field(
                            portals_dists[portal, target]):
                        long_outbound_links.append((portal, target))
            graph.edges[lastlink]['depends'].extend(long_outbound_links)
