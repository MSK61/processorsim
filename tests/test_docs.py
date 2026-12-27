#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""tests documentation generation"""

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
# file:         test_docs.py
#
# function:     documentation generation tests
#
# description:  tests generating documentation using sphinx
#
# author:       Mohammed El-Afifi (ME)
#
# environment:  Visual Studio Code 1.151.1, python 3.14.11, Fedora
#               release 44 (Forty Four)
#
# notes:        This is a private program.
#
############################################################

import os.path
import shutil
from os.path import join

import pytest
import test_env

pytest_plugins = "sphinx.testing.fixtures"


class TestDocGen:
    """Test case for generating documentation."""

    def test_gen(self, make_app, monkeypatch, tmp_path):
        """Test generating documentation using sphinx.

        :param make_app: sphinx app factory fixture
        :param monkeypatch: environment variables fixture
        :param tmp_path: documentation project directory fixture
        """
        mod_root_dir = join(test_env.TEST_DIR, os.path.pardir)

        # Set up the documentation project directory.
        for cur_file in ["conf.py", "index.rst"]:
            shutil.copy(join(mod_root_dir, "docs", cur_file), tmp_path)

        monkeypatch.setenv("modRootDir", mod_root_dir)
        make_app(
            "dummy",
            tmp_path,
            confoverrides={
                "apidoc_include_private": True,
                "autodoc_default_options": {"private-members": True},
            },
            exception_on_warning=True,
        ).build()


def main():
    """entry point for running test in this module"""
    pytest.main([__file__])


if __name__ == "__main__":
    main()
