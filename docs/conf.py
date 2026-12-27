# -*- coding: utf-8 -*-

"""sphinx configuration"""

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
# file:         conf.py
#
# function:     sphinx configuration
#
# description:  sphinx configuration settings
#
# author:       Mohammed El-Afifi (ME)
#
# environment:  Visual Studio Code 1.151.1, python 3.14.11, Fedora
#               release 44 (Forty Four)
#
# notes:        This is a private program.
#
############################################################
# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import os
import os.path
import sys

_MOD_DIRS = ["src", "tests"]
_MOD_ROOT_VAR = "modRootDir"

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = "processorsim"
copyright = "2026, Mohammed El-Afifi"
author = "Mohammed El-Afifi"

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.apidoc",
    "sphinx.ext.viewcode",
    "sphinx.ext.todo",
]

exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

language = "en"

# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = "alabaster"

# -- Options for autodoc extension -------------------------------------------

# Put type hints in the description/Parameters section instead of the
# signature
autodoc_typehints = "description"

# -- Options for apidoc extension --------------------------------------------

apidoc_modules = []
apidoc_separate_modules = True
apidoc_module_first = True

# -- Options for todo extension ----------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/extensions/todo.html#configuration

todo_include_todos = True

for cur_mod_dir in _MOD_DIRS:
    doc_mod = os.path.join(os.environ[_MOD_ROOT_VAR], cur_mod_dir)
    apidoc_modules.append({"path": doc_mod, "destination": cur_mod_dir})
    sys.path.append(doc_mod)
