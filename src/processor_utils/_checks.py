# -*- coding: utf-8 -*-

"""processor sanity checks"""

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
# file:         _checks.py
#
# function:     chk_caps, chk_cycles and chk_non_empty
#
# description:  contains processor structure analysis and checking
#               routines
#
# author:       Mohammed El-Afifi (ME)
#
# environment:  Visual Studio Code 1.151.1, python 3.14.11, Fedora
#               release 44 (Forty Four)
#
# notes:        This is a private program.
#
############################################################

import itertools
import typing
from collections import abc
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from typing import Any, TypeVar

import more_itertools
import networkx
from attr import frozen
from fastcore import basics
from more_itertools import one
from networkx import DiGraph, Graph

from . import _port_services, cap_anal_utils, exception, unit_services
from .exception import BlockedCapError, ComponentInfo, PathLockError
from .unit_services import ROLE_NAME_KEY, UNIT_ROLES_KEY, UNIT_WIDTH_KEY

_OLD_NODE_KEY: typing.Final = "old_node"
_CapT = TypeVar("_CapT")
_T = TypeVar("_T")
_UnitT = TypeVar("_UnitT")


def chk_caps(processor: DiGraph) -> None:
    """Perform per-capability checks.

    :param processor: processor to check whose capabilities
    """
    cap_checks: list[
        Callable[
            [DiGraph, Iterable[object], str, Iterable[str], Iterable[object]],
            None,
        ]
    ] = [
        lambda cap_graph, post_ord, cap, in_ports, _: _chk_cap_locks(
            cap_graph, post_ord, cap, in_ports
        )
    ]

    if processor.number_of_nodes() > 1:
        cap_checks.append(
            lambda cap_graph, _, cap, in_ports, out_ports: _chk_cap_flow(
                _get_anal_graph(cap_graph),
                ComponentInfo(cap, "Capability " + cap),
                in_ports,
                out_ports,
                lambda port: "port " + port,
            )
        )

    _do_cap_checks(processor, cap_checks)


def chk_cycles(processor: Graph) -> None:
    """Check the given processor for cycles.

    :param processor: processor to check
    :raises NetworkXUnfeasible: if the processor isn't a DAG
    """
    if not networkx.is_directed_acyclic_graph(processor):
        raise networkx.NetworkXUnfeasible


def chk_non_empty(
    processor: abc.Container[object], in_ports: Iterable[object]
) -> None:
    """Check if the processor still has input ports.

    :param processor: processor to check
    :param in_ports: processor original input ports
    :raises EmptyProcError: if no input ports still exist
    """
    if not more_itertools.first_true(
        in_ports, pred=basics.Self(processor)(basics.in_)
    ):
        raise exception.EmptyProcError("No input ports found")


@frozen
class _SatInfo:
    """Lock saturation information."""

    read_lock: int

    write_lock: int


@frozen
class _PathDescriptor:
    """Path descriptor in multi-lock analysis."""

    @classmethod
    def make_read_desc(cls, capability: object, start: object) -> typing.Self:
        """Create a read lock path description.

        :param capability: path capability
        :param start: path start unit
        """
        return cls(~(basics.Self.read_lock), "read", capability, start)

    @classmethod
    def make_write_desc(cls, capability: object, start: object) -> typing.Self:
        """Create a write lock path description.

        :param capability: path capability
        :param start: path start unit
        """
        return cls(~(basics.Self.write_lock), "write", capability, start)

    selector: Callable[[_SatInfo], int]

    lock_type: object

    capability: object

    start: object


@frozen
class _PathLockCalc:
    """Path lock calculator."""

    def calc_lock(
        self,
        lock_key: str,
        path_desc_fact: Callable[[object, object], _PathDescriptor],
    ) -> int:
        """Calculate the path lock.

        :param lock_key: lock key in the unit
        :param path_desc_fact: path description factory function
        """
        return self._calc_path_lock(
            self._start_unit[lock_key],
            path_desc_fact(self._capability, self._start_name),
        )

    def _get_tail_lock(self, path_desc: _PathDescriptor) -> int:
        """Get the common lock of tail paths.

        :param path_desc: path descriptor
        :return: a negative value if the given list of units is empty,
                 otherwise the lock of successor paths, which has to be
                 the same for all units
        :raises PathLockError: if the paths have different locks
        """
        one_lock = -1

        for cur_succ in self._succ_lst:
            one_lock = _update_lock(
                one_lock,
                path_desc.selector(self._path_locks[cur_succ]),
                path_desc,
            )

        return one_lock

    def _calc_path_lock(
        self, unit_lock: object, path_desc: _PathDescriptor
    ) -> int:
        """Calculate the path lock.

        :param unit_lock: lock status of the unit
        :param path_desc: path descriptor
        :raises PathLockError: if any path originating from the start
                               unit has multiple locks or differnt paths
                               have different locks
        """
        path_lock = 1 if unit_lock else 0
        tail_lock = self._get_tail_lock(path_desc)

        if tail_lock >= 0:
            path_lock += tail_lock

        _chk_seg_lock(path_lock, path_desc)
        return path_lock

    _start_unit: Mapping[str, object]

    _succ_lst: abc.Collection[object]

    _capability: object

    _start_name: object

    _path_locks: Mapping[object, _SatInfo]


def _aug_out_ports(processor: Graph, out_ports: Sequence[object]) -> object:
    """Unify the output ports in the processor.

    The function connects several output ports into a single output port
    and returns that single port.

    :param processor: processor containing the output ports
    :param out_ports: output ports to weld
    """
    return _aug_terminals(processor, out_ports)


def _aug_terminals(graph: Graph, ports: Sequence[object]) -> object:
    """Unify terminals indicated by degrees in the graph.

    The function tries to connect several terminals into a single new
    terminal.

    :param graph: graph containing terminals
    :param ports: terminals to unify
    :return: newly added port
    """
    try:
        return one(ports)
    except ValueError:
        return _unify_ports(graph, ports)


def _cap_in_edge(
    processor: Graph, capability: object, edge: Iterable[object]
) -> bool:
    """Check if the given capability is supported by the edge.

    :param processor: processor containing the edge
    :param capability: capability to check
    :param edge: edge to check
    """
    return all(_cap_in_unit(processor, capability, unit) for unit in edge)


def _cap_in_unit(processor: Graph, capability: object, unit: object) -> bool:
    """Check if the given capability is supported by the unit.

    :param processor: processor containing the unit
    :param capability: capability to check
    :param unit: unit to check
    """
    return any(
        role[ROLE_NAME_KEY] == capability
        for role in processor.nodes[unit][UNIT_ROLES_KEY]
    )


def _chk_cap_flow(
    anal_graph: DiGraph,
    capability_info: ComponentInfo,
    in_ports: Iterable[str],
    out_ports: Iterable[object],
    port_name_func: Callable[[str], object],
) -> None:
    """Check the flow capacity for the given capability and ports.

    :param anal_graph: analysis graph
    :param capability_info: capability information
    :param in_ports: input ports supporting the given capability
    :param out_ports: output ports of the original processor
    :param port_name_func: port's reporting name function
    :raises BlockedCapError: if the capability through any input port
                             can't flow with full or partial capacity
                             from this input port to the output ports
    """
    node_items = anal_graph.nodes.items()
    unit_anal_map = {
        unit_attrs[_OLD_NODE_KEY]: unit for unit, unit_attrs in node_items
    }
    unified_out = _aug_out_ports(
        anal_graph, [unit_anal_map[port] for port in out_ports]
    )
    unified_out = cap_anal_utils.split_nodes(anal_graph)[unified_out]
    _dist_edge_caps(anal_graph)

    for cur_port in in_ports:
        _chk_unit_flow(
            networkx.maximum_flow_value(
                anal_graph, unit_anal_map[cur_port], unified_out
            ),
            capability_info,
            ComponentInfo(cur_port, port_name_func(cur_port)),
        )


def _chk_cap_locks(
    processor: DiGraph,
    post_ord: Iterable[object],
    capability: object,
    in_ports: Iterable[object],
) -> None:
    """Check if the processor has paths with locks problems.

    :param processor: processor to check for probelmatic paths
    :param post_ord: post-order of the processor functional units
    :param capability: capability of lock paths under consideration
    :param in_ports: input ports supporting the given capability
    :raises PathLockError: if any paths with locks problems exist
    """
    path_locks: dict[object, _SatInfo] = {}

    for unit in post_ord:
        succ_lst = tuple(processor.successors(unit))
        sat_params = itertools.starmap(
            _PathLockCalc(
                processor.nodes[unit], succ_lst, capability, unit, path_locks
            ).calc_lock,
            [
                (unit_services.UNIT_RLOCK_KEY, _PathDescriptor.make_read_desc),
                (
                    unit_services.UNIT_WLOCK_KEY,
                    _PathDescriptor.make_write_desc,
                ),
            ],
        )
        path_locks[unit] = _SatInfo(*sat_params)

    _chk_in_locks(in_ports, path_locks, capability)


def _chk_in_locks(
    in_ports: Iterable[_T],
    path_locks: Mapping[_T, _SatInfo],
    capability: object,
) -> None:
    """Check if paths from input ports don't have exactly one lock.

    :param in_ports: input ports to check whose locks
    :param path_locks: map from a unit to the information of the path
                       with maximum locks
    :param capability: capability for which input paths are inspected
    :raises PathLockError: if the paths at any port have no locks
    """
    for cur_port in in_ports:
        _chk_port_locks(cur_port, path_locks[cur_port], capability)


def _chk_port_lock(in_lock_info: _SatInfo, path_desc: _PathDescriptor) -> None:
    """Check if paths from the input port don't have exactly one lock.

    :param in_lock_info: input lock information
    :param path_desc: path descriptor
    :raises PathLockError: if the paths at the given port have no locks
    """
    if not path_desc.selector(in_lock_info):
        raise PathLockError(
            f"Found a path starting at input port ${PathLockError.START_KEY} "
            f"with no ${PathLockError.LOCK_TYPE_KEY} locks for capability "
            f"${PathLockError.CAP_KEY}.",
            path_desc.start,
            path_desc.lock_type,
            path_desc.capability,
        )


def _chk_port_locks(
    in_port: object, in_lock_info: _SatInfo, capability: object
) -> None:
    """Check if paths from an input port don't have exactly one lock.

    :param in_port: input port to check whose locks
    :param in_lock_info: input lock information
    :param capability: capability for which input paths are inspected
    :raises PathLockError: if the paths at the given port have no locks
    """
    for path_desc_fact in [
        _PathDescriptor.make_read_desc,
        _PathDescriptor.make_write_desc,
    ]:
        _chk_port_lock(in_lock_info, path_desc_fact(capability, in_port))


def _chk_seg_lock(seg_lock: int, seg_desc: _PathDescriptor) -> None:
    """Check if the segment has exceeded the maximum allowed lock.

    :param seg_desc: segment descriptor
    :param seg_lock: segment lock
    :raises PathLockError: if the segment has multiple locks
    """
    if seg_lock > 1:
        raise PathLockError(
            f"Found a path passing through ${PathLockError.START_KEY} with "
            f"multiple ${PathLockError.LOCK_TYPE_KEY} locks for capability "
            f"${PathLockError.CAP_KEY}.",
            seg_desc.start,
            seg_desc.lock_type,
            seg_desc.capability,
        )


def _chk_unit_flow(
    min_width: object, capability_info: ComponentInfo, port_info: ComponentInfo
) -> None:
    """Check the flow volume from an input port to outputs.

    :param min_width: minimum bus width
    :param capability_info: information of the capability whose flow is
                            checked
    :param port_info: information of the port the flow is checked
                      starting from
    :raises BlockedCapError: if the minimum bus width is zero
    """
    if not min_width:
        raise BlockedCapError(
            f"${BlockedCapError.CAPABILITY_KEY} blocked from "
            f"${BlockedCapError.PORT_KEY}",
            exception.CapPortInfo(capability_info, port_info),
        )


def _coll_cap_edges(graph: DiGraph) -> frozenset[tuple[Any, Any]]:
    """Collect capping edges from the given graph.

    A capping edge is the sole edge on either side of a node that
    determines the maximum flow through the node.

    :param graph: graph to collect edges from
    :return: capping edges
    """
    return frozenset(
        _get_cap_edge(graph, node)
        for node, in_deg in graph.in_degree
        if in_deg == 1 or graph.out_degree(node) == 1
    )


def _dist_edge_caps(graph: DiGraph) -> None:
    """Distribute capacities over edges as needed.

    The function distributes capacities over capping edges.

    :param graph: graph containing edges
    """
    _set_capacities(graph, _coll_cap_edges(graph))


def _do_cap_check(
    processor: DiGraph,
    cap_checks: Iterable[
        Callable[
            [DiGraph, Generator[object], str, Iterable[str], tuple[Any, ...]],
            None,
        ]
    ],
    cap: str,
    in_ports: Iterable[str],
) -> None:
    """Perform checks against all ports of the given capability.

    :param processor: processor to check
    :param cap_checks: checks to perform
    :param cap: capability whose ports should be checked
    :param in_ports: input ports supporting the given capability
    """
    cap_graph = _make_cap_graph(processor, cap)
    cap_post_ord = _filter_by_cap(
        tuple(networkx.dfs_postorder_nodes(processor)), cap, processor
    )
    out_ports = tuple(_port_services.get_out_ports(processor))

    for cur_chk in cap_checks:
        cur_chk(cap_graph, cap_post_ord, cap, in_ports, out_ports)


def _do_cap_checks(
    processor: DiGraph,
    cap_checks: Iterable[
        Callable[
            [DiGraph, Generator[object], str, Iterable[str], tuple[Any, ...]],
            None,
        ]
    ],
) -> None:
    """Perform checks against all capabilities.

    :param processor: processor to check
    :param cap_checks: checks to perform
    """
    cap_units = _get_cap_units(processor)

    for cap_port_info in cap_units:
        _do_cap_check(processor, cap_checks, *cap_port_info)


def _filter_by_cap(
    post_ord: Iterable[_T], capability: object, processor: Graph
) -> Generator[_T]:
    """Filter the given units by the specified capability.

    :param post_ord: post-order of the processor functional units
    :param capability: capability to filter units by
    :param processor: processor containing the units
    :return: an iterable over only the units having the given capability
    """
    return (
        unit for unit in post_ord if _cap_in_unit(processor, capability, unit)
    )


def _get_anal_graph(processor: Graph) -> DiGraph:
    """Create a processor bus width analysis graph.

    :param processor: processor to build an analysis graph from
    """
    width_graph = DiGraph()
    hw_units = enumerate(processor)
    new_nodes: dict[object, int] = {}

    for idx, unit in hw_units:
        width_graph.add_node(
            idx, **processor.nodes[unit], **{_OLD_NODE_KEY: unit}
        )
        new_nodes[unit] = idx

    basics.Self(basics.map_ex(edge, new_nodes) for edge in processor.edges)(
        width_graph.add_edges_from
    )
    return width_graph


def _get_cap_edge(graph: DiGraph, node: Any) -> Any:
    """Select the capping edge of a node.

    A capping edge is the sole edge on either side of a node that
    determines the maximum flow through the node. Either the input edges
    or the output edges must contain exactly one edge.

    :param graph: graph containing the node
    :param node: node to retrieve whose capping edge
    """
    try:
        return one(graph.in_edges(node))
    except ValueError:
        return more_itertools.first(graph.out_edges(node))


def _get_cap_units(processor: DiGraph) -> abc.ItemsView[Any, list[Any]]:
    """Create a mapping between capabilities and supporting input ports.

    :param processor: processor to create a capability-port map for
    :return: an iterable of tuples. Each tuple represents a capability
             and its supporting units.
    """
    cap_unit_map: dict[Any, list[Any]] = {}
    in_ports = _port_services.get_in_ports(processor)

    for cur_port in in_ports:
        _update_cap_map(
            processor.nodes[cur_port][UNIT_ROLES_KEY], cap_unit_map, cur_port
        )

    return cap_unit_map.items()


def _make_cap_graph(processor: Graph, capability: object) -> DiGraph:
    """Create a graph condensed for the given capability.

    The function creates a graph with all units in the original
    processor but only with edges connecting units having the given
    capability in common.

    :param processor: processor to create a graph from
    :param capability: capability to consider while constructing
                       the graph
    """
    cap_graph = DiGraph(
        edge
        for edge in processor.edges
        if _cap_in_edge(processor, capability, edge)
    )
    cap_graph.add_nodes_from(processor.nodes.items())
    return cap_graph


def _set_capacities(
    graph: Graph, cap_edges: Iterable[Sequence[object]]
) -> None:
    """Assign capacities to capping edges.

    :param graph: graph containing edges
    :param cap_edges: capping edges
    """
    for cur_edge in cap_edges:
        graph[cur_edge[0]][cur_edge[1]]["capacity"] = min(
            graph.nodes[unit][UNIT_WIDTH_KEY] for unit in cur_edge
        )


def _unify_ports(graph: Graph, ports: Iterable[object]) -> int:
    """Unify ports in the graph.

    :param graph: graph containing terminals
    :param ports: ports to unify
    :return: new port
    """
    unified_port = graph.number_of_nodes()
    graph.add_node(unified_port, **{UNIT_WIDTH_KEY: 0})

    for cur_port in ports:
        graph.nodes[unified_port][UNIT_WIDTH_KEY] += graph.nodes[cur_port][
            UNIT_WIDTH_KEY
        ]
        graph.add_edge(cur_port, unified_port)

    return unified_port


def _update_cap_map(
    roles: Iterable[Mapping[object, _CapT]],
    cap_unit_map: abc.MutableMapping[_CapT, list[_UnitT]],
    in_port: _UnitT,
) -> None:
    """Update the mapping from capabilities to supporting input ports.

    :param roles: input port roles
    :param cap_unit_map: mapping between capabilities and supporting
                         input ports
    :param in_port: input port to add to capability entries in the
                    mapping
    """
    for cur_role in roles:
        cap_unit_map.setdefault(cur_role[ROLE_NAME_KEY], []).append(in_port)


def _update_lock(
    old_lock: int, new_lock: int, path_desc: _PathDescriptor
) -> int:
    """Update the lock based on the current and proposed values.

    The method initializes the current lock value if it hasn't already
    been initialized, otherwise it makes sure the new value matches the
    old one.

    :param old_lock: lock value so far
    :param new_lock: new proposed lock value
    :param path_desc: descriptor of the path for which the lock is
                      updated
    :return: updated lock
    :raises PathLockError: if the new value is different from the
                           current one
    """
    if old_lock < 0 or new_lock == old_lock:
        return new_lock

    raise PathLockError(
        f"Paths passing through ${PathLockError.START_KEY} have different "
        f"${PathLockError.LOCK_TYPE_KEY} locks for capability "
        f"${PathLockError.CAP_KEY}.",
        path_desc.start,
        path_desc.lock_type,
        path_desc.capability,
    )
