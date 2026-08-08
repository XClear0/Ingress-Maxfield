#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ingress Maxfield - router.py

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
import functools
import numpy as np
from ortools.constraint_solver import pywrapcp
from ortools.constraint_solver import routing_enums_pb2

from .linkstate import (existing_links, is_existing_link,
                        ordered_planned_links)
from .rules import link_allowed_under_field

# walking speed (m/s)
_WALKSPEED = 1

# Seconds required to communicated completed links. This can be
# completed while walking, but subsequent, dependent links can't be
# started until this is finished.
_COMMTIME = 30

# Seconds required to create a link
_LINKTIME = 30

def time_callback(origins_dists, count_cut_origins):
    """
    Creates a callback to get total time between two portals. The
    total time between nodes A and B is action(A) + travel(A, B).
    Ideally this would be a class function, but that doesn't work
    with functools.partial for some reason...

    Inputs:
      origins_dists :: (M, M) array of integers
        The distance (meters) between each unique origin portal.
        Includes dummy depot portal at node 0.
      count_cut_origins :: N-length list of integers
        The number of times this portal is used as an origin
        consequtively. Does not include dummy depot portal.

    Returns: time_evaluator
      time_evaluator :: reference to function time_evaluator()
    """

    def action_time(node):
        """
        Gets the action time at specified portal. The action time
        depends on the number of outgoing links.

        Inputs:
          node :: integer
            The portal under consideration.

        Returns:
          time :: integer
            The time (seconds) spent linking and communicating at this
            node
        """
        if node == 0:
            # skip dummy depot
            return 0
        # N.B. node i corresponds to index i-1 in
        # count_cut_origins, since count_cut_origins has no depot
        return count_cut_origins[node-1]*_LINKTIME

    def travel_time(from_node, to_node):
        """
        Determine the walking time between two portals.

        Inputs:
          from_index :: integer
            The first portal
          to_index :: integer
            The second portal

        Returns: time
          time :: integer
            The walking time between the two portals (seconds)
            """
        return int(round(float(origins_dists[from_node][to_node]) /
                         _WALKSPEED))

    #
    # Pre-compute total time.
    #
    _total_time = {}
    for from_node in range(len(origins_dists)):
        _total_time[from_node] = {}
        for to_node in range(len(origins_dists)):
            _total_time[from_node][to_node] = \
                (action_time(from_node) +
                 travel_time(from_node, to_node))

    def time_evaluator(manager, from_index, to_index):
        """
        The callback, which returns the total time (action + travel)
        between two nodes.

        Inputs:
          from_index :: integer
            The first portal
          to_index :: integer
            The second portal

        Returns: time
          time :: integer
            The total time (seconds)
        """
        # Recent OR-Tools releases pass int-like wrapper objects here.
        # Cast explicitly so this callback works with old and new releases.
        from_node = manager.IndexToNode(int(from_index))
        to_node = manager.IndexToNode(int(to_index))
        return int(_total_time[from_node][to_node])

    return time_evaluator

class Router:
    """
    The Router object uses a vehicle routing algorithm to determine
    the near-optimal agent assignments.
    """
    def __init__(self, graph, portals_dists, num_agents=1,
                 max_route_solutions=100, max_route_runtime=60):
        """
        Initialize a new Router object.

        Inputs:
          graph :: networkx.DiGraph object
            The graph for which we are generating link assignments
          portals_dists :: (N,N) array of scalars
            The spherical distance between each of the N portals
          num_agents :: integer
            The number of agents in this fielding operation
          max_route_solutions :: integer
            The maximum number of agent routing solutions to generate
            before choosing the best. Once max_route_solutions or
            max_route_runtime is reached, the best routing plan is
            selected.
          max_route_runtime :: integer
            The maximum runtime of the agent routing algorithm
            (seconds). Once max_route_solutions or max_route_runtime
            is reached, the best routing plan is selected.

        Returns: router
          router :: router.Router object
            A new Router object
        """
        self.graph = graph
        self.portals_dists = portals_dists
        self.num_agents = num_agents
        self.max_route_solutions = max_route_solutions
        self.max_route_runtime = max_route_runtime
        #
        # Get links and origins in order
        #
        self.ordered_links = ordered_planned_links(self.graph)
        self.ordered_origins = \
            [link[0] for link in self.ordered_links]

        # Fast lookup used when expanding the complete dependency graph.
        self.link_indices = {
            link: i for i, link in enumerate(self.ordered_links)
        }
        self.used_safe_fallback = False
        self.validation_error = None

    def prerequisite_links(self, link):
        """
        Expand all dependencies for a link into individual prerequisite
        links. A tuple dependency names one link. A portal dependency means
        that every link originating at that portal must be complete.
        """
        prerequisites = []
        for dependency in self.graph.edges[link]['depends']:
            if isinstance(dependency, tuple):
                if dependency not in self.link_indices:
                    raise ValueError(
                        "Unknown link dependency {0} for {1}".
                        format(dependency, link))
                prerequisites.append(dependency)
            else:
                prerequisites.extend([
                    candidate for candidate in self.ordered_links
                    if candidate[0] == dependency
                ])

        # Preserve the original order while removing duplicates.
        return list(dict.fromkeys(prerequisites))

    def planned_field_states(self):
        """Return planned fields with their interiors and three edges."""
        if not hasattr(self.graph, 'firstgen_fields'):
            return []

        states = []
        fields = (list(getattr(self.graph, 'preexisting_fields', [])) +
                  list(self.graph.firstgen_fields))
        seen = set()
        while fields:
            field = fields.pop()
            fields.extend(field.children)
            vertices = tuple(field.vertices)
            identity = frozenset(vertices)
            if identity in seen:
                continue
            seen.add(identity)
            edges = frozenset([
                frozenset((vertices[0], vertices[1])),
                frozenset((vertices[0], vertices[2])),
                frozenset((vertices[1], vertices[2])),
            ])
            states.append({
                'vertices': vertices,
                'contents': frozenset(field.contents),
                'edges': edges,
            })
        return states

    def validate_links_under_fields(self, assignments):
        """Replay a schedule and enforce the current under-field rule.

        A field becomes active as soon as all three of its links have
        completed. A later link whose origin is strictly inside any active
        field must be shorter than 2,000 meters. Fields are never destroyed
        by a Maxfield plan, so the active set only grows during replay.
        """
        field_states = self.planned_field_states()
        if not field_states:
            return True

        completed_links = {
            frozenset(link) for link in existing_links(self.graph)}
        execution_order = sorted(
            enumerate(assignments),
            key=lambda item: (item[1]['depart'], item[1]['arrive'], item[0]))

        for _, assignment in execution_order:
            link = (assignment['location'], assignment['link'])
            origin = link[0]
            active_containing_fields = [
                state['vertices'] for state in field_states
                if (origin in state['contents'] and
                    state['edges'].issubset(completed_links))
            ]
            if (active_containing_fields and
                    not link_allowed_under_field(
                        self.portals_dists[link])):
                raise ValueError(
                    "Link {0} is {1} m and originates under active "
                    "field(s) {2}; links under fields must be shorter "
                    "than 2000 m".
                    format(link, self.portals_dists[link],
                           active_containing_fields))
            completed_links.add(frozenset(link))

        return True

    def validate_assignments(self, assignments):
        """
        Validate a proposed route before it is returned to the caller.

        The routing solver is only an optimizer; the operation still needs
        to satisfy every link dependency and retain the field-generation
        invariant that one link completes no more than two fields.
        """
        if len(assignments) != len(self.ordered_links):
            raise ValueError(
                "Route has {0} assignments for {1} links".
                format(len(assignments), len(self.ordered_links)))

        assignments_by_link = {}
        assignment_order = {}
        for order, assignment in enumerate(assignments):
            link = (assignment['location'], assignment['link'])
            if link in assignments_by_link:
                raise ValueError("Link assigned more than once: {0}".
                                 format(link))
            assignments_by_link[link] = assignment
            assignment_order[link] = order

        missing = [link for link in self.ordered_links
                   if link not in assignments_by_link]
        if missing:
            raise ValueError("Route is missing links: {0}".format(missing))

        # Check the complete dependency graph, not just dependencies between
        # adjacent groups of links.
        for link in self.ordered_links:
            assignment = assignments_by_link[link]
            for prerequisite in self.prerequisite_links(link):
                prerequisite_assignment = assignments_by_link[prerequisite]
                required_start = prerequisite_assignment['depart']
                if (prerequisite_assignment['agent'] !=
                        assignment['agent']):
                    required_start += _COMMTIME
                if assignment['arrive'] < required_start:
                    raise ValueError(
                        "Link {0} starts at {1} before prerequisite {2} "
                        "is ready at {3}".
                        format(link, assignment['arrive'], prerequisite,
                               required_start))

        # Dependencies are intentionally relaxed for short links that may be
        # thrown under an active field. Replay the actual timing so a route
        # can never use that relaxation for a link at or above 2,000 m.
        self.validate_links_under_fields(assignments)

        # Determine which link would complete every planned field under the
        # proposed global assignment order. Ingress can create at most one
        # field on either side of a link, so more than two is not a valid
        # Maxfield execution order.
        if hasattr(self.graph, 'firstgen_fields'):
            completed_fields = {link: 0 for link in self.ordered_links}
            fields = list(self.graph.firstgen_fields)
            num_fields = 0
            while fields:
                field = fields.pop()
                fields.extend(field.children)
                vertices = field.vertices
                field_links = []
                for portal1, portal2 in ((vertices[0], vertices[1]),
                                         (vertices[0], vertices[2]),
                                         (vertices[1], vertices[2])):
                    if self.graph.has_edge(portal1, portal2):
                        field_links.append((portal1, portal2))
                    elif self.graph.has_edge(portal2, portal1):
                        field_links.append((portal2, portal1))
                    else:
                        raise ValueError(
                            "Planned field {0} is missing an edge".
                            format(vertices))
                new_field_links = [
                    link for link in field_links
                    if not is_existing_link(self.graph, link)]
                if not new_field_links:
                    continue
                last_link = max(new_field_links,
                                key=lambda candidate:
                                assignment_order[candidate])
                completed_fields[last_link] += 1
                num_fields += 1

            too_many = [(link, count)
                        for link, count in completed_fields.items()
                        if count > 2]
            if too_many:
                raise ValueError(
                    "Route makes links complete more than two fields: {0}".
                    format(too_many))
            if (hasattr(self.graph, 'num_fields') and
                    num_fields != self.graph.num_fields):
                raise ValueError(
                    "Route contains {0} planned fields, expected {1}".
                    format(num_fields, self.graph.num_fields))

        return True

    def safe_route_agents(self):
        """
        Build a conservative multi-agent route in the original link order.

        This is used only if the optimized route fails validation. Link
        actions are serialized, but idle agents can travel and pre-position
        while another agent is linking.
        """
        agent_locations = [None] * self.num_agents
        agent_available = [0] * self.num_agents
        assignments = []
        assignments_by_link = {}
        previous_depart = 0

        for link in self.ordered_links:
            origin = link[0]
            prerequisites = self.prerequisite_links(link)
            if any(prerequisite not in assignments_by_link
                   for prerequisite in prerequisites):
                raise ValueError(
                    "Original link order does not satisfy dependencies for "
                    "{0}".format(link))

            choices = []
            for agent in range(self.num_agents):
                ready = agent_available[agent]
                travel = 0
                if agent_locations[agent] is not None:
                    travel = int(round(float(self.portals_dists[
                        agent_locations[agent], origin]) / _WALKSPEED))
                    ready += travel

                # Preserve the exact field-building order.
                ready = max(ready, previous_depart)
                for prerequisite in prerequisites:
                    prerequisite_assignment = \
                        assignments_by_link[prerequisite]
                    prerequisite_ready = prerequisite_assignment['depart']
                    if prerequisite_assignment['agent'] != agent:
                        prerequisite_ready += _COMMTIME
                    ready = max(ready, prerequisite_ready)
                choices.append((ready, travel, agent))

            arrive, _, agent = min(choices)
            assignment = {
                'agent': agent,
                'location': origin,
                'arrive': arrive,
                'link': link[1],
                'depart': arrive + _LINKTIME,
            }
            assignments.append(assignment)
            assignments_by_link[link] = assignment
            agent_locations[agent] = origin
            agent_available[agent] = assignment['depart']
            previous_depart = assignment['depart']

        self.validate_assignments(assignments)
        return assignments

    def route_agents(self):
        """
        Using vehicle routing algorithm to determine near-optimal
        agent assignments by minimizing the total build time.

        Inputs: Nothing

        Returns: assignments
          assignments :: list of dicts
            Each element is one assignment with keys
              'agent' : the agent number
              'location' : where they are
              'arrive' : when they arrived
              'link' : the portal to which they throw a link
              'depart' : when they leave
        """
        if not self.ordered_links:
            assignments = []
            self.validate_assignments(assignments)
            return assignments
        #
        # If num_agents is 1, then we have a trivial problem because
        # the order is already set
        #
        if self.num_agents == 1:
            assignments = []
            for i in range(len(self.ordered_links)):
                if i == 0:
                    arrive = 0
                else:
                    arrive = (depart +
                              self.portals_dists[
                                  self.ordered_links[i-1][0],
                                  self.ordered_links[i][0]
                              ]//_WALKSPEED)
                depart = arrive + _LINKTIME
                location = self.ordered_links[i][0]
                link = self.ordered_links[i][1]
                assignments.append(
                    {'agent':0, 'location':location, 'arrive':arrive,
                     'link':link, 'depart':depart})
            self.validate_assignments(assignments)
            return assignments
        #
        # If the same origin appears multiple times sequentially, we
        # can remove the extras since the agent doesn't need to move.
        # Get that origin portal as well as the count of sequential
        # occurances
        #
        ordered_cut_origins, count_cut_origins = \
            zip(*[(x, len(list(y))) for x, y in
                  itertools.groupby(self.ordered_origins)])
        #
        # Create origins_dists matrix, which has the distances between
        # each origin portal in the correct order.
        #
        origins_dists = np.array([[self.portals_dists[o1][o2]
                                   for o1 in ordered_cut_origins]
                                  for o2 in ordered_cut_origins])
        #
        # Optimize the agent routes. This is a vehicle routing
        # problem, with the constraint that each portal must be
        # visited in order.
        #
        # Since our agents can start and end at any portal, we add a
        # "dummy node" to the first row and column of origins_dists
        # that has a distance 0 to every other portal. Too, we cast
        # the distances between portals to an integer, which shouldn't
        # cause any problems since most (all?) portals are separated
        # by at least 1 meter.
        #
        origins_dists = np.hstack(
            (np.zeros((origins_dists.shape[0], 1)), origins_dists))
        origins_dists = np.vstack(
            (np.zeros(origins_dists.shape[1]), origins_dists))
        origins_dists = np.array(origins_dists, dtype=int)
        #
        # Create the routing index manager
        # Set starting and ending locations to index 0 for the dummy
        # depot
        #
        manager = pywrapcp.RoutingIndexManager(
            len(origins_dists), self.num_agents, 0)
        #
        # Create the routing model
        #
        routing = pywrapcp.RoutingModel(manager)
        #
        # Set the time callback
        #
        time_callback_index = routing.RegisterTransitCallback(
            functools.partial(
                time_callback(origins_dists, count_cut_origins),
                manager))
        #
        # Set the cost function to minimize total time
        #
        routing.SetArcCostEvaluatorOfAllVehicles(time_callback_index)
        #
        # Add the total time as a dimension
        # 1000000 = can wait at each portal for a long time,
        # 1000000 = can take a long time to complete
        # False = do not start each agent at 0 time.
        #
        routing.AddDimension(time_callback_index, 1000000, 1000000,
                             False, 'time')
        time_dimension = routing.GetDimensionOrDie('time')
        time_dimension.SetGlobalSpanCostCoefficient(100)
        #
        # Preserve the generated groups as a non-decreasing topological
        # order. Independent groups may still run at the same time.
        for node in range(1, len(origins_dists)-1):
            this_index = manager.NodeToIndex(node)
            next_index = manager.NodeToIndex(node+1)
            routing.solver().Add(
                time_dimension.CumulVar(next_index) >=
                time_dimension.CumulVar(this_index))

        # Map every individual link to its consecutive-origin group.
        group_for_link = []
        for group, size in enumerate(count_cut_origins):
            group_for_link.extend([group] * size)

        # Add the complete dependency DAG. The previous implementation only
        # inspected adjacent groups, which allowed a link to start before a
        # non-adjacent prerequisite had completed.
        constrained_groups = set()
        for link_index, link in enumerate(self.ordered_links):
            dependent_group = group_for_link[link_index]
            for prerequisite in self.prerequisite_links(link):
                prerequisite_index = self.link_indices[prerequisite]
                prerequisite_group = group_for_link[prerequisite_index]
                if prerequisite_group == dependent_group:
                    if prerequisite_index >= link_index:
                        raise ValueError(
                            "Invalid dependency order within origin group: "
                            "{0} depends on {1}".
                            format(link, prerequisite))
                    continue

                group_dependency = (prerequisite_group, dependent_group)
                if group_dependency in constrained_groups:
                    continue
                constrained_groups.add(group_dependency)

                prerequisite_node = manager.NodeToIndex(
                    prerequisite_group + 1)
                dependent_node = manager.NodeToIndex(dependent_group + 1)
                prerequisite_duration = (
                    count_cut_origins[prerequisite_group] * _LINKTIME)
                routing.solver().Add(
                    time_dimension.CumulVar(dependent_node) >=
                    (time_dimension.CumulVar(prerequisite_node) +
                     prerequisite_duration + _COMMTIME))
        #
        # Start immediately, and we're trying to minimize total time.
        #
        for i in range(self.num_agents):
            time_dimension.CumulVar(routing.Start(i)).SetRange(0, 0)
            routing.AddVariableMinimizedByFinalizer(
                time_dimension.CumulVar(routing.End(i)))
        #
        # Set search parameters, then close the model
        #
        search_parameters = pywrapcp.DefaultRoutingSearchParameters()
        search_parameters.first_solution_strategy = \
            routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        search_parameters.local_search_metaheuristic = \
            routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        search_parameters.solution_limit = self.max_route_solutions
        search_parameters.time_limit.seconds = self.max_route_runtime
        #search_parameters.log_search = True
        routing.CloseModelWithParameters(search_parameters)
        #
        # A naive initial solution is that agents alternate portals
        #
        naive_route = [
            list(range(1, len(origins_dists)))[i::self.num_agents]
            for i in range(self.num_agents)]
        naive_solution = \
            routing.ReadAssignmentFromRoutes(naive_route, True)
        #
        # Solve with initial solution
        #
        solution = routing.SolveFromAssignmentWithParameters(
            naive_solution, search_parameters)
        if not solution:
            raise ValueError("No valid assignments found")
        #
        # Package results
        #
        assignments = []
        for agent in range(self.num_agents):
            #
            # Loop over all assignments, except first (dummy depot)
            #
            index = routing.Start(agent)
            index = solution.Value(routing.NextVar(index))
            while not routing.IsEnd(index):
                node = manager.IndexToNode(index)
                #
                # Get time agent arrives at this node
                #
                arrive = solution.Min(time_dimension.CumulVar(index))
                #
                # Node is index in origins_dists, which corresponds
                # to index-1 in ordered_cut_origins since
                # ordered_cut_origins doesn't have depot. This is
                # related to the index in ordered_links via
                #
                linki = int(np.sum(count_cut_origins[:node-1]))
                #
                # Loop over all links starting now at this origin
                #
                for i in range(linki, linki+count_cut_origins[node-1]):
                    #
                    # add link time. Final link at this origin
                    # includes communication time
                    #
                    location = self.ordered_links[i][0]
                    link = self.ordered_links[i][1]
                    depart = arrive + _LINKTIME
                    assignments.append({
                        'agent':agent, 'location':location,
                        'arrive':arrive, 'link':link,
                        'depart':depart})
                    arrive = depart
                #
                # Get next index and move on
                #
                index = solution.Value(routing.NextVar(index))
        #
        # Sort assignments by arrival time, with deterministic tie breaking.
        #
        assignments = sorted(
            assignments,
            key=lambda assignment: (assignment['arrive'],
                                    assignment['depart'],
                                    assignment['agent']))

        try:
            self.validate_assignments(assignments)
        except ValueError as error:
            # Never return a fast-looking route that changes the intended
            # fields or violates a prerequisite. Fall back to a conservative
            # route that preserves the generator's original valid order.
            self.used_safe_fallback = True
            self.validation_error = str(error)
            return self.safe_route_agents()
        return assignments
