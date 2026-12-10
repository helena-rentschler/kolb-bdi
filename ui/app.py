"""Interface do aluno em NiceGUI. Entrada: python -m ui.app [--port 8080] [--no-browser]

Uma sessão por processo: o MASPY roda numa thread e esta página lê o ambiente
a cada POLL_SECONDS, redesenhando só o que mudou.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nicegui import app, ui

from llm.call_log import DEFAULT_LOG_PATH
from llm.config import GROQ_MODEL, LLM_BACKEND, LLM_MODEL, make_llm

from .debug_page import build_debug_page
from .graph_view import graph_from_knowledge
from .session import ChatLine, Summary, TutorSession
from .recorder import start_recording
from .trace import AgentNotes, CallLogReader, end_of, install_agent_notes
from .trail import PHASE_NAMES, trail_chart, trail_from_tree

POLL_SECONDS = 0.5
RESPONSE_TIMEOUT = float(os.environ.get("TUTOR_RESPONSE_TIMEOUT", "90"))
"""Segundos sem resposta do tutor até os três pontinhos virarem aviso (o LLM local pode ser lento)."""

CSS = (Path(__file__).parent / "style.css").read_text(encoding="utf-8")
FONT = (
    '<link rel="stylesheet" '
    'href="https://fonts.googleapis.com/css2?family=Nunito:wght@400;600;700&display=swap">'
)
EMPTY_TRAIL = "Sua trilha aparece quando você disser o que quer aprender."
EMPTY_GRAPH = "O mapa do que você está aprendendo aparece aqui."
LATE_REPLY = "O tutor está demorando para responder. Você pode escrever de novo."
SKIP_HINT = "Pular este objetivo e seguir para o próximo"
SKIPPED_NOTE = "Você pulou este objetivo."

HOST = "127.0.0.1"
"""Só a máquina de quem testa: um aluno por vez."""

session: TutorSession | None = None
debug_source: tuple[int, AgentNotes] | None = None
"""Onde o log de chamadas estava quando a sessão abriu e as notas dos agentes, para /debug."""

_NOT_DRAWN = object()
"""Trilha ou grafo ainda não desenhados nesta aba (None já é um desenho: o vazio)."""


@dataclass
class _PageState:
    waiting_since: float | None = None
    waiting_after_id: int | None = None
    """Maior id de mensagem visto ao enviar; só fala do tutor depois dele encerra a espera."""
    input_enabled: bool = False
    thinking: ui.chat_message | None = None
    thinking_clock: ui.label | None = None
    trail: Any = _NOT_DRAWN
    graph: Any = _NOT_DRAWN


def thinking_time(seconds: float) -> str:
    """O tempo de espera do tutor em segundos inteiros, e em minutos a partir de 1 min."""
    total = int(seconds)
    if total < 60:
        return f"{total} s"
    minutes, rest = divmod(total, 60)
    return f"{minutes} min {rest} s" if rest else f"{minutes} min"


def ends_wait(line: ChatLine, waiting_after_id: int | None) -> bool:
    """Fala do tutor que libera o campo: qualquer uma sem espera, ou uma posterior ao envio."""
    if line.from_student:
        return False
    return waiting_after_id is None or line.id > waiting_after_id


def can_skip(input_enabled: bool, current_goal_id: str | None) -> bool:
    """Pular só vale com o campo livre e um Objetivo atual (sem ele o pedido é ignorado)."""
    return input_enabled and current_goal_id is not None


@ui.page("/")
def index() -> None:
    ui.add_head_html(FONT)
    ui.add_css(CSS)
    ui.page_title("Tutor")

    root = ui.column().classes("tutor-root")
    if session.stopped:
        with root:
            _end_screen(session.stop())
        return

    with root:
        with ui.row().classes("top"):
            ui.label("Tutor").classes("app-title")
            exit_button = ui.button("Sair").props("flat no-caps dense").classes("exit-button")
        with ui.expansion("Sua trilha", value=True).classes("card trail-menu"):
            with ui.row().classes("cycle-legend"):
                ui.label("Ciclo de Kolb:").classes("muted")
                for index, (phase, name) in enumerate(PHASE_NAMES.items()):
                    if index:
                        ui.label("→").classes("muted")
                    ui.label(phase).classes(f"phase-chip phase-{phase}").tooltip(name)
            trail_empty = ui.label(EMPTY_TRAIL).classes("placeholder")
            trail_view = ui.echart({}).classes("trail-chart")
            trail_view.visible = False
        with ui.row().classes("body"):
            with ui.column().classes("card chat"):
                with ui.scroll_area().classes("chat-scroll") as scroll:
                    chat_list = ui.column().classes("chat-list")
                with ui.row().classes("composer"):
                    box = ui.textarea(placeholder="Escreva aqui…").props(
                        "autogrow outlined rounded dense"
                    ).classes("grow")
                    skip_button = ui.button(icon="skip_next").props("flat round color=grey-7").classes(
                        "skip-button"
                    ).tooltip(SKIP_HINT)
                    send_button = ui.button(icon="send").props("unelevated color=cyan-8").classes(
                        "send-button"
                    )
            with ui.column().classes("side"):
                with ui.expansion("O que você está aprendendo", value=True).classes("card side-menu"):
                    graph_empty = ui.label(EMPTY_GRAPH).classes("placeholder")
                    chart = ui.echart({}).classes("graph-chart")
                    chart.visible = False
                with ui.expansion("Simulação", value=False).classes("card side-menu"):
                    ui.label("Em breve").classes("placeholder")

    shown: set[int] = set()
    sent_here: list[str] = []
    """Mensagens do aluno já desenhadas nesta aba antes de chegarem ao ambiente."""
    state = _PageState()

    def set_input(enabled: bool) -> None:
        state.input_enabled = enabled
        for element in (box, send_button):
            element.enable() if enabled else element.disable()
        update_skip(session.snapshot().current_goal_id)

    def update_skip(current_goal_id: str | None) -> None:
        enabled = can_skip(state.input_enabled, current_goal_id)
        if enabled != skip_button.enabled:
            skip_button.enable() if enabled else skip_button.disable()

    def add_bubble(text: str, from_student: bool, stamp: str | None = None) -> None:
        # O aluno fica à direita (sent), como em um app de mensagens.
        with chat_list:
            ui.chat_message(
                text=text, name=None if from_student else "Tutor", sent=from_student, stamp=stamp
            ).classes("msg student" if from_student else "msg tutor")
        scroll.scroll_to(percent=1.0)

    def stop_waiting() -> None:
        if state.thinking is not None:
            state.thinking.delete()
            state.thinking = None
            state.thinking_clock = None
        state.waiting_since = None
        state.waiting_after_id = None

    def start_waiting() -> None:
        """Três pontinhos até a próxima fala do tutor; o campo fica travado até lá."""
        with chat_list:
            with ui.chat_message(name="Tutor", sent=False).classes("msg tutor") as thinking:
                with ui.row().classes("thinking"):
                    ui.spinner("dots", size="md")
                    clock = ui.label("pensando… 0 s").classes("thinking-clock")
        scroll.scroll_to(percent=1.0)
        state.thinking = thinking
        state.thinking_clock = clock
        state.waiting_since = time.monotonic()
        state.waiting_after_id = max(shown, default=-1)
        set_input(False)

    def send() -> None:
        text = (box.value or "").strip()
        if not text or not box.enabled:
            return
        box.value = ""
        sent_here.append(text)
        add_bubble(text, from_student=True)
        start_waiting()
        session.send(text)

    def skip() -> None:
        if not can_skip(state.input_enabled, session.snapshot().current_goal_id):
            return
        with chat_list:
            ui.label(SKIPPED_NOTE).classes("skip-note")
        start_waiting()
        # O Orchestrator marca o atual como pulado (↷) e o Facilitator fala o próximo.
        session.skip()

    def show_end_screen(summary: Summary) -> None:
        timer.cancel()
        root.clear()
        with root:
            _end_screen(summary)

    def tick() -> None:
        if session.stopped:  # Sair em outra aba
            show_end_screen(session.stop())
            return
        snapshot = session.snapshot()

        tutor_spoke = False
        for line in snapshot.messages:
            if line.id in shown:
                continue
            shown.add(line.id)
            if line.from_student and sent_here and sent_here[0] == line.text:
                sent_here.pop(0)
                continue
            stamp = None
            if ends_wait(line, state.waiting_after_id):
                if state.waiting_since is not None:
                    stamp = f"pensou por {thinking_time(time.monotonic() - state.waiting_since)}"
                tutor_spoke = True
                stop_waiting()
            add_bubble(line.text, line.from_student, stamp)
        if tutor_spoke:
            set_input(True)
        else:
            update_skip(snapshot.current_goal_id)

        waiting_since = state.waiting_since
        if waiting_since is not None and state.thinking_clock is not None:
            state.thinking_clock.text = f"pensando… {thinking_time(time.monotonic() - waiting_since)}"
        if waiting_since is not None and time.monotonic() - waiting_since > RESPONSE_TIMEOUT:
            stop_waiting()
            with chat_list:
                ui.label(LATE_REPLY).classes("waiting-note")
            scroll.scroll_to(percent=1.0)
            set_input(True)

        # Árvore e grafo são vivos: se o MASPY os mudar no meio da leitura,
        # pula o desenho e o próximo tick tenta de novo.
        try:
            trail = trail_chart(trail_from_tree(snapshot.tree, snapshot.current_goal_id))
        except RuntimeError:
            trail = state.trail
        if trail != state.trail:
            state.trail = trail
            trail_empty.visible = trail is None
            trail_view.visible = trail is not None
            if trail is not None:
                trail_view.options.clear()
                trail_view.options.update(trail)
                trail_view.update()

        try:
            options = graph_from_knowledge(
                snapshot.graph, snapshot.current_goal, snapshot.misconceptions
            )
        except RuntimeError:
            options = state.graph
        if options != state.graph:
            state.graph = options
            graph_empty.visible = options is None
            chart.visible = options is not None
            if options is not None:
                chart.options.clear()
                chart.options.update(options)
                chart.update()

    box.on("keydown.enter.exact.prevent", send)
    send_button.on_click(send)
    skip_button.on_click(skip)
    set_input(False)  # até a boas-vindas chegar

    timer = ui.timer(POLL_SECONDS, tick)

    with ui.dialog() as confirm, ui.card().classes("card"):
        ui.label("Quer mesmo sair? A conversa não fica salva.").classes("end-line")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=confirm.close).props("flat no-caps")
            ui.button("Sair", on_click=lambda: leave()).props("unelevated no-caps color=red-7")

    def leave() -> None:
        confirm.close()
        show_end_screen(session.stop())
        ui.timer(1.5, app.shutdown, once=True)

    exit_button.on_click(confirm.open)
    session.ui_started()


def _end_screen(summary: Summary) -> None:
    def objectives(n: int) -> str:
        return f"{n} objetivo" if n == 1 else f"{n} objetivos"

    with ui.column().classes("card end"):
        ui.label("Sessão encerrada").classes("end-title")
        ui.label(f"Você cumpriu {objectives(summary.fulfilled)}.").classes("end-line")
        if summary.skipped:
            pulado = "pulado" if summary.skipped == 1 else "pulados"
            ui.label(f"{objectives(summary.skipped)} {pulado}.").classes("end-line muted")
        ui.label("Pode fechar esta aba.").classes("muted")


@ui.page("/debug")
def debug() -> None:
    ui.add_head_html(FONT)
    ui.add_css(CSS)
    ui.page_title("Tutor · por dentro")
    start_offset, notes = debug_source
    build_debug_page(DEFAULT_LOG_PATH, start_offset, notes)


def _run_info() -> dict:
    """O que identifica a execução gravada: modelo, flags e commit."""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5
        ).stdout.strip() or None
    except OSError:
        commit = None
    flags = ("TUTOR_LLM_SUBJECT", "TUTOR_LLM_THINK", "TUTOR_LLM_MODEL", "TUTOR_RESPONSE_TIMEOUT", "LLM_BACKEND")
    return {
        "inicio": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "modelo": GROQ_MODEL if LLM_BACKEND == "groq" else LLM_MODEL,
        "commit": commit,
        "flags": {name: os.environ.get(name) for name in flags},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Interface do aluno do tutor Kolb-BDI.")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--no-browser", action="store_true", help="não abre o navegador")
    args = parser.parse_args()

    global session, debug_source
    debug_source = (end_of(DEFAULT_LOG_PATH), install_agent_notes())
    print(f"[ui] backend LLM: {LLM_BACKEND}")
    session = TutorSession(make_llm(log_path=DEFAULT_LOG_PATH))
    stop_recording = start_recording(
        session.snapshot, CallLogReader(DEFAULT_LOG_PATH, debug_source[0]), debug_source[1], _run_info()
    )
    session.start()
    app.on_shutdown(session.stop)
    app.on_shutdown(stop_recording.set)
    ui.run(title="Tutor", host=HOST, port=args.port, reload=False, show=not args.no_browser)


if __name__ == "__main__":
    main()
