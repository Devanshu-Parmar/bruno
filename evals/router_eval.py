"""Intent-routing evaluation.

Runs every labelled request in router_cases.jsonl through the router and reports accuracy,
which layer answered (rule or LLM) and every miss.

    python evals/router_eval.py            # rules only, no model needed
    python evals/router_eval.py --llm      # rules first, local LLM for what they miss (needs Ollama)
"""

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from core.router import Router  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", action="store_true", help="let the local LLM answer what the rules miss")
    args = parser.parse_args()

    model = None
    if args.llm:
        from core.llm.model_manager import ModelManager

        model = ModelManager()
        if not model.is_available:
            sys.exit("No local model found. Start Ollama and pull llama3.1:8b.")

    lines = (Path(__file__).parent / "router_cases.jsonl").read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    router = Router(model_manager=model)
    layers, misses, unanswered = Counter(), [], 0

    started = time.perf_counter()
    for case in cases:
        got = router.classify(case["text"], use_llm_fallback=args.llm)
        layers[got["method"]] += 1
        if got["intent"] != case["intent"]:
            misses.append((case["text"], case["intent"], got["intent"], got["method"]))
            unanswered += got["method"] == "default"
    took = time.perf_counter() - started

    right = len(cases) - len(misses)
    print(f"accuracy  {right}/{len(cases)} ({100 * right / len(cases):.0f}%)")
    print(f"misses    {len(misses)}, of which {unanswered} had no matching rule")
    print(f"layers    {dict(layers)}")
    print(f"time      {1000 * took / len(cases):.2f} ms per request")
    for text, want, got, method in misses:
        print(f"  MISS  {text!r}: wanted {want}, got {got} ({method})")


if __name__ == "__main__":
    main()
