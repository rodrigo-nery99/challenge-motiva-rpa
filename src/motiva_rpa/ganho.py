"""Estimativa de ganho da Sprint 2 em relação ao processo manual.

Lê as premissas de config/premissas_ganho.yaml, junta o tempo medido do robô
(média de ``segundos_processamento`` das baixas registradas, quando houver) e
gera docs/estimativa_ganho.md.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from .config import RAIZ
from .regras_campo import brl


def _horas(minutos: float) -> str:
    return f"{minutos / 60:,.0f} h".replace(",", ".")


def calcular(premissas: dict, segundos_robo: float | None = None) -> dict:
    vol = premissas["volume_baixas_mes"]
    custo_hora = premissas["custo_hora"]
    linhas, tot_m, tot_a, custo_m, custo_a = [], 0.0, 0.0, 0.0, 0.0
    for e in premissas["etapas"]:
        ch = custo_hora[e["quem"]]
        linhas.append({**e, "economia": e["manual"] - e["automatizado"]})
        tot_m += e["manual"]
        tot_a += e["automatizado"]
        custo_m += e["manual"] / 60 * ch
        custo_a += e["automatizado"] / 60 * ch
    ia = premissas["ia"]
    custo_ia_usd = (ia["tokens_entrada_por_baixa"] * ia["preco_entrada_usd_por_milhao"]
                    + ia["tokens_saida_por_baixa"] * ia["preco_saida_usd_por_milhao"]) / 1_000_000
    custo_ia = custo_ia_usd * ia["cotacao_dolar"]
    return {
        "volume": vol, "linhas": linhas,
        "min_manual": tot_m, "min_auto": tot_a, "reducao_pct": (1 - tot_a / tot_m) if tot_m else 0,
        "horas_mes_economizadas": (tot_m - tot_a) * vol / 60,
        "custo_baixa_manual": custo_m, "custo_baixa_auto": custo_a + custo_ia, "custo_ia_baixa": custo_ia,
        "economia_mes": (custo_m - custo_a - custo_ia) * vol,
        "espera": premissas["espera_encerramento_horas"],
        "segundos_robo": segundos_robo,
        "pct_engenharia": premissas["percentual_alcada_engenharia"],
    }


def gerar_markdown(r: dict) -> str:
    fmt_min = lambda m: f"{m:g} min"  # noqa: E731
    out = [
        "# Estimativa de ganho — baixa do atendimento de campo (Sprint 2)",
        "",
        "> Números calculados por `python main.py ganho` a partir de `config/premissas_ganho.yaml`. "
        "Volumes, tempos e custos/hora são **premissas do grupo** e precisam ser validados com a Motiva. "
        + ("O tempo do robô é **medido** nas baixas já registradas com a OpenAI." if r["segundos_robo"] else
           "Depois de registrar baixas com a OpenAI ligada, rode o comando de novo para incluir o tempo **medido** do robô."),
        "",
        "## Resumo",
        "",
        "| Indicador | Manual | Automatizado | Ganho |",
        "|---|---|---|---|",
        f"| Tempo de pessoas por baixa | {fmt_min(r['min_manual'])} | {fmt_min(r['min_auto'])} | "
        f"**−{r['reducao_pct']:.0%}** |",
        f"| Horas de pessoas por mês ({r['volume']:,} baixas) | {_horas(r['min_manual'] * r['volume'])} | "
        f"{_horas(r['min_auto'] * r['volume'])} | **{_horas((r['min_manual'] - r['min_auto']) * r['volume'])} liberadas** |".replace(",", "."),
        f"| Custo por baixa (pessoas + IA) | {brl(r['custo_baixa_manual'])} | {brl(r['custo_baixa_auto'])} | "
        f"{brl(r['custo_baixa_manual'] - r['custo_baixa_auto'])} |",
        f"| Custo mensal | {brl(r['custo_baixa_manual'] * r['volume'])} | {brl(r['custo_baixa_auto'] * r['volume'])} | "
        f"**{brl(r['economia_mes'])} / mês** |",
        f"| Fim do serviço → solicitação encerrada | ~{r['espera']['manual']} h | ~{r['espera']['automatizado']} h | "
        f"solicitante e CCO avisados no mesmo dia |",
    ]
    if r["segundos_robo"]:
        out.append(f"| Processamento do robô (leitura, regras, relatório) | — | {r['segundos_robo']:.0f} s por baixa (medido) | |")
    out += [
        "",
        f"Custo da IA por baixa: {brl(r['custo_ia_baixa'])} (gpt-4.1-mini, preço público por token). "
        f"Cerca de {r['pct_engenharia']:.0%} das baixas também passam pela engenharia; esse tempo é igual nos dois cenários.",
        "",
        "## Tempo por etapa (minutos de pessoas por baixa)",
        "",
        "| Etapa | Quem | Manual | Automatizado | Como a automação faz |",
        "|---|---|---|---|---|",
    ]
    for e in r["linhas"]:
        out.append(f"| {e['nome']} | {e['quem']} | {e['manual']} | {e['automatizado']} | {e['como']} |")
    out.append(f"| **Total** | | **{r['min_manual']:g}** | **{r['min_auto']:g}** | |")
    out += [
        "",
        "## Ganhos que não entram na conta",
        "",
        "- **Padronização:** todo relatório tem a mesma estrutura, com fotos, materiais, prazo e quem aprovou.",
        "- **Rastreabilidade:** cada decisão humana fica registrada com nome, data e justificativa (inclusive quando alguém força um bloqueio).",
        "- **Qualidade da baixa:** o robô barra ficha de outro protocolo, local diferente e foto que ainda mostra o defeito — erros que no processo manual passam quando a conferência é feita com pressa.",
        "- **Prazo (SLA):** o cumprimento é medido em toda baixa, e o atraso sem justificativa vira exigência para o aprovador.",
        "- **Alçada:** o limite de custo é aplicado sempre do mesmo jeito; a engenharia só vê o que precisa ver.",
        "",
        "## Riscos e como foram tratados",
        "",
        "| Risco | Tratamento |",
        "|---|---|",
        "| IA ler errado a ficha ou a foto | Confiança da leitura exibida; abaixo de 60% vira alerta com justificativa obrigatória; a pessoa vê as fotos originais. |",
        "| IA fora do ar | Contingência: ficha em PDF lida por regras, fotos marcadas como não analisadas, aprovador obrigado a justificar. |",
        "| Aprovação automática indevida | Não existe: a ação final só roda depois da aprovação humana exigida pela alçada. |",
        "| Foto antiga ou de outro local | Carimbo de data/km da foto comparado com a abertura e o local da solicitação. |",
        "",
    ]
    return "\n".join(out)


def executar(caminho_premissas: Path | None = None, destino: Path | None = None, segundos_robo: float | None = None) -> tuple[dict, Path]:
    caminho_premissas = caminho_premissas or RAIZ / "config" / "premissas_ganho.yaml"
    with Path(caminho_premissas).open(encoding="utf-8") as f:
        premissas = yaml.safe_load(f)
    r = calcular(premissas, segundos_robo)
    destino = destino or RAIZ / "docs" / "estimativa_ganho.md"
    Path(destino).write_text(gerar_markdown(r), encoding="utf-8")
    return r, Path(destino)