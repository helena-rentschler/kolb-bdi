import json
from collections import defaultdict
from pathlib import Path

from evaluation.session import SessionResult


def read_calls(log_path: Path) -> list[dict]:
    path = Path(log_path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def summarize_calls(calls: list[dict]) -> dict[str, dict]:
    """Por ponto de chamada: quantas, quanto tempo levaram, quantas precisaram de nova tentativa e quantas falharam."""
    by_point: dict[str, list[dict]] = defaultdict(list)
    for call in calls:
        by_point[call["call_point"]].append(call)
    return {
        point: {
            "calls": len(items),
            "latency_ms_total": sum(c["latency_ms"] for c in items),
            "latency_ms_max": max(c["latency_ms"] for c in items),
            "retried": sum(c["attempts"] > 1 for c in items),
            "failed": sum("error" in c for c in items),
        }
        for point, items in sorted(by_point.items())
    }


def calls_per_turn(calls: list[dict], result: SessionResult) -> dict[int, list[str]]:
    """Os pontos de chamada do tutor que cada mensagem do aluno provocou; o SIM fica de fora."""
    turn_of = {record.message_id: record.turn for record in result.turns}
    per_turn: dict[int, list[str]] = {record.turn: [] for record in result.turns}
    for call in calls:
        turn = turn_of.get(call["message_id"])
        if turn is not None and call["call_point"] != "SIM":
            per_turn[turn].append(call["call_point"])
    return per_turn


def build_report(log_path: Path, result: SessionResult) -> dict:
    """O relatório de uma execução: as métricas da sessão e o que o log JSONL diz das chamadas."""
    calls = read_calls(log_path)
    return {
        "student": {
            "subject": result.profile.subject,
            "misconception": result.profile.misconception,
            "style": result.profile.style.value,
        },
        "max_turns": result.max_turns,
        "ended_by": result.ended_by,
        "turns_run": max((r.turn for r in result.turns), default=0),
        "turns_to_resolution": result.turns_to_resolution,
        "turns_to_objective": result.turns_to_objective,
        "calls": summarize_calls(calls),
        "calls_per_turn": calls_per_turn(calls, result),
    }


def _turns(value: int | None) -> str:
    return "não alcançado" if value is None else str(value)


def render_markdown(report: dict) -> str:
    student = report["student"]
    lines = [
        "# Relatório da sessão simulada",
        "",
        f"- Assunto: {student['subject']}",
        f"- Equívoco plantado: {student['misconception']}",
        f"- Estilo do aluno: {student['style']}",
        f"- Turnos rodados: {report['turns_run']} de {report['max_turns']} (fim: {report['ended_by']})",
        f"- Turnos até o equívoco ser resolvido: {_turns(report['turns_to_resolution'])}",
        f"- Turnos até um objetivo ser cumprido: {_turns(report['turns_to_objective'])}",
        "",
        "## Chamadas ao LLM",
        "",
        "| Ponto | Chamadas | Latência total (ms) | Latência máxima (ms) | Com nova tentativa | Falhas |",
        "|---|---|---|---|---|---|",
    ]
    for point, row in report["calls"].items():
        lines.append(
            f"| {point} | {row['calls']} | {row['latency_ms_total']} | {row['latency_ms_max']} "
            f"| {row['retried']} | {row['failed']} |"
        )
    lines += ["", "## Chamadas do tutor por turno", ""]
    for turn, points in report["calls_per_turn"].items():
        lines.append(f"- Turno {turn}: {', '.join(points) or 'nenhuma'}")
    return "\n".join(lines) + "\n"


def write_report(log_path: Path, result: SessionResult, output_dir: Path) -> dict:
    """Grava `report.json` e `report.md` em `output_dir` e devolve o relatório."""
    report = build_report(log_path, result)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "report.md").write_text(render_markdown(report), encoding="utf-8")
    return report
