"""Generate local-only model receipts or recheck them offline using the standard library."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from analysis import summarize
from experiment import HERE, PLAN, canonical, check_call, fingerprint, load_json, require, schedule

EVIDENCE = HERE / "evidence"
LOCK = HERE / "lock.json"
SOURCES = ("../example.json", "../jobshop.py", "../oracle.py", "engine.py", "experiment.py", "analysis.py", "order_checks.py",
           "run.py", "plan.json", "mlx_worker.py", "notices.json", "check_notices.py")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def new(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


def read(path):
    return load_json(path.read_bytes())


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def hashes():
    return {k: digest(HERE / k) for k in SOURCES}


def locked(path):
    require(read(path)["sha256"] == hashes(), "The original experiment and dataset must match the lock.")
    return digest(path)


def weights(model):
    config = read(model / "config.json")
    require(config.get("model_type") == "qwen3" and config["num_hidden_layers"] == 40
            and config["hidden_size"] == 5120 and config["quantization"] ==
            {"bits": 4, "mode": "affine", "group_size": 64}, "Expected the four-bit local Qwen3-14B")
    files = [model / k for k in ("config.json", "tokenizer_config.json", "tokenizer.json",
                                 "chat_template.jinja", "generation_config.json")]
    files += sorted(model.glob("*.safetensors"))
    require(len(files) > 5, "Missing weights")
    return {path.name: digest(path) for path in files}


def isolated(home):
    return {"HOME": home, "TMPDIR": home, "PATH": "/usr/bin:/bin", "HF_HUB_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1", "LANG": "en_US.UTF-8", "HF_HOME": home,
            "PYTHONUTF8": "1", "TRANSFORMERS_OFFLINE": "1", "TOKENIZERS_PARALLELISM": "false"}


@contextmanager
def worker(python, model):
    with tempfile.TemporaryDirectory(prefix="notice-mlx-") as home:
        command = [str(python.absolute()), "-B", "-u", str(HERE / "mlx_worker.py"), str(model.resolve(strict=True))]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
                              env=isolated(home)) as process:
            def receive():
                line = process.stdout.readline()
                require(line, "Model worker exited before sending an output")
                return load_json(line)

            def infer(request):
                process.stdin.write(canonical(request) + "\n")
                process.stdin.flush()
                return receive()

            try:
                yield receive()["packages"], infer
            finally:
                process.stdin.close()
                if process.wait(timeout=90) != 0:
                    raise RuntimeError("Model worker did not finish successfully")


def generate(args):
    lock = locked(args.lock)
    dataset = read(HERE / "notices.json")
    args.output.mkdir(parents=True, exist_ok=False)
    identity = {"created": timestamp(), "model": PLAN["model"], "lock": lock,
                "weightsAndTokenizer": weights(args.model)}
    rows = []
    with worker(args.python, args.model) as (packages, infer):
        new(args.output / "manifest.json", {**identity, "inference": packages})
        with (args.output / "partial.txt").open("x", encoding="utf-8") as partial:
            for metadata, request in schedule(dataset):
                result = infer(request)
                require(set(metadata).isdisjoint(result), "Worker may not replace request identity")
                record = {**metadata, **result}
                check_call(record, metadata)
                rows.append(record)
                print(canonical(record), file=partial, flush=True)
                if len(rows) % 16 == 0:
                    print("Model calls:", len(rows), flush=True)
    require(lock == locked(args.lock) and weights(args.model) == identity["weightsAndTokenizer"],
            "Model or source changed while running")
    new(args.output / "generations.json", rows)
    new(args.output / "summary.json", report(args.output, dataset, rows))


def report(folder, dataset, rows):
    return {"manifestSha256": digest(folder / "manifest.json"),
            "generationsSha256": digest(folder / "generations.json"), **summarize(dataset, rows)}


def verify(folder=EVIDENCE, lock=LOCK):
    manifest = read(folder / "manifest.json")
    require(manifest["lock"] == locked(lock) and manifest["model"] == PLAN["model"], "Wrong provenance")
    identifiers = manifest["weightsAndTokenizer"]
    require({"tokenizer.json", "config.json", "chat_template.jinja"} <= set(identifiers)
            and any(k.endswith(".safetensors") for k in identifiers)
            and all(len(bytes.fromhex(v)) == 32 for v in identifiers.values())
            and {"mlx", "mlx-lm", "transformers"} <= set(manifest["inference"]), "Missing model identity")
    data = read(HERE / "notices.json")
    rows = read(folder / "generations.json")
    expected = read(folder / "summary.json")
    require(fingerprint(report(folder, data, rows)) == fingerprint(expected), "Release does not reproduce")
    return data, rows, expected


def verify_tokenizer(model):
    """Executed in the optional tokenizer environment. No model weights are loaded for inference."""
    from transformers import AutoTokenizer
    from hashlib import sha256

    tokenizer = AutoTokenizer.from_pretrained(model, local_files_only=True, trust_remote_code=False)
    for item in json.load(sys.stdin):
        inputs = item["inputs"]
        prompt = tokenizer.apply_chat_template(inputs["messages"], tools=inputs["tools"], tokenize=False,
                                               add_generation_prompt=True, enable_thinking=False)
        require(sha256(prompt.encode()).hexdigest() == item["sha256"]
                and len(tokenizer.encode(prompt, add_special_tokens=False)) == item["tokens"],
                "Archived token count or rendered prompt differs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--output", required=True, type=Path)
    render = commands.add_parser("check-inputs", help=argparse.SUPPRESS)
    render.add_argument("--model", type=Path, required=True)
    for mode in ("generate", "verify"):
        cmd = commands.add_parser(mode)
        cmd.add_argument("--lock", type=Path, default=LOCK)
        cmd.add_argument("--model", type=Path, required=mode == "generate")
        cmd.add_argument("--python", type=Path, required=mode == "generate")
        if mode == "generate":
            cmd.add_argument("--output", required=True, type=Path)
        else:
            cmd.add_argument("--folder", default=EVIDENCE, type=Path)
    args = parser.parse_args()
    if args.command == "freeze":
        list(schedule(read(HERE / "notices.json")))
        new(args.output, {"created": timestamp(), "sha256": hashes()})
        print(digest(args.output))
    elif args.command == "check-inputs":
        verify_tokenizer(args.model)
    elif args.command == "generate":
        generate(args)
    else:
        data, rows, summary = verify(args.folder, args.lock)
        if args.model:
            require(weights(args.model) == read(args.folder / "manifest.json")["weightsAndTokenizer"],
                    "Weights differ from study")
        if args.python:
            require(args.model, "Pass --model to verify tokenizer inputs")
            checks = [{"inputs": inputs, "sha256": r["promptSha256"], "tokens": r["inputTokens"]}
                      for (_, inputs), r in zip(schedule(data), rows, strict=True)]
            with tempfile.TemporaryDirectory(prefix="notice-tokens-") as home:
                subprocess.run([str(args.python.absolute()), "-B", str(HERE / "run.py"), "check-inputs",
                                "--model", str(args.model.resolve(strict=True))],
                               input=canonical(checks), encoding="utf-8", env=isolated(home), check=True)
            print("Local weights, prompt hashes and token counts match.")
        print(f"Verified {len(rows)} calls offline. Main exact sets under both letter orders:")
        for view in PLAN["test"]["views"]:
            data = summary["test"][view]
            print(view, data["bothOrdersExact"], "/", data["n"])


if __name__ == "__main__":
    main()
