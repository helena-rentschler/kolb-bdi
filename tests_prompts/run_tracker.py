"""
Teste do prompt do Tracker (L3) usando Google Gemini (gratuito).

Uso:
    export GEMINI_API_KEY="AIza_..."
    python test_tracker_gemini.py

Coloque este arquivo na raiz do projeto.
"""
import json
import os
import sys
from string import Template
from pathlib import Path

try:
    from google import genai
    from google.genai import types
except ImportError:
    print("ERRO: instale com: pip install --upgrade 'google-genai'")
    sys.exit(1)

from cognitive_environment.mock_data import load_mock
from llm.forms import tracker_form

# ============================================================================
# Configuração
# ============================================================================
MODEL = "gemini-3.8-flash"  # ou "gemini-2.5-flash" se preferir
PROMPT_PATH = Path("C:/Users/Micro/Desktop/Diego/Projeto_LLM_Kolb/prompts/tracker_v1.md")
SUBJECT = "fracoes"
OUTPUT_DIR = Path("tests_prompts/resultados_tests_prompts")
OBJETIVO_PADRAO = (
    "Entender que o denominador indica em quantas partes iguais "
    "o todo foi dividido."
)

MENSAGENS = [
    "não entendi nada dessa história de fração, tô perdido",          # c1
    "desisto, isso é muito difícil pra mim",                          # c2
    "em 3/5, o 5 é o número de partes iguais que o todo foi dividido",# correto
    "em 3/5, o 5 é quantas partes eu peguei",                        # errado, sem carga
    "é só somar os de cima e os de baixo, tipo 1/2 + 1/3 = 2/5",     # 2 equívocos
    "me dá a resposta pronta, por favor",                             # c3 + Request_help
    "eu pensei que 2/4 era maior que 1/2 porque o 4 é maior, mas vi que é a mesma coisa",  # r3 + r6
    "então se eu pegar o... não sei",                                 # c6
]


# ============================================================================
# Helpers (mesma lógica de normalização do script anterior)
# ============================================================================
def extrair_conceitos_e_relacoes(raw):
    if isinstance(raw, dict):
        concepts, relations = raw.get("concepts", []), raw.get("relations", [])
    else:
        concepts, relations = raw.concepts, raw.relations

    if concepts and hasattr(concepts[0], "id"):
        c_norm = [(c.id, c.label) for c in concepts]
        r_norm = [(r.id, r.concept_a.label, r.type, r.concept_b.label) for r in relations]
    else:
        labels = {c["id"]: c["label"] for c in concepts}
        c_norm = [(c["id"], c["label"]) for c in concepts]
        r_norm = [
            (r["id"], labels.get(r["concept_a_id"], r["concept_a_id"]),
             r["type"], labels.get(r["concept_b_id"], r["concept_b_id"]))
            for r in relations
        ]
    return c_norm, r_norm


def montar_prompt(template: str, variaveis: dict) -> str:
    safe = {k: v.replace("$", "$$") for k, v in variaveis.items()}
    return Template(template).safe_substitute(safe)

def clean_schema(schema: dict) -> dict:
    """Remove additionalProperties recursivamente do JSON Schema."""
    if not isinstance(schema, dict):
        return schema
    cleaned = {}
    for key, value in schema.items():
        if key == "additionalProperties":
            continue
        cleaned[key] = clean_schema(value)
    return cleaned

# ============================================================================
# Main
# ============================================================================
def main():
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("ERRO: GEMINI_API_KEY não definida.")
        print("  Linux/Mac: export GEMINI_API_KEY='AIza_...'")
        print("  Windows:   set GEMINI_API_KEY=AIza_...")
        sys.exit(1)

    if not PROMPT_PATH.exists():
        print(f"ERRO: não encontrei {PROMPT_PATH.resolve()}")
        print("Ajuste PROMPT_PATH no topo do script.")
        sys.exit(1)

    OUTPUT_DIR.mkdir(exist_ok=True)

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta")
    )

    prompt_template = PROMPT_PATH.read_text(encoding="utf-8")
    raw = load_mock(SUBJECT, "knowledge_graph")
    c_norm, r_norm = extrair_conceitos_e_relacoes(raw)

    concept_ids = [c[0] for c in c_norm]
    relation_ids = [r[0] for r in r_norm]
    conceitos_texto = "\n".join(f"- {i}: {l}" for i, l in c_norm)
    relacoes_texto = "\n".join(f"- {i}: {a} {t} {b}" for i, a, t, b in r_norm)

    print(f"Modelo: {MODEL}")
    print(f"Prompt: {PROMPT_PATH}")

    resultados = []
    for i, mensagem in enumerate(MENSAGENS, 1):
        print(f"\n{'=' * 70}")
        print(f"[{i}/{len(MENSAGENS)}] {mensagem}")
        print("=" * 70)

        variaveis = {
            "objetivo": OBJETIVO_PADRAO,
            "conceitos": conceitos_texto,
            "relacoes": relacoes_texto,
            "equivocios": "nenhum",
            "historico": "nenhuma",
            "mensagem": mensagem,
        }
        prompt_final = montar_prompt(prompt_template, variaveis)

        formulario = tracker_form(
            mensagem,
            concept_ids=concept_ids,
            relation_ids=relation_ids,
            active_misconception_ids=[],
        )

        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=mensagem,
                config=types.GenerateContentConfig(
                    system_instruction=prompt_final,
                    response_mime_type="application/json",
                    response_json_schema=clean_schema(formulario.model_json_schema()),
                    temperature=0,
    ),
)
            dados = json.loads(response.text)
            saida = formulario.model_validate(dados)   # valida com o Pydantic
        except Exception as e:
                print(f"ERRO na chamada ou validação: {type(e).__name__}: {e}")
                resultados.append({"msg_id": i, "mensagem": mensagem, "erro": str(e)})
                continue

        if saida is None:
            print("ERRO: response.parsed veio vazio (pode ser bloqueio de segurança).")
            print("Texto bruto:", response.text)
            resultados.append({"msg_id": i, "mensagem": mensagem, "erro": "parsed vazio"})
            continue

        dados = saida.model_dump(mode="json")
        print(json.dumps(dados, indent=2, ensure_ascii=False))
        resultados.append({"msg_id": i, "mensagem": mensagem, "saida": dados})

    out_file = OUTPUT_DIR / "tracker_test.json"
    out_file.write_text(
        json.dumps(resultados, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\n✓ Resultados salvos em: {out_file.resolve()}")


if __name__ == "__main__":
    main()