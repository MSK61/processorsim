# -*- coding: utf-8 -*-

"""tests utilities"""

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
# file:         test_utils.py
#
# function:     testing utilities
#
# description:  auxiliary test utilities
#
# author:       Mohammed El-Afifi (ME)
#
# environment:  Visual Studio Code 1.151.1, python 3.14.11, Fedora
#               release 44 (Forty Four)
#
# notes:        This is a private program.
#
############################################################

from itertools import starmap
from os.path import join

import attr
import more_itertools
import test_env
import yaml

import container_utils
import processor_utils
import program_utils
import sim_services.sim_defs
import type_checking
from processor_utils import ProcessorDesc
from processor_utils.unit_services import LockInfo, UnitModel

TEST_DATA_DIR = join(test_env.TEST_DIR, "data")


def chk_error(verify_points, error):
    """Check the specifications of an error.

    The function checks the given verification points and that they're
    contained in the error message.

    :param verify_points: verification points to assess
    :param error: error to assess whose message
    """
    error = str(error)
    idx = -1

    for cur_point in verify_points:
        idx = cur_point.check(error, idx)


def chk_one_unit(proc_dir, proc_file):
    """Verify a single unit processor.

    :param proc_dir: directory containing the processor description file
    :param proc_file: processor description file
    """
    assert read_proc_file(proc_dir, proc_file) == ProcessorDesc(
        [],
        [],
        [UnitModel("full system", 1, {"ALU": False}, LockInfo(True, True))],
        [],
    )


def chk_two_units(proc_dir, proc_file):
    """Verify a two-unit processor.

    The function asserts the order and descriptions of units and links
    among them.

    :param proc_dir: directory containing the processor description file
    :param proc_file: processor description file
    """
    proc_desc = read_proc_file(proc_dir, proc_file)
    wr_lock = LockInfo(False, True)
    assert proc_desc == ProcessorDesc(
        [UnitModel("input", 1, {"ALU": False}, LockInfo(True, False))],
        [
            processor_utils.unit_services.FuncUnit(
                UnitModel("output", 1, {"ALU": False}, wr_lock),
                proc_desc.in_ports,
            )
        ],
        [],
        [],
    )


def chk_warn(tokens, warn_msg):
    """Verify tokens in a warning message.

    The method asserts that all tokens exist in the warning message.

    :param tokens: tokens to assess
    :param warn_msg: warning message
    """
    for token in tokens:
        assert token in warn_msg


def chk_warnings(tokens, warn_calls):
    """Verify tokens in the first warning message.

    The method asserts that all tokens exist in the first constructed
    warning message.

    :param tokens: tokens to assess
    :param warn_calls: warning function mock calls
    """
    assert warn_calls
    chk_warn(tokens, more_itertools.first(warn_calls).getMessage())


def compile_prog(prog_file, isa):
    """Compile a file using the given instruction set.

    :param prog_file: program file
    :param isa: instruction set
    """
    return program_utils.compile_program(read_prog_file(prog_file), isa)


def get_lists(elems):
    """Generate a list for each element.

    :param elems: elements to generate lists for
    """
    return ([cur_elem] for cur_elem in elems)


def get_util_info(util_records):
    """Create a utilization table.

    :param util_records: records to create the utilization table from
    """
    return [
        container_utils.BagValDict(
            {
                unit: starmap(sim_services.sim_defs.InstrState, state_params)
                for unit, state_params in inst_util
            }
        )
        for inst_util in util_records
    ]


def get_util_tbl(util_records):
    """Create a utilization table.

    :param util_records: records to create the utilization table from
    """
    return get_util_info(
        starmap(_get_util_rec, inst_util) for inst_util in util_records
    )


def read_isa_file(file_name, capabilities):
    """Read an instruction set file.

    :param file_name: instruction set file name
    :param capabilities: supported capabilities
    :return: instruction set mapping
    """
    test_dir = "ISA"
    return processor_utils.load_isa(
        _load_yaml(test_dir, file_name).items(), capabilities
    )


def read_proc_file(proc_dir, file_name):
    """Read a processor description file.

    :param proc_dir: directory containing the processor description file
    :param file_name: processor description file name
    :return: processor description
    """
    return processor_utils.load_proc_desc(_load_yaml(proc_dir, file_name))


def read_prog_file(file_name):
    """Read a program file.

    :param file_name: program file name
    :return: loaded program
    """
    with open(
        join(TEST_DATA_DIR, "programs", file_name), encoding="utf-8"
    ) as prog_file:
        return program_utils.read_program(prog_file)


@attr.frozen
class ValInStrCheck:
    """Verification point for checking a string contains a value."""

    def __init__(self, real_val, exp_val):
        """Create a verification point.

        The constructor asserts that the real and expected values match.

        :param real_val: actual value
        :param exp_val: expected value
        """
        assert real_val == exp_val
        type_checking.attrs_init(self, exp_val)

    def check(self, msg, start_index):
        """Check that the message contains the associated value.

        :param msg: message to be checked
        :param start_index: index to start searching after
        :return: index of the associated value in the given message
                 after the specified index
        """
        start_index = msg.find(str(self._value), start_index + 1)
        assert start_index >= 0
        return start_index

    _value: object


def _load_yaml(test_dir, file_name):
    """Read a test YAML file.

    :param test_dir: directory containing the YAML file
    :param file_name: YAML file name
    :return: loaded YAML object
    """
    with open(
        join(TEST_DATA_DIR, test_dir, file_name), encoding="utf-8"
    ) as test_file:
        return yaml.safe_load(test_file)


def _get_util_rec(unit, instr_indices):
    """Create a utilization record.

    :param unit: record unit
    :param instr_indices: indices of the record instructions
    :return: a record that encodes the given instruction indices as
             instruction state parameters.
    """
    return unit, get_lists(instr_indices)
