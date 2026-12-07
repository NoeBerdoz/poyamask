# Development

How the code is organised, and the commands we use every day. The README has the short version to get started.

## Project layout

```
.
├── pyproject.toml          the project, its dependencies, and the ruff and pytest settings
├── uv.lock                 the exact version of every dependency (do not edit by hand)
├── .python-version         the Python version (3.13)
├── params.yaml             the tracking experiment names and future pipeline parameters
├── dvc.yaml                the pipeline stages (comes with the first stage)
├── src/pii_pseudonymizer/     our code, as a Python package
├── tests/                  the tests, run by pytest
├── notebooks/              explorations, not used by the pipeline
├── data/                   the data, versioned with DVC, not with git
└── .github/workflows/      the checks that run on every pull request
```

## Why a package and not plain scripts

In the MLOps guide of homework 1, the code was a few scripts called directly: `python src/train.py data/prepared model`. Here the code is a package, `src/pii_pseudonymizer/`, and a stage runs it as a module: `uv run python -m pii_pseudonymizer.train data/prepared model`.

The reason is that our code is shared. The same pieces (the list of PII labels, the placeholders such as `<PERSON_1>`, the code that puts the real values back) are used by several pipeline stages, by the tests, by the notebooks and by the app. With a package, all of them write `from pii_pseudonymizer.labels import LABELS` and it works from any folder. With plain scripts, Python only finds the other files if you start it from the right folder, so the tests and the notebooks need path tricks.

What stays the same as in the guide: one file per stage (`prepare.py`, `train.py`, `evaluate.py`, ...), and each stage takes its input and output folders as arguments.

## Parameters

The experiment names are in `params.yaml` at the root. Keep credentials in the environment. As we add pipeline stages, each stage gets a section in the same file.

```yaml
prepare:
  seed: 42
  split: 0.2
train:
  lr: 0.0001
  epochs: 3
```

In `dvc.yaml`, each stage lists the sections it uses:

```yaml
stages:
  train:
    cmd: uv run python -m pii_pseudonymizer.train data/prepared model
    deps:
      - data/prepared
      - src/pii_pseudonymizer/train.py
    params:
      - train
    outs:
      - model
```

And the stage reads its section:

```python
train_params = yaml.safe_load(open("params.yaml"))["train"]
```

This gives us three things for free:

- `dvc repro` reruns a stage only when its code, its data or its parameters change.
- `dvc.lock` records the exact values used for each run.
- `dvc params diff main` shows the changed values in a pull request, next to `dvc metrics diff main`.

The file is at the root and named `params.yaml` because that is where DVC looks by default. Anywhere else, we would have to give its path in every stage and in every `dvc params` command.

## Data

The data never goes into git. `data/raw/` holds the datasets as downloaded, and `data/prepared/` the output of the `prepare` stage. Git only keeps the small `.dvc` files that point to the data by hash, the data itself lives in a bucket on Google Cloud Storage, `gs://tsm-machledata-anonymizer-dvc`. The remote is already configured in `.dvc/config`, and DVC comes with `uv sync` (it is a development dependency), so there is nothing to install.

One step per machine: DVC authenticates with Google's *Application Default Credentials*, which are separate from your `gcloud` CLI login, so log in once with our group account:

```sh
gcloud auth application-default login
```

Then get the data:

```sh
uv run dvc pull
```

On a fresh clone you need both halves: the `.dvc` files arrive with `git clone`, the data arrives with `dvc pull`. If `data/` stays empty, `uv run dvc status -c` compares your local cache with the remote and shows what is missing where.

## Dependencies

We use [uv](https://docs.astral.sh/uv/). `uv run <command>` runs a command inside the project's environment, so there is nothing to activate.

| Task | Command |
|---|---|
| Install or update the environment after a pull | `uv sync` |
| Add a library | `uv add transformers` |
| Add a tool only needed for development | `uv add --dev <name>` |
| Remove a library | `uv remove <name>` |

`uv add` and `uv remove` also update `uv.lock`. Commit both `pyproject.toml` and `uv.lock`.

The `tracking` group contains the lightweight MLflow client and PyYAML. Plain `uv sync` installs `dev`, `tracking` and `engine`. The `engine` group holds PyTorch (CPU only) and GLiNER2, which the app needs to run its detection model (issue #66). The backend's runtime dependencies are in `[project]`, and its Docker image installs no group, so it stays without PyTorch. The optional `mlflow-server` group is for running the server with Basic Auth. See [the MLflow setup](gcp-setup.md#mlflow-tracking-and-model-registry).

To install the server group locally, use a separate environment under the ignored `.venv/` directory:

```sh
UV_PROJECT_ENVIRONMENT=.venv/mlflow-server uv sync --locked --group mlflow-server
```

The two packages share files. If you installed the server in the default environment and then removed it, restore the client with `uv sync --locked --reinstall-package mlflow-skinny`.

### The baselines group

The off-the-shelf detectors of [baselines.md](baselines.md) (Presidio, GLiNER2-PII) need heavy libraries, so they live in a separate dependency group, `baselines`. To install it:

```sh
uv sync --group baselines
```

It downloads about 2.5 GB: PyTorch (CPU only), Transformers, Presidio, Hugging Face `datasets`, and the four large spaCy models for English, French, German and Italian (400 to 570 MB each). The environment then takes about 3.3 GB on disk. The first GLiNER2 run downloads the model from Hugging Face, 1.2 GB more. A plain `uv sync` removes the group again.

The default CI job uses the development dependencies. A job for changes to the quantization code, evaluation code, tests, dependencies or workflows installs `gliner2-tests` and checks the saved weights of a tiny model and the round trip of tiny GLiNER2 checkpoints. To run the PyTorch round trip by itself, install `quantization` and run `uv run pytest tests/test_quantization.py`. See [baselines.md](baselines.md#gliner2-int8) for the command to quantize a checkpoint.

## Checks

The same checks run on every pull request (`.github/workflows/ci.yml`). Run them before you push:

```sh
uv run ruff check        # lint
uv run ruff format       # format the code (CI only checks it)
uv run pytest            # tests
```

`uv run ruff check --fix` fixes most lint errors on its own.
