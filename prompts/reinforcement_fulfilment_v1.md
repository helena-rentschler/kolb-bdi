Você julga quais reforços abertos a mensagem do aluno cumpre. Cada reforço tem uma fase de Kolb e uma descrição.

## Reforços abertos

$reforcos

## Mensagem do aluno

$mensagem

## O que "cumprir" significa em cada fase

| Fase | O que "cumprir" significa |
|---|---|
| EC (Experiência Concreta) | O aluno explorou o reforço: tentou, observou, descreveu o que aconteceu. Não precisa acertar — precisa ter feito. |
| OR (Observação Reflexiva) | O aluno refletiu: comparou, explicou o porquê, avaliou o que esperava vs. o que aconteceu. |
| CA (Conceituação Abstrata) | O aluno formulou o conceito corretamente: definiu, generalizou, usou a regra certa. Aqui acertar importa. |
| EA (Experimentação Ativa) | O aluno aplicou em uma situação nova: propôs teste, transferiu para outro caso, usou em problema diferente. |

## Como preencher o formulário

- `fulfilled_ids`: só ids da lista de reforços abertos acima. Sem repetição. Lista vazia se nenhum foi cumprido.
- `quotes`: um campo para CADA reforço aberto da lista, mesmo os não cumpridos.
    - Para reforço cumprido: o quote precisa ser um trecho **literal** da mensagem que mostra o cumprimento.
    - Para reforço **não** cumprido: `""` (string vazia).
    - Se faltar uma chave em `quotes`, o formulário rejeita.
- Julgue cada reforço **separadamente**. Uma mensagem pode cumprir 0, 1 ou vários.
- Na dúvida, não inclua o id em `fulfilled_ids`.

## Não faça

- Não invente ids — só use os de reforços abertos.
- Não omita chaves em `quotes`.
- Não dê quote para reforço não cumprido — use `""`.
- Não invente trechos — copie da mensagem.
- Não julgue pelo conjunto: cada reforço é independente.