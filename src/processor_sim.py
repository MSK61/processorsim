#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
simulates running a program through a processor architecture

Usage: processor_sim.py --processor PROCESSORFILE PROGRAMFILE
"""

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
# file:         processorSim.py
#
# function:     assembly program execution simulator
#
# description:  runs an assembly program on a processor
#
# author:       Mohammed El-Afifi (ME)
#
# environment:  Visual Studio Code 1.151.1, python 3.14.11, Fedora
#               release 44 (Forty Four)
#
# notes:        This is a private program.
#
############################################################

import csv
import itertools
import logging
import sys
from collections.abc import (
    Collection,
    Iterable,
    Mapping,
    MutableMapping,
    Sequence,
    Sized,
)
from typing import IO, Annotated, Any

import more_itertools
import typer
from attr import frozen
from typer import FileText

import hw_loading
import program_utils
import sim_services
import type_checking
from sim_services import InstrState


def main(
    processor_file: Annotated[
        FileText,
        typer.Option(
            "--processor",
            help="Read the processor architecture from this file.",
        ),
    ],
    program_file: Annotated[
        FileText, typer.Argument(help="Simulate this program file.")
    ],
) -> None:
    """Simulate running a program through a processor architecture."""
    logging.basicConfig(level=logging.INFO)
    run(processor_file, program_file)


def run(processor_file: IO[str], program_file: IO[str]) -> None:
    """Simulate the program on the given processor.

    The function reads the program file and simulates its execution on
    the processor defined by the architecture provided in the given
    processor description file.

    :param processor_file: file containing the processor architecture
    :param program_file: file containing the program to simulate
    """
    with processor_file, program_file:
        ResultWriter.print_sim_res(_get_sim_res(processor_file, program_file))


@frozen
class _InstrPosition:
    """Instruction position."""

    def __str__(self) -> str:
        """
        :return: printable string of this instruction position
        """
        return f"{self._stalled}:{self._unit}"

    _unit: object

    _stalled: sim_services.sim_defs.StallState


@frozen
class _InstrFlight:
    """Instruction flight."""

    start_time: int

    stops: Iterable[_InstrPosition]


def _create_flight(instr_util: Mapping[int, _InstrPosition]) -> _InstrFlight:
    """Create an instruction flight from its utilization.

    :param instr_util: instruction utilization information
    """
    start_time = min(instr_util.keys())
    time_span = len(instr_util)
    return _InstrFlight(
        start_time,
        type_checking.map_ex(
            range(start_time, start_time + time_span),
            instr_util,
            _InstrPosition,
        ),
    )


class ResultWriter:
    """Simulation result writer."""

    @classmethod
    def print_sim_res(cls, sim_res: Collection[Collection[Any]]) -> None:
        """Print the simulation result.

        :param sim_res: simulation result to print
        """
        cls._print_tbl_hdr(sim_res)
        cls._print_tbl_data(enumerate(sim_res, 1))

    @staticmethod
    def _get_last_tick(sim_res: Iterable[Sized]) -> int:
        """Calculate the last clock cycle in the simulation.

        :param sim_res: simulation result
        """
        return max(map(len, sim_res), default=0)

    @classmethod
    def _get_ticks(cls, sim_res: Iterable[Sized]) -> range:
        """Retrieve the clock cycles.

        The method calculates the clock cycles necessary to run the
        whole simulation and returns an iterator over them.

        :param sim_res: simulation result
        """
        return range(1, cls._get_last_tick(sim_res) + 1)

    @classmethod
    def _print_res_row(cls, row_key: Any, res_row: Iterable[Any]) -> None:
        """Print the given simulation row.

        :param row_key: row key
        :param res_row: simulation row
        """
        cls._writer.writerow(more_itertools.prepend(row_key, res_row))

    @classmethod
    def _print_tbl_data(cls, sim_res: Iterable[Iterable[Any]]) -> None:
        """Print the simulation table rows.

        :param sim_res: simulation result
        """
        for row_idx, fields in sim_res:
            cls._print_res_row("I" + str(row_idx), fields)

    @classmethod
    def _print_tbl_hdr(cls, sim_res: Iterable[Sized]) -> None:
        """Print the simulation table header.

        :param sim_res: simulation result
        """
        cls._print_res_row("", cls._get_ticks(sim_res))

    _writer = csv.writer(sys.stdout, "excel-tab", lineterminator="\n")


def _cui_to_flights(
    cxuxi: Iterable[Iterable[Any]], instructions: int
) -> map[_InstrFlight]:
    """Convert a CxUxI utilization map to instruction flights.

    :param cxuxi: ClockxUnitxInstruction utilization map to convert
    :param instructions: total number of instructions
    """
    return _icu_to_flights(_cui_to_icu(cxuxi, instructions))


def _cui_to_icu(
    cxuxi: Iterable[Iterable[Any]], instructions: int
) -> list[dict[int, _InstrPosition]]:
    """Convert a CxUxI utilization map to IxCxU format.

    :param cxuxi: ClockxUnitxInstruction utilization map to convert
    :param instructions: total number of instructions
    """
    ixcxu: list[dict[int, _InstrPosition]] = list(
        more_itertools.repeatfunc(dict, instructions)
    )

    for cur_cp, uxi_util in cxuxi:
        _fill_cp_util(cur_cp, uxi_util.items(), ixcxu)

    return ixcxu


def _fill_cp_util(
    clock_pulse: int,
    cp_util: Iterable[Iterable[Iterable[InstrState]]],
    ixcxu: Sequence[MutableMapping[int, _InstrPosition]],
) -> None:
    """Fill the given clock utilization into the IxCxU map.

    :param clock_pulse: clock pulse
    :param cp_util: clock pulse utilization information
    :param ixcxu: InstructionxClockxUnit utilization map to fill
    """
    for unit, instr_lst in cp_util:
        _fill_instr_lst(clock_pulse, unit, instr_lst, ixcxu)


def _fill_instr_lst(
    clock_pulse: int,
    unit: object,
    instr_lst: Iterable[InstrState],
    ixcxu: Sequence[MutableMapping[int, _InstrPosition]],
) -> None:
    """Fill the given instructions into the IxCxU map.

    :param clock_pulse: clock pulse
    :param unit: unit currently executing the instructions
    :param instr_lst: instructions to fill
    :param ixcxu: InstructionxClockxUnit utilization map to fill
    """
    for instr in instr_lst:
        ixcxu[instr.instr][clock_pulse] = _InstrPosition(unit, instr.stalled)


def _get_flight_row(flight: _InstrFlight) -> list[str]:
    """Convert the given flight to a row.

    :param flight: flight to convert
    """
    return [
        *(itertools.repeat("", flight.start_time)),
        *(str(stop) for stop in flight.stops),
    ]


def _get_sim_res(
    processor_file: IO[str], program_file: Iterable[str]
) -> list[list[str]]:
    """Calculate the simulation result table.

    The function reads the program file and simulates its execution on
    the processor defined by the architecture provided in the given
    processor description file.

    :param processor_file: file containing the processor architecture
    :param program_file: file containing the program to simulate
    """
    proc_desc = hw_loading.read_processor(processor_file)
    prog = program_utils.read_program(program_file)
    compiled_prog = program_utils.compile_program(prog, proc_desc.isa)
    proc_spec = sim_services.HwSpec(proc_desc.processor)
    return _get_sim_rows(
        enumerate(sim_services.simulate(compiled_prog, proc_spec)), len(prog)
    )


def _get_sim_rows(
    sim_res: Iterable[Iterable[Any]], instructions: int
) -> list[list[str]]:
    """Calculate the simulation rows.

    :param sim_res: simulation result
    :param instructions: total number of instructions
    """
    flights = _cui_to_flights(sim_res, instructions)
    return [_get_flight_row(flight) for flight in flights]


def _icu_to_flights(
    ixcxu: Iterable[Mapping[int, _InstrPosition]],
) -> map[_InstrFlight]:
    """Convert a IxCxU utilization map to instruction flights.

    :param ixcxu: InstructionxClockxUnit utilization map to convert
    """
    return map(_create_flight, ixcxu)


if __name__ == "__main__":
    typer.run(main)
