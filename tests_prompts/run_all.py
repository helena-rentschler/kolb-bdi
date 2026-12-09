"""python -m tests_prompts.run_all --backend groq"""
import subprocess, sys, argparse

TODOS = ["tracker", "fulfilment", "reinforcement_fulfilment",
         "lacuna", "free_facilitator"]

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--backend", default="ollama")
    p.add_argument("--model", default=None)
    p.add_argument("--only", default=None)
    args = p.parse_args()
    alvos = args.only.split(",") if args.only else TODOS
    falhas = 0
    for nome in alvos:
        cmd = [sys.executable, "-m", f"tests_prompts.run_{nome}", "--backend", args.backend]
        if args.model: cmd += ["--model", args.model]
        print(f"\n{'#'*70}\n# {nome}\n{'#'*70}")
        if subprocess.run(cmd).returncode != 0:
            falhas += 1
    print(f"\n{len(alvos)-falhas}/{len(alvos)} passaram")
    sys.exit(1 if falhas else 0)