"""Harness dos testes de prompt. Suporta Gemini, Groq e Ollama local.

Uso:
    python -m tests_prompts.run_tracker --backend groq
    python -m tests_prompts.run_tracker --backend gemini
    python -m tests_prompts.run_tracker --backend ollama --model qwen3:14b

Cada run_*.py testa a versão do prompt que o agente usa hoje (`active_prompt`).
"""
import argparse
import json
import os
import sys
from pathlib import Path
from string import Template
from typing import Protocol, Type

from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROMPT_DIR = PROJECT_ROOT / "prompts"


def active_prompt(name: str, version: int) -> Path:
    """O arquivo do prompt na versão fixada no agente (ex.: TRACKER_PROMPT_VERSION)."""
    return PROMPT_DIR / f"{name}_v{version}.md"
OUTPUT_DIR = Path(__file__).resolve().parent / "resultados_tests_prompts"
OUTPUT_DIR.mkdir(exist_ok=True)


# ============================================================================
# Backends
# ============================================================================
class Backend(Protocol):
    model: str
    def complete(self, prompt_sistema: str, mensagem: str, form_class: type[BaseModel]):
        ...


def _strip_additional_properties(schema: dict) -> dict:
    if not isinstance(schema, dict):
        return schema
    return {k: _strip_additional_properties(v) for k, v in schema.items() if k != "additionalProperties"}


class GeminiBackend:
    def __init__(self, model: str = "gemini-3-flash-preview"):
        from google import genai
        from google.genai import types
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise SystemExit("GEMINI_API_KEY não definida")
        self._types = types
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))
        self.model = model

    def complete(self, prompt_sistema, mensagem, form_class):
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=mensagem,
                config=self._types.GenerateContentConfig(
                    system_instruction=prompt_sistema,
                    response_mime_type="application/json",
                    response_json_schema=_strip_additional_properties(form_class.model_json_schema()),
                    temperature=0,
                ),
            )
            return form_class.model_validate(json.loads(response.text)), None
        except Exception as e:
            return None, f"{type(e).__name__}: {e}"


class GroqBackend:
    """Groq via SDK da OpenAI (compatível). json_schema + fallback para json_object."""
    def __init__(self, model: str = "openai/gpt-oss-120b"):
        from openai import OpenAI
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise SystemExit("GROQ_API_KEY não definida")
        self.client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=api_key)
        self.model = model

    def complete(self, prompt_sistema, mensagem, form_class):
        messages = [
            {"role": "system", "content": prompt_sistema},
            {"role": "user", "content": mensagem},
        ]
        schema = _strip_additional_properties(form_class.model_json_schema())
        # Tentativa 1: json_schema estrito (gpt-oss-120b e llama-3.3-70b suportam)
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": form_class.__name__, "schema": schema, "strict": True},
                },
                temperature=0,
            )
            return form_class.model_validate_json(response.choices[0].message.content), None
        except Exception as e_schema:
            # Tentativa 2: json_object simples (funciona em qualquer modelo Groq)
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages + [{"role": "user", "content": "Responda apenas com JSON válido."}],
                    response_format={"type": "json_object"},
                    temperature=0,
                )
                return form_class.model_validate_json(response.choices[0].message.content), None
            except Exception as e_obj:
                return None, f"schema: {type(e_schema).__name__}; json_object: {type(e_obj).__name__}: {e_obj}"


class OllamaBackend:
    """Usa o OllamaClient do projeto — mantém o mesmo formato do LLMClient.ask."""
    def __init__(self, model: str | None = None):
        from llm.OllamaClient import OllamaClient
        from llm.config import LLM_MODEL
        self.client = OllamaClient(model=model or LLM_MODEL, log_path=OUTPUT_DIR / "ollama_calls.jsonl")
        self.model = model or LLM_MODEL

    def complete(self, prompt_sistema, mensagem, form_class):
        # O OllamaClient do projeto tem o _complete que devolve texto;
        # validamos com Pydantic aqui.
        try:
            output = self.client._complete(None, prompt_sistema + "\n\n" + mensagem,
                                            form_class.model_json_schema(), False)
            return form_class.model_validate_json(output), None
        except Exception as e:
            return None, f"{type(e).__name__}: {e}"


BACKENDS = {"gemini": GeminiBackend, "groq": GroqBackend, "ollama": OllamaBackend}


# ============================================================================
# Prompt + run
# ============================================================================
def montar_prompt(template: str, variaveis: dict) -> str:
    safe = {k: str(v).replace("$", "$$") for k, v in variaveis.items()}
    return Template(template).substitute(safe)   # estrito, igual ao prompts.py


def run_test(nome, prompt_path, form_factory, casos, variaveis_fn,
             backend: Backend | None = None, campo_esperado_em: str | None = "fulfilled"):
    if backend is None:
        args = parse_args()
        backend = make_backend(args)
        nome = f"{nome}_{args.backend}"
    template = prompt_path.read_text(encoding="utf-8")
    resultados, acertos, total = [], 0, 0

    print(f"Backend: {type(backend).__name__} | modelo: {backend.model}")
    print(f"Prompt:  {prompt_path}")

    for i, caso in enumerate(casos, 1):
        msg = caso["mensagem"]
        print(f"\n{'='*70}\n[{i}/{len(casos)}] {msg}\n{'='*70}")
        prompt_final = montar_prompt(template, variaveis_fn(caso))
        saida, erro = backend.complete(prompt_final, msg, form_factory(caso))
        if erro:
            print(f"ERRO: {erro}")
            resultados.append({**caso, "erro": erro})
            continue
        dados = saida.model_dump(mode="json")
        print(json.dumps(dados, indent=2, ensure_ascii=False))
        item = {**caso, "saida": dados}
        if "esperado" in caso and campo_esperado_em:
            obtido = dados.get(campo_esperado_em)
            if obtido is not None:
                ok = obtido == caso["esperado"]
                item["passou"] = ok; total += 1; acertos += int(ok)
                print(f">>> {'✓' if ok else '✗'} esperado={caso['esperado']} obtido={obtido}")
        resultados.append(item)

    out = OUTPUT_DIR / f"{nome}.json"
    out.write_text(json.dumps(resultados, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n✓ {out.resolve()}")
    if total:
        print(f"✓ Acertos: {acertos}/{total}")


# ============================================================================
# CLI
# ============================================================================
def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--backend", choices=list(BACKENDS), default=os.environ.get("LLM_BACKEND", "ollama"))
    p.add_argument("--model", default=None, help="Sobrescreve o modelo padrão do backend")
    return p.parse_args()


def make_backend(args) -> Backend:
    cls = BACKENDS[args.backend]
    return cls(args.model) if args.model else cls()