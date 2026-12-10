"""Tela /debug: um quadro por agente com as chamadas ao LLM e, ao lado, os avisos do código.

Feita para quem testa o tutor acompanhar, numa segunda aba, por que cada fala saiu como saiu.
"""
from __future__ import annotations

from pathlib import Path

from nicegui import ui

from .trace import BOXES, AgentNotes, CallLogReader, agent_of, call_title, clock, pretty

POLL_SECONDS = 1.0


def build_debug_page(log_path: Path, start_offset: int, notes: AgentNotes) -> None:
    reader = CallLogReader(log_path, start_offset)
    notes_seen = 0

    with ui.column().classes("debug-root"):
        with ui.row().classes("debug-top"):
            ui.label("Por dentro do tutor").classes("debug-title")
            ui.label(
                "Cada quadro é um agente: abra uma chamada para ver o raciocínio do modelo, "
                "a resposta e o pedido. À direita, o que o código decidiu."
            ).classes("muted")
        with ui.row().classes("debug-body"):
            with ui.element("div").classes("debug-grid"):
                lists = {}
                for name in BOXES:
                    with ui.expansion(name, value=True).classes("card debug-box"):
                        with ui.scroll_area().classes("debug-scroll") as area:
                            lists[name] = (ui.column().classes("debug-list"), area)
            with ui.column().classes("card debug-notes"):
                ui.label("Logs do código").classes("card-title")
                with ui.scroll_area().classes("debug-notes-scroll") as notes_area:
                    notes_list = ui.column().classes("debug-list")

    def add_call(call: dict) -> None:
        column, area = lists.get(agent_of(call), lists["Orchestrator"])
        with column:
            with ui.expansion(call_title(call)).classes("debug-call" + (" error" if call.get("error") else "")):
                if call.get("thinking"):
                    ui.label("Raciocínio").classes("debug-label")
                    ui.label(call["thinking"]).classes("debug-pre thinking-text")
                ui.label("Resposta").classes("debug-label")
                ui.label(pretty(call.get("output"))).classes("debug-pre")
                if call.get("error"):
                    ui.label("Erro").classes("debug-label")
                    ui.label(call["error"]).classes("debug-pre")
                with ui.expansion("Pedido (prompt)").classes("debug-prompt"):
                    ui.label(call.get("input", "")).classes("debug-pre")
        area.scroll_to(percent=1.0)

    def tick() -> None:
        nonlocal notes_seen
        for call in reader.new_calls():
            add_call(call)
        new_notes, notes_seen = notes.since(notes_seen)
        if new_notes:
            with notes_list:
                for note in new_notes:
                    with ui.row().classes("debug-note"):
                        ui.label(clock(note.at)).classes("debug-time")
                        ui.label(note.agent).classes("debug-agent")
                        ui.label(note.text).classes("debug-note-text")
            notes_area.scroll_to(percent=1.0)

    tick()
    ui.timer(POLL_SECONDS, tick)
