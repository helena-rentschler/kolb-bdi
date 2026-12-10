"""Roda uma sessão simulada contra o tutor com o modelo do Ollama.

    python -m evaluation.run --misconception "acha que 1/4 é maior que 1/2 porque 4 é maior que 2"

Cada execução cria uma pasta em `logs/runs/` com o log JSONL das chamadas e o relatório.
"""

import argparse
from datetime import datetime
from pathlib import Path

from evaluation.report import render_markdown, write_report
from evaluation.session import run_session
from evaluation.student import StudentProfile, StudentStyle
from llm.call_log import DEFAULT_LOG_PATH
from llm.config import GROQ_MODEL, LLM_MODEL
from llm.OllamaClient import OllamaClient


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--subject", default="fracoes")
    parser.add_argument("--intent", default="quero aprender frações")
    parser.add_argument("--misconception", required=True)
    parser.add_argument("--style", choices=[s.value for s in StudentStyle], default=StudentStyle.CONFIDENT_WRONG.value)
    parser.add_argument("--max-turns", type=int, default=12)
    parser.add_argument("--backend", choices=["ollama", "groq"], default="ollama")
    parser.add_argument("--model", default=None)
    parser.add_argument("--runs-dir", type=Path, default=DEFAULT_LOG_PATH.parent / "runs")
    args = parser.parse_args(argv)

    run_dir = args.runs_dir / datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = run_dir / "calls.jsonl"
    if args.backend == "ollama":
        llm = OllamaClient(model=args.model or LLM_MODEL, log_path=log_path)
    else:
        from llm.GroqClient import GroqClient  # só importa openai quando o Groq é usado

        llm = GroqClient(model=args.model or GROQ_MODEL, log_path=log_path)
    profile = StudentProfile(args.subject, args.intent, args.misconception, StudentStyle(args.style))

    result = run_session(profile, tutor_llm=llm, student_llm=llm, max_turns=args.max_turns)
    report = write_report(log_path, result, run_dir)
    print(render_markdown(report))
    print(f"Relatório e log em {run_dir}")


if __name__ == "__main__":
    main()
