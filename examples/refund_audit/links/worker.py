"""Start only local model workers, with a temporary cache and no network configuration."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
import tempfile

from collect import canonical, loads, require
from links.methods import HERE
from visible.run_visible import mlx, provenance, weights_match


@contextmanager
def local(model: Path, python: Path, *, menu=False):
    require(weights_match(model), "Use the same local model weights and tokenizer")
    expected = provenance()["model"]["inference"]
    if menu:
        with _menu(python, model) as (packages, infer):
            require(expected == packages, "Unexpected inference environment")
            yield infer
    else:
        with mlx.worker(python, model) as (packages, infer):
            require(expected == packages, "Unexpected inference environment")
            yield infer
    require(weights_match(model), "Model files changed")


@contextmanager
def _menu(python, model):
    with tempfile.TemporaryDirectory(prefix="refund-menu-") as home:
        command = [str(python.absolute()), "-B", "-u", str(HERE / "menu_worker.py"),
                   str(model.resolve(strict=True))]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              encoding="utf-8", env=mlx.isolated(home)) as process:
            def infer(query, *, shared=True):
                payload = canonical({"query": query, "shared": shared})
                process.stdin.write(payload + "\n")
                process.stdin.flush()
                return loads(process.stdout.readline())
            try:
                yield loads(process.stdout.readline())["packages"], infer
            finally:
                process.stdin.close()
                if process.wait(timeout=90):
                    raise RuntimeError("Local model worker stopped unexpectedly")
