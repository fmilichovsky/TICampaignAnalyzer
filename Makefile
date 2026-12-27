.DEFAULT_GOAL := check

# The environment is a target: any target that runs PYTHON brings .venv up to date first (see ENV_STAMP below).
# Callers can still override PYTHON, which skips that.
ifeq ($(OS),Windows_NT)
VENV_PYTHON := .venv/Scripts/python.exe
else
VENV_PYTHON := .venv/bin/python
endif
PYTHON ?= $(VENV_PYTHON)

# Run this tree's source whatever environment's editable install points elsewhere.
export PYTHONPATH := $(CURDIR)/src$(if $(PYTHONPATH),:$(PYTHONPATH))
SAMPLE_CAMPAIGNS ?=
TESTS ?=

.PHONY: install env format lint typecheck test update-goldens check docs samples samples-fast calibrate-open package-metrics runtime-metrics

# Override PYTHON when a particular interpreter is needed (Python 3.11 or newer).

# The interpreter that creates .venv: the first of these on PATH that is Python 3.11 or newer.
# Override BOOTSTRAP_PYTHON to force one (e.g. `make install BOOTSTRAP_PYTHON=python3.12`).
BOOTSTRAP_PYTHON ?= $(shell for p in python3 python python3.14 python3.13 python3.12 python3.11 py; do \
	if command -v $$p >/dev/null 2>&1 && $$p -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then echo $$p; break; fi; done)

# Written after each install; .venv is rebuilt when it is missing and reinstalled when pyproject.toml is newer.
ENV_STAMP := .venv/.install-stamp
# Empty when PYTHON is overridden: then .venv is never created or touched.
ENV_DEP := $(if $(filter file,$(origin PYTHON)),$(ENV_STAMP))

# Brings .venv up to date; does nothing, and prints nothing, when it is current.
env: $(ENV_DEP)

$(ENV_STAMP): pyproject.toml
	@"$(MAKE)" --no-print-directory install

install:
	@test -n "$(BOOTSTRAP_PYTHON)" || { echo "No Python 3.11+ found on PATH; install one or run: make install BOOTSTRAP_PYTHON=/path/to/python" >&2; exit 1; }
	@test -x "$(VENV_PYTHON)" || "$(BOOTSTRAP_PYTHON)" -m venv .venv
	$(VENV_PYTHON) -m pip install -e ".[dev]"
	@$(VENV_PYTHON) -c "import pathlib; pathlib.Path('$(ENV_STAMP)').touch()"

format: $(ENV_DEP)
	$(PYTHON) -m ruff format --check .

format-fix: $(ENV_DEP)
	$(PYTHON) -m ruff format .

lint: $(ENV_DEP)
	$(PYTHON) -m ruff check .

typecheck: $(ENV_DEP)
	$(PYTHON) -m mypy

test: $(ENV_DEP)
	$(PYTHON) -m pytest

# Rewrite the goldens from the current output: all of them, or those of the test paths in TESTS.
update-goldens: $(ENV_DEP)
	$(PYTHON) -m pytest --update-goldens $(TESTS)

check: format lint typecheck test

# Rewrite the generated regions of docs/commands/ from the CLI parser, the settings example's values, and the
# principles module from docs/calibration-principles.md; prints the reasons a raised principle revision made stale.
docs: $(ENV_DEP)
	$(PYTHON) -m tinarrative.reference_docs

# The tests that read the committed benchmark campaigns; see docs/testing.md.
# samples-fast: the short campaign only, for pull request CI and local agent runs.
# samples: every campaign (or SAMPLE_CAMPAIGNS), for pushes to main.
SAMPLES_FAST_CAMPAIGNS := protectorate-short

samples-fast: $(ENV_DEP)
	$(PYTHON) -m pytest -m samples --sample-campaigns "$(SAMPLES_FAST_CAMPAIGNS)"

samples: $(ENV_DEP)
	$(PYTHON) -m pytest -m samples --sample-campaigns "$(SAMPLE_CAMPAIGNS)"

# Serve the share calibration page until interrupted, without opening a browser; .claude/launch.json runs it.
calibrate-open: $(ENV_DEP)
	$(PYTHON) -m tinarrative.cli benchmark calibrate open --no-open

# Measure the LLM-bound packages of the benchmark samples with this tree; see benchmarks/README.md.
package-metrics: $(ENV_DEP)
	$(PYTHON) -m tinarrative.cli benchmark metrics measure --out build/package-metrics --label "$$(git rev-parse --short HEAD)"

# Time events on the benchmark samples with this tree; see benchmarks/README.md.
runtime-metrics: $(ENV_DEP)
	$(PYTHON) -m tinarrative.cli benchmark runtime measure --out build/runtime-metrics/runtime.json --label "$$(git rev-parse --short HEAD)"
	$(PYTHON) -m tinarrative.cli benchmark runtime report build/runtime-metrics/runtime.json --out build/runtime-metrics/report.md
