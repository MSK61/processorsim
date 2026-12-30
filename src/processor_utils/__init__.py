# -*- coding: utf-8 -*-

"""processor_utils package"""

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
# file:         __init__.py
#
# function:     processor_utils package
#
# description:  processor_utils package export file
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
import operator
import os
import sys
import typing
from collections.abc import (
    Collection,
    Generator,
    Iterable,
    Mapping,
    MutableSequence,
    Sequence,
)
from itertools import chain
from logging import warning
from typing import Any

import networkx
from attr import field, frozen
from fastcore import basics
from fastcore.basics import compose, mapt
from networkx import DiGraph, Graph

import container_utils
import type_checking
from container_utils import IndexedSet, SelfIndexSet
from errors import UndefElemError
from str_utils import ICaseString

from . import _checks, _optimization, _port_services, unit_services
from .exception import BadEdgeError, BadWidthError, DupElemError
from .unit_services import (
    ROLE_NAME_KEY,
    UNIT_NAME_KEY,
    UNIT_RLOCK_KEY,
    UNIT_ROLES_KEY,
    UNIT_WIDTH_KEY,
    UNIT_WLOCK_KEY,
    FuncUnit,
    UnitModel,
)

_UNIT_KEY: typing.Final = "unit"


def load_isa(
    raw_isa: Iterable[Iterable[str]], capabilities: Iterable[ICaseString]
) -> dict[str, str]:
    """Transform the given raw description into an instruction set.

    :param raw_isa: raw description to extract an instruction set from
    :param capabilities: supported unique capabilities
    :return: a mapping between upper-case supported instructions and
             their capabilities
    """
    return _create_isa(raw_isa, SelfIndexSet[ICaseString].create(capabilities))


@frozen
class _CapabilityInfo:
    """Unit capability information."""

    name: ICaseString

    unit: object


def _add_edge(
    processor: Graph,
    edge: Sequence[str],
    unit_registry: SelfIndexSet[ICaseString],
    edge_registry: IndexedSet[Collection[str]],
) -> None:
    """Add an edge to a processor.

    :param processor: processor to add the edge to
    :param edge: edge to add
    :param unit_registry: store of defined units
    :param edge_registry: store of previously added edges
    :raises BadEdgeError: if the edge doesn't connect exactly two units
    :raises UndefElemError: if an undefined unit is encountered
    """
    good_edge_len = 2

    if len(edge) != good_edge_len:
        raise BadEdgeError(
            f"Edge ${BadEdgeError.EDGE_KEY} doesn't connect exactly "
            f"{good_edge_len} functional units.",
            edge,
        )

    processor.add_edge(*(_get_std_edge(edge, unit_registry)))
    old_edge = edge_registry.get(edge)

    if old_edge:
        warning("Edge %s previously added as %s, ignoring...", edge, old_edge)
    else:
        edge_registry.add(edge)


def _add_instr(
    instr_registry: SelfIndexSet[ICaseString],
    cap_registry: SelfIndexSet[ICaseString],
    instr: str,
    cap: str,
) -> str:
    """Add an instruction to the instruction set.

    :param instr_registry: store of previously added instructions
    :param cap_registry: store of supported capabilities
    :param instr: instruction to add
    :param cap: instruction capability
    :return: instruction capability
    """
    _chk_instr(instr, instr_registry)
    return _get_cap_name(cap, cap_registry)


def _add_new_role(
    unit: object,
    role: Mapping[object, str],
    roles_list: MutableSequence[object],
    unit_cap_reg: SelfIndexSet[ICaseString],
    global_cap_reg: IndexedSet[_CapabilityInfo],
) -> None:
    """Add a new role to the given list and registry.

    :param unit: unit to add the role to
    :param role: role to add
    :param roles_list: list of roles in a unit
    :param unit_cap_reg: store of previously added capabilities in the
                         unit whose roles list is given
    :param global_cap_reg: store of added capabilities across all units
                           so far
    """
    cap = ICaseString(role[ROLE_NAME_KEY])
    std_cap = container_utils.get_from_set(
        global_cap_reg, _CapabilityInfo(cap, unit)
    )

    if std_cap.name.raw_str != role[ROLE_NAME_KEY]:
        warning(
            "Capability %s in unit %s previously defined as %s in unit %s, "
            "using original definition...",
            role[ROLE_NAME_KEY],
            unit,
            std_cap.name,
            std_cap.unit,
        )

    roles_list.append({**role, ROLE_NAME_KEY: std_cap.name.raw_str})
    unit_cap_reg.add(cap)


def _add_role(
    unit: object,
    role: Mapping[object, str],
    roles_list: MutableSequence[object],
    unit_cap_reg: SelfIndexSet[ICaseString],
    global_cap_reg: IndexedSet[_CapabilityInfo],
) -> None:
    """Add a role to the given unit.

    :param unit: unit to add the role to
    :param role: role to add
    :param roles_list: list of roles in the given unit
    :param unit_cap_reg: store of previously added capabilities in the
                         given unit
    :param global_cap_reg: store of added capabilities across all units
                           so far
    """
    cap = ICaseString(role[ROLE_NAME_KEY])
    old_cap = unit_cap_reg.get(cap)

    if old_cap:
        warning(
            "Capability %s previously added as %s for unit %s, ignoring...",
            cap,
            old_cap,
            unit,
        )
    else:
        _add_new_role(unit, role, roles_list, unit_cap_reg, global_cap_reg)


def _add_src_path() -> None:
    """Add the source path to the python search path."""
    sys.path.append(os.path.join(os.path.dirname(__file__), os.pardir))


def _add_unit(
    processor: Graph,
    unit: Mapping[object, Any],
    unit_registry: SelfIndexSet[ICaseString],
    cap_registry: IndexedSet[_CapabilityInfo],
) -> None:
    """Add a functional unit to a processor.

    :param processor: processor to add the unit to
    :param unit: functional unit to add
    :param unit_registry: store of previously added units
    :param cap_registry: store of previously added capabilities
    """
    unit_name = ICaseString(unit[UNIT_NAME_KEY])
    _chk_unit_name(unit_name, unit_registry)
    _chk_unit_width(unit)
    processor.add_node(
        unit[UNIT_NAME_KEY],
        **{
            UNIT_WIDTH_KEY: unit[UNIT_WIDTH_KEY],
            UNIT_ROLES_KEY: tuple(_load_roles(unit, cap_registry)),
        },
        **{
            cur_attr: unit.get(cur_attr, False)
            for cur_attr in [UNIT_RLOCK_KEY, UNIT_WLOCK_KEY]
        },
    )
    unit_registry.add(unit_name)


def _chk_instr(instr: str, instr_registry: SelfIndexSet[ICaseString]) -> None:
    """Check the given instruction.

    The function adds the new instruction to the instruction store only
    if it wasn't previously added.

    :param instr: instruction
    :param instr_registry: store of previously added instructions
    :raises DupElemError: if the same instruction was previously added
                          to the instruction store
    """
    new_instr = ICaseString(instr)
    old_instr = instr_registry.get(new_instr)

    if old_instr:
        raise DupElemError(
            f"Instruction ${DupElemError.NEW_ELEM_KEY} previously added as "
            f"${DupElemError.OLD_ELEM_KEY}",
            old_instr.raw_str,
            instr,
        )

    instr_registry.add(new_instr)


def _add_rev_edges(graph: Graph) -> None:
    """Add reverse edges to the given graph.

    :param graph: graph to add edges to
    """
    edges = itertools.starmap(
        lambda name, unit: (
            (name, pred.name)
            for pred in unit.predecessors
            if pred.name in graph
        ),
        graph.nodes(_UNIT_KEY),
    )
    graph.add_edges_from(chain.from_iterable(edges))


def _chk_unit_name(
    name: ICaseString, name_registry: SelfIndexSet[ICaseString]
) -> None:
    """Check the given unit name.

    :param name: unit name
    :param name_registry: name store of previously added units
    :raises DupElemError: if a unit with the same name was previously
                          added to the processor
    """
    old_name = name_registry.get(name)

    if old_name:
        raise DupElemError(
            f"Functional unit ${DupElemError.NEW_ELEM_KEY} previously added as"
            f" ${DupElemError.OLD_ELEM_KEY}",
            old_name.raw_str,
            name.raw_str,
        )


def _chk_unit_width(unit: Mapping[object, int]) -> None:
    """Check the given unit width.

    :param unit: unit to load whose width
    :raises BadWidthError: if the width isn't positive
    """
    if unit[UNIT_WIDTH_KEY] <= 0:
        raise BadWidthError(
            f"Functional unit ${BadWidthError.UNIT_KEY} has a bad width "
            f"${BadWidthError.WIDTH_KEY}.",
            *(basics.map_ex([UNIT_NAME_KEY, UNIT_WIDTH_KEY], unit, gen=True)),
        )


def _create_graph(
    hw_units: Iterable[Mapping[object, Any]], links: Iterable[Sequence[str]]
) -> DiGraph:
    """Create a data flow graph for a processor.

    :param hw_units: processor functional units
    :param links: connections between the functional units
    :return: a directed graph representing the reverse data flow through
             the processor functional units
    """
    flow_graph = DiGraph()
    unit_registry = SelfIndexSet[ICaseString]()
    edge_registry = IndexedSet[Collection[str]](
        lambda edge: mapt(compose(ICaseString, unit_registry.get), edge)
    )
    cap_registry = IndexedSet[_CapabilityInfo](~(basics.Self.name))

    for cur_unit in hw_units:
        _add_unit(flow_graph, cur_unit, unit_registry, cap_registry)

    for cur_link in links:
        _add_edge(flow_graph, cur_link, unit_registry, edge_registry)

    return flow_graph


def _create_isa(
    isa_spec: Iterable[Iterable[str]], cap_registry: SelfIndexSet[ICaseString]
) -> dict[str, str]:
    """Create an instruction set of the given ISA dictionary.

    :param isa_spec: ISA specification to normalize
    :param cap_registry: store of supported capabilities
    :return: an ISA dictionary with upper-case instructions and standard
             capability names
    """
    instr_registry = SelfIndexSet[ICaseString]()
    return {
        instr.upper(): _add_instr(instr_registry, cap_registry, instr, cap)
        for instr, cap in isa_spec
    }


def _get_cap_name(
    capability: str, cap_registry: SelfIndexSet[ICaseString]
) -> str:
    """
    :param capability: name of the capability to validate
    :param cap_registry: store of supported capabilities
    :return: supported capability name
    :raises UndefElemError: if no capability with this name is supported
    """
    std_cap = cap_registry.get(ICaseString(capability))

    if not std_cap:
        raise UndefElemError(
            f"Unsupported capability ${UndefElemError.ELEM_KEY}", capability
        )

    if std_cap.raw_str != capability:
        warning(
            "Capability %s previously defined as %s, using original "
            "definition...",
            capability,
            std_cap,
        )

    return std_cap.raw_str


def _get_preds(
    processor: DiGraph, unit: object, unit_map: Any
) -> map[str] | list[str]:
    """Retrieve the predecessor units of the given unit.

    :param processor: processor containing the unit
    :param unit: unit to retrieve whose predecessors
    :param unit_map: mapping between names and units
    :return: an iterator over predecessor units
    """
    return basics.map_ex(processor.predecessors(unit), unit_map, gen=True)


def _get_proc_units(graph: DiGraph) -> Generator[FuncUnit]:
    """Create units for the given processor graph.

    :param graph: processor
    :return: an iterator over the processor functional units
    """
    unit_map = {
        unit: _get_unit_entry(unit, graph.nodes[unit]) for unit in graph
    }
    return (
        FuncUnit(unit_map[name], _get_preds(graph, name, unit_map))
        for name in graph
    )


def _get_std_edge(
    edge: Sequence[str], unit_registry: SelfIndexSet[ICaseString]
) -> Generator[str]:
    """
    :param edge: edge to validate
    :param unit_registry: store of defined units
    :return: a validated edge
    :raises UndefElemError: if an undefined unit is encountered
    """
    return (
        _get_unit_name(edge, unit_idx, unit_registry)
        for unit_idx in range(len(edge))
    )


def _get_unit_entry(name: str, attrs: Mapping[str, Any]) -> UnitModel:
    """Create a unit map entry from the given attributes.

    :param name: unit name
    :param attrs: unit attribute dictionary
    :return: unit model
    """
    lock_attrs = basics.map_ex([UNIT_RLOCK_KEY, UNIT_WLOCK_KEY], attrs)
    return UnitModel(
        name,
        attrs[UNIT_WIDTH_KEY],
        dict(
            mapt(role.get, [ROLE_NAME_KEY, unit_services.ROLE_MEM_KEY])
            for role in attrs[UNIT_ROLES_KEY]
        ),
        unit_services.LockInfo(*lock_attrs),
    )


def _get_unit_graph(internal_units: Iterable[FuncUnit]) -> DiGraph:
    """Create a graph for internal units.

    :param internal_units: internal units
    """
    rev_graph = DiGraph()
    rev_graph.add_nodes_from(
        (unit.model.name, {_UNIT_KEY: unit}) for unit in internal_units
    )
    _add_rev_edges(rev_graph)
    return rev_graph


def _get_unit_name(
    edge: Sequence[str],
    unit_idx: int,
    unit_registry: SelfIndexSet[ICaseString],
) -> str:
    """
    :param edge: edge containing the unit
    :param unit_idx: index of the unit in the edge
    :param unit_registry: store of defined units
    :return: validated unit name
    :raises UndefElemError: if no unit exists with this name
    """
    std_name = unit_registry.get(ICaseString(edge[unit_idx]))

    if not std_name:
        raise UndefElemError(
            f"Undefined functional unit ${UndefElemError.ELEM_KEY}",
            edge[unit_idx],
        )

    if std_name.raw_str != edge[unit_idx]:
        warning(
            "Unit %s in edge %s previously defined as %s, using original "
            "definition...",
            edge[unit_idx],
            edge,
            std_name,
        )

    return std_name.raw_str


def _load_roles(
    unit: Mapping[object, Iterable[Mapping[object, str]]],
    cap_registry: IndexedSet[_CapabilityInfo],
) -> list[object]:
    """Load the given unit roles.

    :param unit: unit to load whose roles
    :param cap_registry: store of previously added capabilities
    :return: a list of loaded roles
    """
    roles_list: list[object] = []
    unit_cap_reg = SelfIndexSet[ICaseString]()

    for cur_role in unit[UNIT_ROLES_KEY]:
        _add_role(
            unit[UNIT_NAME_KEY],
            cur_role,
            roles_list,
            unit_cap_reg,
            cap_registry,
        )

    return roles_list


def _post_order(internal_units: Iterable[FuncUnit]) -> tuple[Any, ...]:
    """Create a post-order for internal units.

    The function uses a reverse graph to represent the internal units,
    thus a topological order of the reverse graph is a post-order for
    the normal graph.

    :param internal_units: internal units
    :return: a tuple of the internal units in post-order
    """
    rev_graph = _get_unit_graph(internal_units)
    return mapt(
        compose(rev_graph.nodes.get, operator.itemgetter(_UNIT_KEY)),
        networkx.topological_sort(rev_graph),
    )


def _prep_proc_desc(processor: DiGraph) -> None:
    """Prepare the given processor.

    The function makes some preliminary checks against the processor and
    optimizes its structure by trying to only keep the effective units
    needed in a typical program execution.

    :param processor: processor to prepare
    :raises EmptyProcError: if the processor doesn't contain any units
    :raises NetworkXUnfeasible: if the processor isn't a DAG
    :raises BlockedCapError: if input width exceeds the minimum bus
                             width
    """
    _checks.chk_cycles(processor)
    port_info = _port_services.PortGroup(  # type: ignore[call-arg]
        basics.Self(processor)
    )
    _optimization.clean_struct(processor)
    _optimization.rm_empty_units(processor)
    _optimization.chk_terminals(processor, port_info)
    _checks.chk_non_empty(processor, port_info.in_ports)
    _checks.chk_caps(processor)


def _sorted_units(hw_units: Iterable[Any]) -> tuple[Any, ...]:
    """Create a sorted list of the given units.

    :param hw_units: units to sort
    """
    return container_utils.sorted_tuple(
        hw_units, key=~(basics.Self.model.name)
    )


@frozen
class ProcessorDesc:
    """Processor description."""

    in_ports: tuple[UnitModel, ...] = field(converter=tuple[UnitModel, ...])

    out_ports: tuple[FuncUnit, ...] = field(converter=_sorted_units)

    in_out_ports: tuple[UnitModel, ...] = field(
        converter=tuple[UnitModel, ...]
    )

    internal_units: tuple[FuncUnit, ...] = field(converter=_post_order)


def get_abilities(processor: ProcessorDesc) -> frozenset[ICaseString]:
    """Retrieve all capabilities supported by the given processor.

    :param processor: processor to retrieve whose capabilities
    """
    in_units = chain(processor.in_out_ports, processor.in_ports)
    return frozenset(
        chain.from_iterable(map(ICaseString, port.roles) for port in in_units)
    )


def load_proc_desc(raw_desc: Mapping[object, Iterable[Any]]) -> ProcessorDesc:
    """Transform the given raw description into a processor one.

    The order of the list dictates that the predecessor units of a unit
    always succeed the unit.

    :param raw_desc: raw description to extract a processor from
    :return: a list of the functional units constituting the processor
    """
    # Mypy requires all types to be instantiable(concrete) but
    # type_checking.map_ex uses the type only for casting.
    proc_desc = _create_graph(
        *(
            type_checking.map_ex(
                ["units", "dataPath"],
                raw_desc,
                Iterable[Any],  # type: ignore[type-abstract]
            )
        )
    )
    _prep_proc_desc(proc_desc)
    return _make_processor(proc_desc)


def _make_processor(proc_graph: DiGraph) -> ProcessorDesc:
    """Create a processor description from the given units.

    :param proc_desc: processor graph
    """
    unit_graph = _get_proc_units(proc_graph)
    in_out_ports: list[UnitModel] = []
    in_ports: list[UnitModel] = []
    internal_units: list[FuncUnit] = []
    out_ports: list[FuncUnit] = []

    for unit in unit_graph:
        match mapt(
            bool,
            [
                proc_graph.in_degree(unit.model.name),
                proc_graph.out_degree(unit.model.name),
            ],
        ):
            case True, True:
                internal_units.append(unit)

            case True, False:
                out_ports.append(unit)

            case False, True:
                in_ports.append(unit.model)

            case _:
                in_out_ports.append(unit.model)

    return ProcessorDesc(in_ports, out_ports, in_out_ports, internal_units)


_add_src_path()
