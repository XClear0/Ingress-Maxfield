#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ingress Maxfield - geometry.py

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

import numpy as np


def links_cross(points, link1, link2, tolerance=1e-12):
    """Return True when two projected link segments intersect.

    Shared endpoints are legal. Collinear overlap or touching a different
    Portal is treated as a conflict, matching the conservative requirement
    that an operation must not cross a Link which remains in Intel.
    """
    if set(link1) & set(link2):
        return False

    start1, end1 = points[list(link1)]
    start2, end2 = points[list(link2)]

    def orientation(start, end, point):
        return ((end[0]-start[0])*(point[1]-start[1]) -
                (end[1]-start[1])*(point[0]-start[0]))

    def sign(value):
        if value > tolerance:
            return 1
        if value < -tolerance:
            return -1
        return 0

    sides = (
        sign(orientation(start1, end1, start2)),
        sign(orientation(start1, end1, end2)),
        sign(orientation(start2, end2, start1)),
        sign(orientation(start2, end2, end1)),
    )
    if sides[0] * sides[1] < 0 and sides[2] * sides[3] < 0:
        return True

    def on_segment(start, end, point):
        return (min(start[0], end[0])-tolerance <= point[0] <=
                max(start[0], end[0])+tolerance and
                min(start[1], end[1])-tolerance <= point[1] <=
                max(start[1], end[1])+tolerance)

    return bool(
        (sides[0] == 0 and on_segment(start1, end1, start2)) or
        (sides[1] == 0 and on_segment(start1, end1, end2)) or
        (sides[2] == 0 and on_segment(start2, end2, start1)) or
        (sides[3] == 0 and on_segment(start2, end2, end1)))

_R_EARTH = 6371000. # meters

def calc_spherical_distances(LL):
    """
    Compute the spherical distance between each longitude, latitude
    point and each other point in LL. Using the "Vincenty formula for
    an ellipsoid with equal major and minor axes" (see
    https://en.wikipedia.org/wiki/Great-circle_distance)

    Inputs:
      LL :: (N,2) array of scalars
        The longitude and latitude of N points (radians)

    Returns: sphere_dist
      sphere_dist :: (N,N) array of scalars
        The spherical distance between each of the N points
    """
    cos_lon_diff = np.cos(np.abs(LL[:, 0] - LL[:, 0][:, np.newaxis]))
    sin_lon_diff = np.sin(np.abs(LL[:, 0] - LL[:, 0][:, np.newaxis]))
    cos_lat = np.cos(LL[:, 1])
    sin_lat = np.sin(LL[:, 1])
    numer = (cos_lat[:, np.newaxis]*sin_lon_diff)**2.
    numer += (cos_lat*sin_lat[:, np.newaxis] - sin_lat*cos_lat[:, np.newaxis]*cos_lon_diff)**2.
    numer = np.sqrt(numer)
    denom = sin_lat*sin_lat[:, np.newaxis] + cos_lat*cos_lat[:, np.newaxis]*cos_lon_diff
    angles = np.arctan2(numer, denom)
    sphere_dist = _R_EARTH * angles
    return sphere_dist

def gnomonic_proj(LL):
    """
    Convert positions on the surface of the Earth to (x,y) locations
    via the gnomonic projection, centered on the centroid of the
    locations.

    Inputs:
      LL :: (N,2) array of scalars
        The longitude and latitude of N points (radians)

    Returns: xy
      xy :: (N,2) array of scalars
        The gnomonic projection of N points
    """
    lon_centroid = np.min(LL[:, 0]) + (np.max(LL[:, 0])-np.min(LL[:, 0]))/2.
    lat_centroid = np.min(LL[:, 1]) + (np.max(LL[:, 1])-np.min(LL[:, 1]))/2.
    cos_lat_centroid = np.cos(lat_centroid)
    sin_lat_centroid = np.sin(lat_centroid)
    cos_lat = np.cos(LL[:, 1])
    sin_lat = np.sin(LL[:, 1])
    #
    # Angular distance between each point and the centroid
    #
    cos_c = sin_lat_centroid*sin_lat + cos_lat_centroid*cos_lat*np.cos(LL[:, 0]-lon_centroid)
    #
    # Check that all points lie on one hemisphere (i.e. no separations
    # from centroid larger than 90 degrees)
    #
    if np.any(cos_c < 0.):
        raise ValueError("Portals are too separated. They must all lie in single hemisphere.")
    #
    # Gnomonic projection
    #
    x = _R_EARTH*cos_lat*np.sin(LL[:, 0]-lon_centroid)/cos_c
    y = _R_EARTH*(cos_lat_centroid*sin_lat - sin_lat_centroid*cos_lat*np.cos(LL[:, 0]-lon_centroid))/cos_c
    return np.column_stack((x, y))
