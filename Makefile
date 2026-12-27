.DEFAULT_GOAL := check

# The environment is a target: any target that runs PYTHON brings .venv up to date first (see ENV_STAMP below).
# Callers can still override PYTHON, which skips that.
# BOOTSTRAP_PYTHON selects a Python 3.11+ executable for creating the environment.
ifeq ($(OS),Windows_NT)
# A Git installation may put sh.exe on PATH even for native Windows builds.
SHELL := cmd.exe
VENV_PYTHON := .venv/Scripts/python.exe
PATH_SEPARATOR := ;
BOOTSTRAP_PYTHON ?= $(if $(shell where.exe py.exe),py,python)
else
VENV_PYTHON := .venv/bin/python
PATH_SEPARATOR := :
BOOTSTRAP_PYTHON ?= $(shell for p in python3 python python3.14 python3.13 python3.12 python3.11 py; do \
	if command -v $$p >/dev/null 2>&1 && $$p -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then echo $$p; break; fi; done)
endif
PYTHON ?= $(VENV_PYTHON)

# Run this tree's source whatever environment's editable install points elsewhere.
export PYTHONUTF8 := 1
export PYTHONPATH := $(CURDIR)/src$(if $(PYTHONPATH),$(PATH_SEPARATOR)$(PYTHONPATH))
SAMPLE_CAMPAIGNS ?=
TESTS ?=

.PHONY: install env format format-fix lint typecheck test update-goldens check docs samples samples-fast calibrate-open package-metrics runtime-metrics

# Written after each install; .venv is rebuilt when it is missing and reinstalled when pyproject.toml is newer.
ENV_STAMP := .venv/.install-stamp
# Empty when PYTHON is overridden: then .venv is never created or touched.
ENV_DEP := $(if $(filter file,$(origin PYTHON)),$(ENV_STAMP))

# Brings .venv up to date; does nothing, and prints nothing, when it is current.
env: $(ENV_DEP)

# A missing interpreter invalidates even a recent stamp (for example after switching hosts).
ifeq ($(wildcard $(VENV_PYTHON)),)
.PHONY: $(ENV_STAMP)
endif

install: $(ENV_STAMP)
ifneq ($(filter install,$(MAKECMDGOALS)),)
.PHONY: $(ENV_STAMP)
endif

$(ENV_STAMP): pyproject.toml
ifeq ($(wildcard $(VENV_PYTHON)),)
	@"$(BOOTSTRAP_PYTHON)" -m venv .venv
endif
	"$(VENV_PYTHON)" -m pip install -e ".[dev]"
	@"$(VENV_PYTHON)" -c "import pathlib; pathlib.Path('$(ENV_STAMP)').touch()"

format: $(ENV_DEP)
	"$(PYTHON)" -m ruff format --check .

format-fix: $(ENV_DEP)
	"$(PYTHON)" -m ruff format .

lint: $(ENV_DEP)
	"$(PYTHON)" -m ruff check .

typecheck: $(ENV_DEP)
	"$(PYTHON)" -m mypy

test: $(ENV_DEP)
	"$(PYTHON)" -m pytest

# Rewrite the goldens from the current output: all of them, or those of the test paths in TESTS.
update-goldens: $(ENV_DEP)
	"$(PYTHON)" -m pytest --update-goldens $(TESTS)

check: format lint typecheck test

# Rewrite the generated regions of docs/commands/ from the CLI parser, the settings example's values, and the
# principles module from docs/calibration-principles.md; prints the reasons a raised principle revision made stale.
docs: $(ENV_DEP)
	"$(PYTHON)" -m tinarrative.reference_docs

# The tests that read the committed benchmark campaigns; see docs/testing.md.
# samples-fast: the short campaign only, for pull request CI and local agent runs.
# samples: every campaign (or SAMPLE_CAMPAIGNS), for pushes to main.
SAMPLES_FAST_CAMPAIGNS := protectorate-short

samples-fast: $(ENV_DEP)
	"$(PYTHON)" -m pytest -m samples --sample-campaigns "$(SAMPLES_FAST_CAMPAIGNS)"

samples: $(ENV_DEP)
	"$(PYTHON)" -m pytest -m samples --sample-campaigns "$(SAMPLE_CAMPAIGNS)"

# Serve the share calibration page until interrupted, without opening a browser; .claude/launch.json runs it.
calibrate-open: $(ENV_DEP)
	"$(PYTHON)" -m tinarrative.cli benchmark calibrate open --no-open

# Measure the LLM-bound packages of the benchmark samples with this tree; see benchmarks/README.md.
package-metrics: $(ENV_DEP)
	"$(PYTHON)" -m tinarrative.cli benchmark metrics measure --out build/package-metrics --label "$(shell git rev-parse --short HEAD)"

# Time events on the benchmark samples with this tree; see benchmarks/README.md.
runtime-metrics: $(ENV_DEP)
	"$(PYTHON)" -m tinarrative.cli benchmark runtime measure --out build/runtime-metrics/runtime.json --label "$(shell git rev-parse --short HEAD)"
	"$(PYTHON)" -m tinarrative.cli benchmark runtime report build/runtime-metrics/runtime.json --out build/runtime-metrics/report.md
