# -*- coding: utf-8 -*-

"""sim_services package"""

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
# function:     sim_services package
#
# description:  sim_services package export file
#
# author:       Mohammed El-Afifi (ME)
#
# environment:  Visual Studio Code 1.151.1, python 3.14.11, Fedora
#               release 44 (Forty Four)
#
# notes:        This is a private program.
#
############################################################

import copy
import functools
import typing
from collections import abc, defaultdict
from collections.abc import (
    Iterable,
    Mapping,
    MutableMapping,
    MutableSequence,
    Sequence,
)
from itertools import chain
from typing import Any, TypeVar, cast

import more_itertools
from attr import field, frozen, mutable
from fastcore import basics

import errors
import processor_utils.unit_services
from container_utils import BagValDict
from processor_utils import ProcessorDesc
from processor_utils.unit_services import LockInfo, UnitModel
from program_defs import HwInstruction
from reg_access import AccessType, RegAccessQueue, RegAccQBuilder

from . import _instr_sinks, _utils
from ._instr_sinks import IInstrSink
from .sim_defs import InstrState, StallState

# By all means _ObjT and _T definitions below are equivalent, however
# _ObjT is needed for generic functions in whose signatures the type
# variable only appears once otherwise pylance issues a warning/error.
_ObjT = TypeVar("_ObjT", bound=object)
_T = TypeVar("_T")


@errors.EXCEPTION
class StallError(errors.SimErrorBase):
    """Stalled processor error."""

    def __init__(self, msg_tmpl: str, stalled_state: object) -> None:
        """Create a stalled processor error.

        :param msg_tmpl: error message format taking the stalled
                         processor state as a keyword argument
        :param stalled_state: stalled processor state
        """
        self._init_simple(
            msg_tmpl, [errors.ErrorElement(self.STATE_KEY, stalled_state)]
        )

    processor_state: object = field()

    STATE_KEY: typing.Final = "state"  # parameter key in message format


@frozen
class HwSpec:
    """Hardware specification."""

    processor_desc: ProcessorDesc

    name_unit_map: dict[str, UnitModel] = field(init=False)

    # Casting to typing.Any because pylance can't detect default as a
    # member of attr.field.
    @cast(Any, name_unit_map).default
    def _(self) -> dict[str, UnitModel]:
        """Build the name-to-unit mapping."""
        models = chain(
            self.processor_desc.in_ports,
            self.processor_desc.in_out_ports,
            map(
                ~(basics.Self.model),
                chain(
                    self.processor_desc.out_ports,
                    self.processor_desc.internal_units,
                ),
            ),
        )
        return {unit.name: unit for unit in models}


def simulate(
    program: Sequence[HwInstruction], hw_info: HwSpec
) -> list[BagValDict[str, InstrState]]:
    """Run the given program on the processor.

    :param program: program to run
    :param hw_info: processor information
    :return: pipeline diagram
    """
    util_tbl: list[BagValDict[str, InstrState]] = []
    acc_queues = _build_acc_plan(enumerate(program))
    issue_rec = _IssueInfo()
    prog_len = len(program)

    while issue_rec.entered < prog_len or issue_rec.in_flight:
        old_util = util_tbl[-1] if util_tbl else BagValDict()
        cp_util = copy.deepcopy(old_util)
        _fill_cp_util(hw_info.processor_desc, program, cp_util, issue_rec)
        _chk_hazards(
            old_util,
            cp_util.items(),
            hw_info.name_unit_map,
            program,
            acc_queues,
        )
        _chk_full_stall(old_util, cp_util, util_tbl)
        issue_rec.pump_outputs(
            _count_outputs(_get_out_ports(hw_info.processor_desc), cp_util)
        )
        util_tbl.append(cp_util)

    return util_tbl


@mutable
class _AcceptStatus:
    """Instruction acceptance status."""

    accepted: object = field(default=True, init=False)

    mem_used: object


@mutable
class _IssueInfo:
    """Instruction issue information record."""

    def bump_input(self) -> None:
        """Increment the entered instructions index."""
        self._entered += 1

    def pump_outputs(self, outputs: int) -> None:
        """Pump outputs out of the pipeline.

        :param outputs: number of outputs to pump out of the pipeline
        """
        self._exited += outputs

    @property
    def entered(self) -> int:
        """Instruction index."""
        return self._entered

    @property
    def in_flight(self) -> bool:
        """A flag indicating if there're in-flight instructions."""
        return self._exited < self._entered

    _entered: int = field(default=0, init=False)

    _exited: int = field(default=0, init=False)


@frozen
class _TransitionUtil:
    """Utilization transition of a single unit between two pulses."""

    old_util: abc.Collection[InstrState]

    new_util: Iterable[InstrState]


def _accept_in_unit(
    input_iter: abc.Iterator[UnitModel],
    instr_categ: str,
    accept_res: _AcceptStatus,
    util_info: BagValDict[str, InstrState],
    issue_rec: _IssueInfo,
) -> bool:
    """Try to accept the next instruction to the given unit.

    :param input_iter: iterator over the input processing units to
                       select from for issuing the instruction
    :param instr_categ: next instruction category
    :param accept_res: instruction acceptance result
    :param util_info: unit utilization information
    :param issue_rec: issue record
    :return: a flag indicating whether no more input units should be
             attempted to accept the instruction
    """
    try:
        unit = next(input_iter)
    except StopIteration:
        return True
    mem_access = unit.needs_mem(instr_categ)

    if _utils.mem_unavail(accept_res.mem_used, mem_access) or _utils.unit_full(
        unit.width, util_info[unit.name]
    ):
        return False

    _issue_instr(util_info[unit.name], mem_access, issue_rec, accept_res)
    accept_res.accepted = True
    return True


def _add_rd_access(
    instr: int,
    builders: Mapping[object, RegAccQBuilder],
    registers: Iterable[object],
) -> None:
    """Register the read access of the given registers.

    :param instr: instruction index
    :param builders: registry access plan builders
    :param registers: registers which will be read-accessed
    """
    for reg in registers:
        builders[reg].append(AccessType.READ, instr)


def _add_wr_access(instr: int, builder: RegAccQBuilder) -> None:
    """Register the write access of the given instruction.

    :param instr: instruction index
    :param builder: access plan builder
    """
    builder.append(AccessType.WRITE, instr)


def _bld_cap_map(
    cap_map: MutableMapping[object, list[UnitModel]], unit: UnitModel
) -> None:
    """Update the unit capabilities in the capability map.

    :param cap_map: capability map to update
    :param unit: unit whose capabilities to update
    """
    for cap in unit.roles:
        cap_map.setdefault(cap, []).append(unit)


def _build_acc_plan(
    program: Iterable[Iterable[Any]],
) -> dict[object, RegAccessQueue]:
    """Build the registry access plan through the program lifetime.

    :param program: program to build a registry access plan for
    :return: registry access plan
    """
    builders: defaultdict[object, RegAccQBuilder] = defaultdict(RegAccQBuilder)

    for instr_index, instr in program:
        _add_rd_access(instr_index, builders, instr.sources)
        _add_wr_access(instr_index, builders[instr.destination])

    return {reg: builder.create() for reg, builder in builders.items()}


def _build_cap_map(
    inputs: Iterable[UnitModel],
) -> dict[object, list[UnitModel]]:
    """Build the capability map for input units.

    :param inputs: input processing units
    """
    cap_map: dict[object, list[UnitModel]] = {}

    for unit in inputs:
        _bld_cap_map(cap_map, unit)

    return cap_map


def _calc_unstalled(instructions: Iterable[InstrState]) -> int:
    """Count the number of unstalled instructions.

    :param instructions: list of instructions to count unstalled ones in
    """
    return more_itertools.quantify(
        instructions, lambda instr: instr.stalled == StallState.NO_STALL
    )


def _chk_data_stall(
    unit_locks: LockInfo,
    instr_index: object,
    instr: HwInstruction,
    acc_queues: Mapping[object, RegAccessQueue],
    reqs_to_clear: MutableMapping[object, MutableSequence[object]],
) -> StallState:
    """Check if the instruction should have a data stall.

    :param unit_locks: unit lock information
    :param instr_index: index of the instruction to check whose data
                        stall status
    :param instr: instruction to check whose data stall status
    :param acc_queues: planned access queues for registers
    :param reqs_to_clear: requests to be cleared from the access queues
    """
    avail_reg_lists: list[Iterable[object]] = []

    if not all(
        _chk_avail_regs(avail_reg_lists, acc_queues, *chk_params)
        for chk_params in [
            (
                unit_locks.rd_lock,
                instr.sources,
                [AccessType.READ, instr_index],
            ),
            (
                unit_locks.wr_lock,
                [instr.destination],
                [AccessType.WRITE, instr_index],
            ),
        ]
    ):
        return StallState.DATA

    for clr_reg in chain.from_iterable(avail_reg_lists):
        reqs_to_clear.setdefault(clr_reg, []).append(instr_index)

    return StallState.NO_STALL


def _chk_full_stall(
    old_util: object, new_util: object, util_tbl: object
) -> None:
    """Check if the whole processor has stalled.

    The function analyzes old and new utilization information.

    :param old_util: utilization information of the previous clock pulse
    :param new_util: utilization information of the current clock pulse
    :param util_tbl: utilization table
    :raises StallError: if a full stall is detected
    """
    if new_util == old_util:
        raise StallError(
            f"Processor stalled with utilization ${StallError.STATE_KEY}",
            util_tbl,
        )


def _chk_hazards(
    old_util: BagValDict[_T, InstrState],
    new_util: Iterable[Iterable[Any]],
    name_unit_map: Mapping[_T, UnitModel],
    program: Sequence[HwInstruction],
    acc_queues: Mapping[object, RegAccessQueue],
) -> None:
    """Check different types of hazards.

    The function analyzes old and new utilization information and marks
    stalled instructions appropriately according to identified hazards.

    :param old_util: utilization information of the previous clock pulse
    :param new_util: utilization information of the current clock pulse
    :param name_unit_map: name-to-unit mapping
    :param program: master instruction list
    :param acc_queues: planned access queues for registers
    """
    reqs_to_clear: dict[object, MutableSequence[object]] = {}

    for unit, new_unit_util in new_util:
        _stall_unit(
            name_unit_map[unit].lock_info,
            _TransitionUtil(old_util[unit], new_unit_util),
            program,
            acc_queues,
            reqs_to_clear,
        )

    items_to_clear = reqs_to_clear.items()

    for cur_clr_item in items_to_clear:
        _clr_reqs(acc_queues, *cur_clr_item)


def _chk_avail_regs(
    avail_regs: MutableSequence[Iterable[_T]],
    acc_queues: Mapping[_T, RegAccessQueue],
    lock: object,
    new_regs: Iterable[_T],
    req_params: Iterable[object],
) -> bool:
    """Check if the given registers can be accessed.

    :param avail_regs: list of available registers
    :param lock: locking flag
    :param new_regs: potential registers to be added to the available
                     registers list
    :param acc_queues: planned access queues for registers
    :param req_params: request parameters
    """
    if not lock:
        return True

    if not all(acc_queues[reg].can_access(*req_params) for reg in new_regs):
        return False

    avail_regs.append(new_regs)
    return True


def _clr_reqs(
    acc_queues: Mapping[object, RegAccessQueue],
    reg: object,
    reqs: Iterable[object],
) -> None:
    """Clear the specified register requests from the access queue.

    :param acc_queues: planned access queues for registers
    :param reg: register to clear whose requests
    :param reqs: requests to clear
    """
    for cur_req in reqs:
        acc_queues[reg].dequeue(cur_req)


def _clr_src_units(
    instructions: Iterable[_instr_sinks.HostedInstr],
    util_info: BagValDict[str, _ObjT],
) -> None:
    """Clear the utilization of units releasing instructions.

    The function clears the utilization information of units from which
    instructions were moved to predecessor units.

    :param instructions: information of instructions being moved from
                         one unit to a predecessor, sorted by their
                         program index
    :param util_info: unit utilization information
    """
    for cur_instr in instructions:
        del util_info[cur_instr.host][cur_instr.index_in_host]


def _count_outputs(
    outputs: Iterable[str], util_info: BagValDict[str, InstrState]
) -> int:
    """Count the number of unstalled outputs.

    :param outputs: all the output units
    :param util_info: unit utilization information
    """
    return sum(_calc_unstalled(util_info[out_port]) for out_port in outputs)


def _fill_cp_util(
    processor: ProcessorDesc,
    program: Sequence[HwInstruction],
    util_info: BagValDict[str, InstrState],
    issue_rec: _IssueInfo,
) -> None:
    """Calculate the utilization of a new clock pulse.

    :param processor: processor to fill the utilization of whose units
                      at the current clock pulse
    :param program: program to execute
    :param util_info: unit utilization information to fill
    :param issue_rec: issue record
    """
    in_units = chain(processor.in_out_ports, processor.in_ports)
    dst_units = more_itertools.prepend(
        _instr_sinks.OutSink(_get_out_ports(processor)),
        (
            _instr_sinks.UnitSink(dst, program)
            for dst in chain(processor.out_ports, processor.internal_units)
        ),
    )
    _fill_inputs(
        _build_cap_map(processor_utils.unit_services.sorted_models(in_units)),
        program,
        util_info,
        functools.reduce(
            lambda mem_busy, dst: _fill_unit(mem_busy, dst, util_info),
            dst_units,
            cast(object, False),
        ),
        issue_rec,
    )


def _fill_inputs(
    cap_unit_map: Mapping[object, Iterable[UnitModel]],
    program: Sequence[HwInstruction],
    util_info: BagValDict[str, InstrState],
    mem_busy: object,
    issue_rec: _IssueInfo,
) -> None:
    """Fetch new program instructions into the pipeline.

    :param cap_unit_map: mapping between capabilities and units
    :param program: program to fill the input units from whose
                    instructions
    :param util_info: unit utilization information
    :param mem_busy: memory busy flag
    :param issue_rec: issue record
    """
    prog_len = len(program)
    accept_res = _AcceptStatus(mem_busy)

    while issue_rec.entered < prog_len and accept_res.accepted:
        input_iter = iter(
            cap_unit_map.get(program[issue_rec.entered].categ, [])
        )
        accept_res.accepted = False
        more_itertools.consume(
            iter(
                lambda: _accept_in_unit(
                    input_iter,
                    program[issue_rec.entered].categ,
                    accept_res,
                    util_info,
                    issue_rec,
                ),
                True,
            )
        )


def _fill_unit(
    mem_busy: object, unit: IInstrSink, util_info: BagValDict[str, InstrState]
) -> object:
    """Fill an output with instructions from its predecessors.

    :param mem_busy: memory busy flag
    :param unit: destination unit to fill
    :param util_info: unit utilization information
    :return: new memory busy flag
    """
    mov_res = unit.fill_unit(util_info, mem_busy)
    _clr_src_units(
        sorted(mov_res.moved, key=~(basics.Self.index_in_host), reverse=True),
        util_info,
    )
    return mem_busy or mov_res.mem_used


def _get_out_ports(processor: ProcessorDesc) -> map[str]:
    """Find all units at the processor output boundary.

    :param processor: processor to find whose output ports
    :return: an iterable over all port names at the output boundary
    """
    return map(
        ~(basics.Self.name),
        chain(
            processor.in_out_ports,
            (port.model for port in processor.out_ports),
        ),
    )


def _issue_instr(
    instr_lst: MutableSequence[InstrState],
    mem_access: object,
    issue_rec: _IssueInfo,
    accept_res: _AcceptStatus,
) -> None:
    """Issue the next instruction to the issue list.

    :param instr_lst: list of hosted instructions in a unit
    :param mem_access: hosting unit memory access flag
    :param issue_rec: issue record
    :param accept_res: instruction acceptance result
    """
    instr_lst.append(InstrState(issue_rec.entered))
    issue_rec.bump_input()

    if mem_access:
        accept_res.mem_used = True


def _regs_loaded(
    old_unit_util: Iterable[InstrState], instr: object
) -> typing.Optional[InstrState]:
    """Check if the registers were previously loaded.

    :param old_unit_util: unit utilization information of the previous
                          clock pulse
    :param instr: index of the instruction whose registers are to be
                  checked for being previously loaded
    """
    return more_itertools.first_true(
        old_unit_util,
        pred=lambda old_instr: (
            old_instr.instr == instr and old_instr.stalled != StallState.DATA
        ),
    )


def _stall_unit(
    unit_locks: LockInfo,
    trans_util: _TransitionUtil,
    program: Sequence[HwInstruction],
    acc_queues: Mapping[object, RegAccessQueue],
    reqs_to_clear: MutableMapping[object, MutableSequence[object]],
) -> None:
    """Mark instructions in the given unit as stalled as needed.

    :param unit_locks: unit lock information
    :param trans_util: unit utilization transition information of the
                       current and previous clock pulses
    :param program: master instruction list
    :param acc_queues: planned access queues for registers
    :param reqs_to_clear: requests to be cleared from the access queues
    """
    for instr in trans_util.new_util:
        instr.stalled = (
            StallState.STRUCTURAL
            if _regs_loaded(trans_util.old_util, instr.instr)
            else _chk_data_stall(
                unit_locks,
                instr.instr,
                program[instr.instr],
                acc_queues,
                reqs_to_clear,
            )
        )
