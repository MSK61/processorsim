
# processorsim

A simulator for program execution on pipelined processors


## Badges

[![GitHub Actions Workflow Status](https://img.shields.io/github/actions/workflow/status/MSK61/processorsim/.github%2Fworkflows%2FCI.yml)](https://github.com/MSK61/processorsim/actions/workflows/CI.yml)
[![Coverage Status](https://coveralls.io/repos/github/MSK61/processorsim/badge.svg?branch=master)](https://coveralls.io/github/MSK61/processorsim?branch=master)
[![license](https://img.shields.io/github/license/MSK61/processorsim)](https://www.gnu.org/licenses/lgpl-3.0)
![Written in Python](https://img.shields.io/static/v1?label=&message=Python&color=3C78A9&logo=python&logoColor=FFFFFF)


## Requirements

Please refer to [pyproject.toml](pyproject.toml) for the list of dependency packages.


## Preparing the Development Environment

Create processorsim's development environment with uv.

```bash
  cd processorsim # local repo directory
  uv sync --locked --no-dev
```


## Running Tests

To run tests, run the following command(inside the local repo directory).

```bash
  yamlfmtDir="/path/to/yamlfmt/directory/" uv run --locked ./testLocal.sh
```

Make sure to set the environment variable `yamlfmtDir` appropriately.


## Documentation

To build the sphinx documentation project, run the following command(inside the local repo directory).

```bash
  modRootDir=$PWD uv run --locked sphinx-build docs "/desired/output/directory"
```


## Usage/Examples

Check the [examples](examples) directory for how to use the API. [tests/test_whole.py](tests/test_whole.py) on the other hand illustrates how to use [processor_sim.py](src/processor_sim.py) as a CLI driver to simulate program executions.

