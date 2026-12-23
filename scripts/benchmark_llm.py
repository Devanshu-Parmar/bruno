#!/usr/bin/env python3
"""
BRUNO — LLM Benchmark Script
Tests your local LLM speed and capability.
"""

import sys
import time
import json

def main():
    print("\n╔══════════════════════════════════════════╗")
    print("║     🧠 BRUNO — LLM Benchmark            ║")
    print("╚══════════════════════════════════════════╝\n")

    try:
        import ollama
        print("✓ Ollama client imported")
    except ImportError:
        print("✗ Ollama not installed: pip install ollama")
        sys.exit(1)

    # ─── CHECK CONNECTION ───
    print("\n─── Checking Ollama Server ───\n")
    
    try:
        models = ollama.list()
        print("  ✓ Connected to Ollama")
        print(f"\n  Available models:")
        
        model_names = []
        for model in models.get('models', []):
            name = model.get('name', model.get('model', 'unknown'))
            size = model.get('size', 0)
            size_gb = size / (1024**3) if size else 0
            print(f"    • {name} ({size_gb:.1f} GB)")
            model_names.append(name)
        
        if not model_names:
            print("    (none found)")
            print("\n  Run: ollama pull llama3.1:8b")
            sys.exit(1)
            
    except Exception as e:
        print(f"  ✗ Cannot connect to Ollama: {e}")
        print("  Make sure Ollama is running: ollama serve")
        sys.exit(1)

    # ─── SELECT MODEL ───
    # Try to use llama3.1:8b, fallback to first available
    test_model = None
    preferred = ['llama3.1:8b', 'llama3.2:3b', 'llama3:8b', 'mistral:7b']
    
    for pref in preferred:
        if pref in model_names:
            test_model = pref
            break
    
    if not test_model:
        test_model = model_names[0]
    
    print(f"\n  Testing model: {test_model}")

    # ─── BENCHMARK TESTS ───
    tests = [
        {
            "name": "Simple Response",
            "prompt": "Say hello in exactly one sentence.",
            "max_tokens": 50,
        },
        {
            "name": "Reasoning",
            "prompt": "What is 47 * 23? Show your work briefly.",
            "max_tokens": 100,
        },
        {
            "name": "Intent Classification",
            "prompt": (
                'Classify the intent of this text into one category '
                '(weather, email, calendar, reminder, general): '
                '"What\'s the weather like today?" '
                'Reply with just the category name.'
            ),
            "max_tokens": 20,
        },
        {
            "name": "Tool Selection",
            "prompt": (
                "You are an AI assistant with these tools: "
                "weather_tool, gmail_tool, calendar_tool, reminder_tool. "
                "User says: 'Send an email to John about the meeting.' "
                "Which tool should be used? Reply with just the tool name."
            ),
            "max_tokens": 30,
        },
        {
            "name": "Conversational Response",
            "prompt": (
                "You are Bruno, a helpful personal AI assistant. "
                "Be concise and natural. "
                "User: How's the weather looking for a trip to Goa this weekend?"
            ),
            "max_tokens": 150,
        },
    ]

    print("\n─── Running Benchmarks ───\n")
    
    results = []
    
    for i, test in enumerate(tests, 1):
        print(f"  [{i}/{len(tests)}] {test['name']}...", end="", flush=True)
        
        start_time = time.time()
        token_count = 0
        response_text = ""
        first_token_time = None
        
        try:
            stream = ollama.chat(
                model=test_model,
                messages=[{"role": "user", "content": test["prompt"]}],
                stream=True,
                options={
                    "num_predict": test["max_tokens"],
                    "temperature": 0.7,
                }
            )
            
            for chunk in stream:
                if first_token_time is None:
                    first_token_time = time.time()
                
                token_text = chunk.get("message", {}).get("content", "")
                response_text += token_text
                token_count += 1
            
            end_time = time.time()
            
            total_time = end_time - start_time
            ttft = (first_token_time - start_time) if first_token_time else total_time
            tps = token_count / total_time if total_time > 0 else 0
            
            result = {
                "name": test["name"],
                "total_time": total_time,
                "ttft": ttft,
                "tokens": token_count,
                "tps": tps,
                "response": response_text.strip()[:100],
            }
            results.append(result)
            
            print(f" {total_time:.1f}s | {tps:.1f} tok/s | TTFT: {ttft:.2f}s")
            print(f"       → {response_text.strip()[:80]}...")
            
        except Exception as e:
            print(f" FAILED: {e}")
            results.append({"name": test["name"], "error": str(e)})

    # ─── SUMMARY ───
    print("\n─── Benchmark Summary ───\n")
    
    successful = [r for r in results if "error" not in r]
    
    if successful:
        avg_tps = sum(r["tps"] for r in successful) / len(successful)
        avg_ttft = sum(r["ttft"] for r in successful) / len(successful)
        avg_time = sum(r["total_time"] for r in successful) / len(successful)
        
        print(f"  Model:              {test_model}")
        print(f"  Tests passed:       {len(successful)}/{len(tests)}")
        print(f"  Avg tokens/sec:     {avg_tps:.1f}")
        print(f"  Avg time-to-first:  {avg_ttft:.2f}s")
        print(f"  Avg total time:     {avg_time:.2f}s")
        
        print("\n─── Rating ───\n")
        
        if avg_tps >= 20:
            print("  🟢 EXCELLENT — Bruno will feel very responsive")
        elif avg_tps >= 10:
            print("  🟡 GOOD — Bruno will work well")
        elif avg_tps >= 5:
            print("  🟠 FAIR — Bruno will work but may feel slow")
        else:
            print("  🔴 SLOW — Consider a smaller model (llama3.2:3b)")
            print(f"       Run: ollama pull llama3.2:3b")
    
    print("\n✅ Benchmark complete!\n")


if __name__ == "__main__":
    main()