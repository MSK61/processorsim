# -*- coding: utf-8 -*-

"""processor optimization procedures"""

############################################################
#
# Copyright 2017, 2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026
# Mohammed El-Afifi
# This file is part of processorSim.
#
# processorSim is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# processorSim is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public
# License along with processorSim.  If not, see
# <http://www.gnu.org/licenses/>.
#
# program:      processor simulator
#
# file:         _optimization.py
#
# function:     chk_terminals, clean_struct and rm_empty_units
#
# description:  contains processor optimization operations
#
# author:       Mohammed El-Afifi (ME)
#
# environment:  Visual Studio Code 1.151.1, python 3.14.11, Fedora
#               release 44 (Forty Four)
#
# notes:        This is a private program.
#
############################################################

import operator
from collections import abc
from logging import warning

import more_itertools
import networkx
from networkx import DiGraph, Graph

from . import _port_defs
from .exception import DeadInputError
from .units import ROLE_NAME_KEY, UNIT_ROLES_KEY


def chk_terminals(
    processor: DiGraph, orig_port_info: _port_defs.PortGroup
) -> None:
    """Check if new terminals have appeared after optimization.

    The function removes spurious output ports that might have appeared
    after trimming actions during optimization.

    :param processor: processor to check
    :param orig_port_info: original port information(before
                           optimization)
    """
    new_out_ports = frozenset(_port_defs.get_out_ports(processor)).difference(
        orig_port_info.out_ports
    )

    for out_port in new_out_ports:
        # an in-port turned in-out port
        if out_port in orig_port_info.in_ports:
            raise DeadInputError(
                "No feasible path found from input port "
                f"${DeadInputError.PORT_KEY} to any output ports",
                out_port,
            )

        warning("Dead end detected at unit %s, removing...", out_port)
        processor.remove_node(out_port)


def clean_struct(processor: DiGraph) -> None:
    """Clean the given processor structure.

    The function removes capabilities in each unit that aren't supported
    in any of its predecessor units. It also removes incompatible edges
    (those connecting units having no capabilities in common).

    :param processor: processor to clean whose structure
    """
    hw_units = networkx.topological_sort(processor)

    for unit in hw_units:
        if processor.in_degree(unit):  # Skip in-ports.
            unit_caps = frozenset(
                _get_caps(processor.nodes[unit][UNIT_ROLES_KEY])
            )
            pred_caps = map(
                lambda edge: _chk_edge(processor, edge, unit_caps),
                tuple(processor.in_edges(unit)),
            )
            unit_caps = frozenset().union(*pred_caps)
            processor.nodes[unit][UNIT_ROLES_KEY] = [
                role
                for role in processor.nodes[unit][UNIT_ROLES_KEY]
                if role[ROLE_NAME_KEY] in unit_caps
            ]


def rm_empty_units(processor: Graph) -> None:
    """Remove empty units from the given processor.

    The function removes units with no capabilities from the processor.

    :param processor: processor to clean
    """
    unit_entries = tuple(processor.nodes(UNIT_ROLES_KEY))

    for unit, roles in unit_entries:
        if not roles:
            warning("No capabilities defined for unit %s, removing...", unit)
            processor.remove_node(unit)


def _chk_edge(
    processor: Graph, edge: abc.Sequence[object], dst_caps: frozenset[object]
) -> frozenset[object]:
    """Check if the edge is useful.

    The function removes the given edge if it isn't needed. It returns
    the common capabilities between the units connected by the edge.

    :param processor: processor containing the edge
    :param edge: edge to check
    :param dst_caps: set of capabilities of the destination unit
    """
    common_caps = dst_caps.intersection(
        _get_caps(processor.nodes[more_itertools.first(edge)][UNIT_ROLES_KEY])
    )

    if not common_caps:
        warning(
            "Units %s and %s have no capabilities in common, removing "
            "connecting edge...",
            *edge,
        )
        processor.remove_edge(*edge)

    return common_caps


def _get_caps(roles: abc.Iterable[abc.Mapping[object, object]]) -> map[object]:
    """Extract the capabilities from the roles.

    :param roles: roles to extract capabilities from
    :return: capabilities corresponding to the given roles
    """
    return map(operator.itemgetter(ROLE_NAME_KEY), roles)
