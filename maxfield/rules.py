#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Ingress gameplay rules shared by planning and validation."""

# Since 17 January 2024, links strictly shorter than 2,000 meters may
# originate under an existing Control Field. Keep the strict comparison:
# a link whose rounded planning distance is exactly 2,000 m is treated as
# ineligible, which is conservative at the boundary.
LINK_UNDER_FIELD_LIMIT_M = 2000


def link_allowed_under_field(distance_m):
    """Return whether a link distance is legal under an active field."""
    return distance_m < LINK_UNDER_FIELD_LIMIT_M
