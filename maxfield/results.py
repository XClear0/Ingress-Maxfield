#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ingress Maxfield - results.py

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
August 2020 - A complete re-write of original Ingress Maxfield.
"""

import os
import csv
import json

from .linkstate import (ordered_planned_links, planned_in_degree,
                        preferred_key_count)


class Results:
    """Write validated operation instructions and IITC drawing data."""

    def __init__(self, plan, outdir='', res_colors=False,
                 output_csv=False, verbose=False):
        self.plan = plan
        self.outdir = outdir or '.'
        self.output_csv = output_csv
        self.verbose = verbose
        self.color = '#0000ff' if res_colors else '#008000'
        self.ordered_links = ordered_planned_links(plan.graph)
        self.ordered_origins = [link[0] for link in self.ordered_links]
        self.ordered_destinations = [link[1] for link in self.ordered_links]
        os.makedirs(self.outdir, exist_ok=True)

    def key_prep(self):
        """
        Save key preparation file to: outdir/key_preparation.txt

        Inputs: Nothing

        Returns: Nothing
        """
        if self.verbose:
            print("Generating key preparation file.")
        fname = os.path.join(self.outdir, 'key_preparation.txt')
        if self.output_csv:
            fname_csv = os.path.join(self.outdir, 'key_preparation.csv')
            fout_csv = open(fname_csv, 'w', encoding='utf-8', newline='')
            writer = csv.writer(fout_csv)
        with open(fname, 'w', encoding='utf-8') as fout:
            fout.write('Key Preparation: sorted by portal number\n\n')
            preferred = self.plan.graph.graph.get('prefer_key_portal')
            if preferred is not None:
                fout.write('Preferred key Portal #{0}: {1} keys used\n\n'.
                           format(preferred, preferred_key_count(self.plan.graph)))
            fout.write('Needed = total keys required\n')
            fout.write('Have = keys in inventory\n')
            fout.write('Remaining = keys necessary to farm\n')
            fout.write('# = zero-based portal number\n')
            fout.write('Name = portal name in portal file\n\n')
            fout.write('Needed ; Have ; Remaining ;   # ; Name\n')
            if self.output_csv:
                writer.writerow(['KeysNeeded', 'KeysHave', 'KeysRemaining',
                                 'PortalNum', 'PortalName'])
            #for i in self.name_order:
            for i in range(len(self.plan.portals)):
                needed = planned_in_degree(self.plan.graph, i)
                have = self.plan.portals[i]['keys']
                remaining = max(0, needed-have)
                #fout.write(
                #    '{0:>6d} ; {1:>4d} ; {2:>9d} ; {3:>3d} : {4}\n'.
                #    format(needed, have, remaining, self.pos_order[i],
                #           self.plan.portals[i]['name']))
                fout.write(
                    '{0:>6d} ; {1:>4d} ; {2:>9d} ; {3:>3d} : {4}\n'.
                    format(needed, have, remaining, i,
                           self.plan.portals[i]['name']))
                if self.output_csv:
                    writer.writerow([needed, have, remaining, i,
                                     self.plan.portals[i]['name']])
        if self.verbose:
            print("File saved to: {0}".format(fname))
            if self.output_csv:
                print("CSV File saved to: {0}".format(fname_csv))
        if self.output_csv:
            fout_csv.close()

    def ownership_prep(self):
        """
        Save ownership preparation file to:
        outdir/ownership_preparation.txt

        Inputs: Nothing

        Returns: Nothing
        """
        if self.verbose:
            print("Generating ownership preparation file.")
        fname = os.path.join(self.outdir, 'ownership_preparation.txt')
        with open(fname, 'w', encoding='utf-8') as fout:
            fout.write('Ownership Preparation: '
                       'sorted by portal number\n\n')
            fout.write('# = zero-based portal number\n')
            fout.write('Name = portal name in portal file\n\n')
            fout.write("These portals' first links are incoming. "
                       "They should be at full resonators before "
                       "linking.\n\n")
            fout.write('  # ; Name\n')
            #for i in self.name_order:
            for i in range(len(self.plan.portals)):
                if ((i in self.ordered_destinations and
                     i in self.ordered_origins and
                     (self.ordered_destinations.index(i) <
                      self.ordered_origins.index(i))) or
                        (i in self.ordered_destinations and
                         i not in self.ordered_origins)):
                    #fout.write("{0:>3d} ; {1}\n".
                    #           format(self.pos_order[i],
                    #                  self.plan.portals[i]['name']))
                    fout.write("{0:>3d} ; {1}\n".
                               format(i,
                                      self.plan.portals[i]['name']))
            fout.write("\n")
            fout.write("These portals' first links are outgoing. "
                       "Their resonators can be applied when the "
                       "first agent arrives.\n\n")
            fout.write('  # ; Name\n')
            #for i in self.name_order:
            for i in range(len(self.plan.portals)):
                if ((i in self.ordered_destinations and
                     i in self.ordered_origins and
                     (self.ordered_origins.index(i) <
                      self.ordered_destinations.index(i))) or
                        (i in self.ordered_origins and
                         i not in self.ordered_destinations)):
                    #fout.write("{0:>3d} ; {1}\n".
                    #           format(self.pos_order[i],
                    #                  self.plan.portals[i]['name']))
                    fout.write("{0:>3d} ; {1}\n".
                               format(i,
                                      self.plan.portals[i]['name']))
        if self.verbose:
            print("File saved to: {0}".format(fname))

    def agent_key_prep(self):
        """
        Save agent key preparation file to:
        outdir/agent_key_preparation.txt

        Inputs: Nothing

        Returns: Nothing
        """
        if self.verbose:
            print("Generating agent key preparation file.")
        fname = os.path.join(self.outdir, 'agent_key_preparation.txt')
        if self.output_csv:
            fname_csv = os.path.join(self.outdir, 'agent_key_preparation.csv')
            fout_csv = open(fname_csv, 'w', encoding='utf-8', newline='')
            writer = csv.writer(fout_csv)
        with open(fname, 'w', encoding='utf-8') as fout:
            fout.write("Agent Key Preparation: sorted by portal number "
                       "\n\n")
            fout.write('Needed = keys this agent requires\n')
            fout.write('# = zero-based portal number\n')
            fout.write('Name = portal name in portal file\n\n')
            if self.output_csv:
                writer.writerow(['Agent', 'KeysNeeded', 'PortalNum', 'Portal Name'])
            for agent in range(self.plan.num_agents):
                fout.write('Keys for Agent {0}\n'.format(agent+1))
                fout.write('Needed ;   # ; Name\n')
                destinations = [ass['link'] for ass in
                                self.plan.assignments
                                if ass['agent'] == agent]
                #for i in self.name_order:
                for i in range(len(self.plan.portals)):
                    count = destinations.count(i)
                    if count > 0:
                        #fout.write(
                        #    "{0:>6d} ; {1:>3d} ; {2}\n".
                        #    format(count, self.pos_order[i],
                        #           self.plan.portals[i]['name']))
                        fout.write(
                            "{0:>6d} ; {1:>3d} ; {2}\n".
                            format(count, i,
                                   self.plan.portals[i]['name']))
                        if self.output_csv:
                            writer.writerow([agent + 1, count, i,
                                             self.plan.portals[i]['name']])
                fout.write('\n')
        if self.verbose:
            print("File saved to: {0}".format(fname))
            if self.output_csv:
                print("CSV File saved to: {0}".format(fname_csv))
        if self.output_csv:
            fout_csv.close()

    def agent_assignments(self):
        """
        Save agent assignments to:
        outdir/agent_assignments.txt
        outdir/agent_1_assignment.txt
        outdir/agent_2_assignment.txt
        etc.

        Inputs: Nothing

        Returns: Nothing
        """
        if self.verbose:
            print("Generating agent link assignments.")
        #
        # store each agent's link assignments
        #
        agent_assignments = [[] for _ in range(self.plan.num_agents)]
        #
        # Generate master assignment list
        #
        fname = os.path.join(self.outdir, 'agent_assignments.txt')
        if self.output_csv:
            fname_csv = os.path.join(self.outdir, 'agent_assignments.csv')
            fout_csv = open(fname_csv, 'w', encoding='utf-8', newline='')
            writer = csv.writer(fout_csv)
        with open(fname, 'w', encoding='utf-8') as fout:
            fout.write("Agent Linking Assignments: links should be made in this order\n\n")
            fout.write("Link = the current link number\n")
            fout.write("Agent = the person making this link\n")
            fout.write("# = zero-based portal number\n")
            fout.write("Link Origin/Destination = portal name in portal file\n\n")
            fout.write("Link ; Agent ;   # ; Link Origin\n")
            fout.write("                 # ; Link Destination\n\n")
            if self.output_csv:
                writer.writerow(['LinkNum', 'Agent', 'OriginNum', 'OriginName',
                                 'DestinationNum', 'DestinationName'])
            #
            # Group assignments by arrival time
            #
            arrivals = list(set([ass['arrive'] for ass in
                                 self.plan.assignments]))
            arrivals.sort()
            link = 1
            for arrival in arrivals:
                #
                # Get the assignments happening at this arrival time
                #
                my_ass = [ass for ass in self.plan.assignments
                          if ass['arrive'] == arrival]
                for ass in my_ass:
                    # origin = np.where(
                    #     self.pos_order == ass['location'])[0][0]
                    # dest = np.where(
                    #     self.pos_order == ass['link'])[0][0]
                    origin = ass['location']
                    dest = ass['link']
                    fout.write("{0:4} ; {1:5} ; {2:3} ; {3} \n".format(
                        link, ass['agent']+1, origin,
                        self.plan.portals[origin]['name']))
                    fout.write("             ; {0:3} : {1} \n\n".format(
                        dest, self.plan.portals[dest]['name']))
                    if self.output_csv:
                        writer.writerow([link, ass['agent']+1, origin,
                                         self.plan.portals[origin]['name'], dest,
                                         self.plan.portals[dest]['name']])
                    #
                    # Save to agent assignment
                    #
                    agent_assignments[ass['agent']].append(
                        [link, origin, self.plan.portals[origin]['name'],
                         dest, self.plan.portals[dest]['name']])
                    link += 1
        if self.verbose:
            print("File saved to {0}".format(fname))
            if self.output_csv:
                print("CSV File saved to {0}".format(fname_csv))
        if self.output_csv:
            fout_csv.close()
        #
        # Generate each agent's assignment
        #
        for i, asses in enumerate(agent_assignments):
            if self.verbose:
                print("Generating link assignment for agent {0}.".format(i+1))
            fname = os.path.join(self.outdir, 'agent_{0}_assignment.txt'.format(i+1))
            with open(fname, 'w', encoding='utf-8') as fout:
                fout.write("Agent {0} Linking Assignment: links should be made in this order\n\n".format(i+1))
                fout.write("Link = the current link number\n")
                fout.write("Agent = the person making this link\n")
                fout.write("# = zero-based portal number\n")
                fout.write("Link Origin/Destination = portal name in portal file\n\n")
                fout.write("Link ; Agent ;   # ; Link Origin\n")
                fout.write("                 # ; Link Destination\n\n")
                for ass in asses:
                    fout.write("{0:4} ; {1:5} ; {2:3} ; {3} \n".format(
                        ass[0], i+1, ass[1], ass[2]))
                    fout.write("             ; {0:3} : {1} \n\n".format(
                        ass[3], ass[4]))
            if self.verbose:
                print("File saved to {0}".format(fname))
        if self.verbose:
            print()

    def drawtools(self):
        """Export new Links as IITC Draw Tools polylines in WGS-84 degrees."""
        items = []
        for link in self.ordered_links:
            items.append({
                'type': 'polyline',
                'latLngs': [
                    {'lat': float(self.plan.portals[portal]['lat']),
                     'lng': float(self.plan.portals[portal]['lon'])}
                    for portal in link],
                'color': self.color,
            })
        filename = os.path.join(self.outdir, 'drawtools.json')
        with open(filename, 'w', encoding='utf-8') as output:
            json.dump(items, output, indent=2, allow_nan=False)
            output.write('\n')
        if self.verbose:
            print("File saved to: {0}".format(filename))
