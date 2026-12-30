"""MLX worker for independent multiple-choice questions on one shared reply.

The answer to one question never enters the context of another. Cache sharing
ends at the common token prefix, which may be shorter than the string prefix.
"""
from hashlib import sha256
from importlib.metadata import version
from itertools import takewhile
import json
from pathlib import Path
import sys
from time import perf_counter


def send(row):
    print(json.dumps(row, ensure_ascii=False, allow_nan=False), flush=True)


def encode(tokenizer, query):
    def tokenize(text):
        return tokenizer.encode(text, add_special_tokens=False)

    menu_ids = [tokenize(letter) for letter in query["choices"]]
    if any(len(ids) != 1 for ids in menu_ids) or len({ids[0] for ids in menu_ids}) != len(menu_ids):
        raise ValueError("Each choice needs a distinct single token")
    prompts, tokens = [], []
    for question in query["targets"]:
        messages = [{"role": "system", "content": query["system"]},
                    {"role": "user", "content": query["data"] + "\n" + question}]
        prompt = tokenizer.apply_chat_template(messages, tools=[], tokenize=False,
                                                add_generation_prompt=True, enable_thinking=False)
        if not prompt.endswith("<think>\n\n</think>\n\n"):
            raise ValueError("Unexpected chat template")
        prompts.append(sha256(prompt.encode()).hexdigest())
        tokens.append(tokenize(prompt))
    return [ids[0] for ids in menu_ids], prompts, tokens


def ask(model, tokenizer, query, shared=True):
    import mlx.core as mx
    from mlx_lm.models.cache import make_prompt_cache, trim_prompt_cache

    labels, prompts, sequences = encode(tokenizer, query)
    length = 0
    if shared and len(sequences) > 1:
        common = takewhile(lambda seq: len(set(seq)) == 1, zip(*sequences))
        length = min(sum(1 for _ in common), min(map(len, sequences)) - 1)

    begin = perf_counter()
    cache = make_prompt_cache(model)
    if length:
        model(mx.array([sequences[0][:length]]), cache=cache)
        mx.eval([kv.state for kv in cache])
    scores, free = [], []
    for seq in sequences:
        suffix = seq[length:]
        logits = model(mx.array([suffix]), cache=cache)[0, -1]
        chosen = logits[mx.array(labels)].astype(mx.float32)
        top = mx.argmax(logits)
        mx.eval(chosen, top)
        scores.append(chosen.tolist())
        free.append(int(top.item()) in labels)
        if trim_prompt_cache(cache, len(suffix)) != len(suffix) or any(k.offset != length for k in cache):
            raise RuntimeError("The suffix cache could not be discarded")
    return {"promptSha256": prompts, "inputTokens": list(map(len, sequences)), "shared": length,
            "scores": scores, "topInMenu": free,
            "inferenceMs": round(1000 * (perf_counter() - begin))}


def main():
    from mlx_lm import load
    model, tokenizer = load(str(Path(sys.argv[1]).resolve(strict=True)),
                            tokenizer_config={"local_files_only": True})
    send({"packages": {name: version(name) for name in
                       ("mlx", "mlx-lm", "transformers", "tokenizers", "jinja2")}})
    for line in sys.stdin:
        req = json.loads(line)
        send(ask(model, tokenizer, req["query"], shared=req["shared"]))


if __name__ == "__main__":
    main()
