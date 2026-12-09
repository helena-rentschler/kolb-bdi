"""Interface do aluno em NiceGUI. Entrada: python -m ui.app [--port 8080] [--no-browser]

Uma sessão por processo: o MASPY roda numa thread e esta página lê o ambiente
a cada POLL_SECONDS, redesenhando só o que mudou.
"""
from __future__ import annotations

import argparse
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nicegui import app, ui

from llm.call_log import DEFAULT_LOG_PATH
from llm.config import LLM_BACKEND, make_llm

from .graph_view import graph_from_knowledge
from .session import ChatLine, Summary, TutorSession
from .trail import Trail, trail_from_tree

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

HOST = "127.0.0.1"
"""Só a máquina de quem testa: um aluno por vez."""

session: TutorSession | None = None

_NOT_DRAWN = object()
"""Trilha ou grafo ainda não desenhados nesta aba (None já é um desenho: o vazio)."""


@dataclass
class _PageState:
    waiting_since: float | None = None
    waiting_after_id: int | None = None
    """Maior id de mensagem visto ao enviar; só fala do tutor depois dele encerra a espera."""
    thinking: ui.chat_message | None = None
    trail: Any = _NOT_DRAWN
    graph: Any = _NOT_DRAWN


def ends_wait(line: ChatLine, waiting_after_id: int | None) -> bool:
    """Fala do tutor que libera o campo: qualquer uma sem espera, ou uma posterior ao envio."""
    if line.from_student:
        return False
    return waiting_after_id is None or line.id > waiting_after_id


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
            trail_box = ui.column().classes("trail")
            exit_button = ui.button("Sair").props("flat no-caps dense").classes("exit-button")
        with ui.row().classes("body"):
            with ui.column().classes("card chat"):
                with ui.scroll_area().classes("chat-scroll") as scroll:
                    chat_list = ui.column().classes("chat-list")
                with ui.row().classes("composer"):
                    box = ui.textarea(placeholder="Escreva aqui…").props(
                        "autogrow outlined rounded dense"
                    ).classes("grow")
                    send_button = ui.button(icon="send").props("unelevated color=cyan-8").classes(
                        "send-button"
                    )
            with ui.column().classes("side"):
                with ui.column().classes("card graph-card"):
                    ui.label("O que você está aprendendo").classes("card-title")
                    graph_empty = ui.label(EMPTY_GRAPH).classes("placeholder")
                    chart = ui.echart({}).classes("graph-chart")
                    chart.visible = False
                with ui.column().classes("card sim-card"):
                    ui.label("Simulação").classes("card-title")
                    ui.label("Em breve").classes("placeholder")

    shown: set[int] = set()
    sent_here: list[str] = []
    """Mensagens do aluno já desenhadas nesta aba antes de chegarem ao ambiente."""
    state = _PageState()

    def set_input(enabled: bool) -> None:
        for element in (box, send_button):
            element.enable() if enabled else element.disable()

    def add_bubble(text: str, from_student: bool) -> None:
        with chat_list:
            ui.chat_message(
                text=text, name=None if from_student else "Tutor", sent=not from_student
            ).classes("msg student" if from_student else "msg tutor")
        scroll.scroll_to(percent=1.0)

    def stop_waiting() -> None:
        if state.thinking is not None:
            state.thinking.delete()
            state.thinking = None
        state.waiting_since = None
        state.waiting_after_id = None

    def send() -> None:
        text = (box.value or "").strip()
        if not text or not box.enabled:
            return
        box.value = ""
        sent_here.append(text)
        add_bubble(text, from_student=True)
        with chat_list:
            with ui.chat_message(name="Tutor", sent=True).classes("msg tutor") as thinking:
                ui.spinner("dots", size="md")
        scroll.scroll_to(percent=1.0)
        state.thinking = thinking
        state.waiting_since = time.monotonic()
        state.waiting_after_id = max(shown, default=-1)
        set_input(False)
        session.send(text)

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
            if ends_wait(line, state.waiting_after_id):
                tutor_spoke = True
                stop_waiting()
            add_bubble(line.text, line.from_student)
        if tutor_spoke:
            set_input(True)

        waiting_since = state.waiting_since
        if waiting_since is not None and time.monotonic() - waiting_since > RESPONSE_TIMEOUT:
            stop_waiting()
            with chat_list:
                ui.label(LATE_REPLY).classes("waiting-note")
            scroll.scroll_to(percent=1.0)
            set_input(True)

        # Árvore e grafo são vivos: se o MASPY os mudar no meio da leitura,
        # pula o desenho e o próximo tick tenta de novo.
        try:
            trail = trail_from_tree(snapshot.tree, snapshot.current_goal_id)
        except RuntimeError:
            trail = state.trail
        if trail != state.trail:
            state.trail = trail
            _draw_trail(trail_box, trail)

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


def _draw_trail(container: ui.column, trail: Trail | None) -> None:
    container.clear()
    with container:
        if trail is None:
            ui.label(EMPTY_TRAIL).classes("muted")
            return
        ui.label(trail.parent).classes("trail-parent")
        with ui.row().classes("trail-row"):
            for index, pill in enumerate(trail.pills):
                if index:
                    ui.label("→").classes("trail-arrow")
                with ui.column().classes("trail-slot"):
                    _draw_pill(pill)
                    for branch in _branches(pill):
                        _draw_pill(branch, branch=True)


def _branches(pill):
    for branch in pill.branches:
        yield branch
        yield from _branches(branch)


def _draw_pill(pill, branch: bool = False) -> None:
    mark = {"fulfilled": "✓ ", "skipped": "↷ "}.get(pill.status, "")
    text = f"↳ {pill.kind_name}: {pill.text}" if branch and pill.kind_name else pill.text
    classes = f"pill phase-{pill.phase} status-{pill.status}"
    if pill.current:
        classes += " current"
    if branch:
        classes += " branch"
    ui.label(mark + text).classes(classes).tooltip(pill.phase_name)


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


def main() -> None:
    parser = argparse.ArgumentParser(description="Interface do aluno do tutor Kolb-BDI.")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--no-browser", action="store_true", help="não abre o navegador")
    args = parser.parse_args()

    global session
    print(f"[ui] backend LLM: {LLM_BACKEND}")
    session = TutorSession(make_llm(log_path=DEFAULT_LOG_PATH))
    session.start()
    app.on_shutdown(session.stop)
    ui.run(title="Tutor", host=HOST, port=args.port, reload=False, show=not args.no_browser)


if __name__ == "__main__":
    main()
