"""Regras de decisão e exceções da baixa do atendimento.

A IA lê a ficha e as fotos; estas regras decidem, de forma determinística:

- se a baixa pode ir para aprovação ou se falta evidência (exceção);
- o que o aprovador precisa ver: cada verificação vira OK, ALERTA ou BLOQUEIO;
- a alçada: só supervisor, ou supervisor + engenharia (regra de decisão por
  custo estimado, categoria e tempo de interdição).

BLOQUEIO não impede a pessoa de decidir: ela pode devolver à equipe ou forçar a
aprovação com justificativa escrita (fica registrado). A IA nunca encerra sozinha.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from .config import FUSO
from .documentos import Documento
from .modelos import Solicitacao, formatar_km
from .modelos_campo import LeituraAtendimento, Verificacao
from .trechos import CadastroTrechos
from .utils_texto import encontrar_km, encontrar_rodovias

CATEGORIAS_CONSERVACAO = {
    "PAVIMENTO", "SINALIZACAO", "DISPOSITIVOS_SEGURANCA", "DRENAGEM_TALUDES", "ILUMINACAO", "VEGETACAO_LIMPEZA",
}
UNIDADES_KG = {"kg", "quilo", "quilos"}


def carregar_regras(caminho: Path) -> dict:
    with Path(caminho).open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _data_hora(data: str | None, hora: str | None) -> datetime | None:
    if not data or not hora:
        return None
    try:
        return datetime.strptime(f"{data} {hora}", "%Y-%m-%d %H:%M").replace(tzinfo=FUSO)
    except ValueError:
        return None


def _iso(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        d = datetime.fromisoformat(valor)
        return d if d.tzinfo else d.replace(tzinfo=FUSO)
    except ValueError:
        try:
            return datetime.strptime(valor, "%Y-%m-%d %H:%M").replace(tzinfo=FUSO)
        except ValueError:
            return None


def brl(valor: float) -> str:
    """1234.5 -> 'R$ 1.234,50'."""
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def tipos_das_fotos(leitura: LeituraAtendimento, ficha: Documento | None, fotos: list[Documento]) -> list[str]:
    """ANTES/DEPOIS/OUTRA de cada foto: o rótulo de quem enviou vale mais; sem rótulo, vale o que a IA viu.
    A IA numera as imagens na ordem em que foram enviadas — a foto da ficha em papel, se houver, é a nº 1."""
    deslocamento = 1 if ficha is not None and ficha.eh_imagem else 0
    vistos = {f.indice: f.tipo for f in leitura.fotos}
    return [doc.rotulo or vistos.get(i + deslocamento, "OUTRA") for i, doc in enumerate(fotos, start=1)]


def _fmt(d: datetime | None) -> str:
    return d.strftime("%d/%m/%Y %H:%M") if d else "—"


@dataclass
class Custo:
    total: float = 0.0
    horas_equipe: float = 0.0
    itens: list[dict] = field(default_factory=list)


def estimar_custo(leitura: LeituraAtendimento, regras: dict) -> Custo:
    precos = regras["precos_materiais"]
    custo = Custo()
    for m in leitura.materiais:
        ref = precos.get(m.codigo, precos["OUTRO"])
        quantidade = m.quantidade
        if m.codigo == "MASSA_ASFALTICA_T" and m.unidade.strip().lower() in UNIDADES_KG:
            quantidade = quantidade / 1000
        valor = round(quantidade * float(ref["preco"]), 2)
        custo.itens.append({"codigo": m.codigo, "descricao": m.descricao, "quantidade": quantidade,
                            "unidade": ref["unidade"], "preco_unitario": ref["preco"], "valor": valor})
        custo.total += valor
    chegada, saida = _data_hora("2000-01-01", leitura.hora_chegada), _data_hora("2000-01-01", leitura.hora_saida)
    if chegada and saida and saida > chegada:
        custo.horas_equipe = round((saida - chegada).total_seconds() / 3600, 2)
        valor = round(custo.horas_equipe * float(regras["custo_hora_equipe"]), 2)
        custo.itens.append({"codigo": "MAO_DE_OBRA", "descricao": "Equipe em campo", "quantidade": custo.horas_equipe,
                            "unidade": "h", "preco_unitario": regras["custo_hora_equipe"], "valor": valor})
        custo.total += valor
    custo.total = round(custo.total, 2)
    return custo


@dataclass
class Avaliacao:
    verificacoes: list[Verificacao]
    custo: Custo
    alcada: str
    motivo_alcada: str
    sla_cumprido: bool | None
    falta_evidencia: list[str]


def avaliar(
    s: Solicitacao,
    leitura: LeituraAtendimento,
    ficha: Documento | None,
    fotos: list[Documento],
    relato: str,
    regras: dict,
    trechos: CadastroTrechos,
    motor_ia: str,
) -> Avaliacao:
    v: list[Verificacao] = []
    lim = regras["verificacoes"]

    # V1 — situação da solicitação --------------------------------------
    if s.status == "ENCAMINHADA":
        v.append(Verificacao("SITUACAO", "Situação da solicitação", "OK", f"{s.protocolo} estava encaminhada à equipe."))
    else:
        v.append(Verificacao("SITUACAO", "Situação da solicitação", "ALERTA",
                             f"{s.protocolo} estava com status {s.status}, não encaminhada — confirmar se a equipe deveria atender."))

    # V2 — a ficha é deste protocolo? -------------------------------------
    if ficha is None:
        v.append(Verificacao("PROTOCOLO_FICHA", "Ficha de atendimento", "ALERTA",
                             "Ficha não enviada; a baixa se apoia no relato da equipe e nas fotos."))
    elif not leitura.protocolo_ficha:
        v.append(Verificacao("PROTOCOLO_FICHA", "Protocolo na ficha", "ALERTA", "Protocolo não identificado na ficha."))
    elif leitura.protocolo_ficha.strip().upper() != s.protocolo:
        v.append(Verificacao("PROTOCOLO_FICHA", "Protocolo na ficha", "BLOQUEIO",
                             f"A ficha é do protocolo {leitura.protocolo_ficha}, não de {s.protocolo}."))
    else:
        v.append(Verificacao("PROTOCOLO_FICHA", "Protocolo na ficha", "OK", "A ficha é deste protocolo."))

    # V3 — local do serviço x local da solicitação ------------------------
    rodovia = trechos.codigo_rodovia(leitura.rodovia)
    km = leitura.km
    origem_local = "ficha"
    if km is None or not rodovia:
        for f in leitura.fotos:
            if f.carimbo_local:
                km = km if km is not None else encontrar_km("km " + f.carimbo_local) or encontrar_km(f.carimbo_local)
                achadas = encontrar_rodovias(f.carimbo_local)
                rodovia = rodovia or (achadas[0] if achadas else None)
                origem_local = "carimbo da foto"
    if km is None or s.km is None:
        v.append(Verificacao("LOCAL", "Local do serviço", "ALERTA", "Km do serviço não informado; conferir o local."))
    elif rodovia and s.rodovia and rodovia != s.rodovia:
        v.append(Verificacao("LOCAL", "Local do serviço", "BLOQUEIO",
                             f"Serviço registrado na {rodovia}, mas a solicitação é da {s.rodovia}."))
    else:
        diferenca = abs(km - s.km)
        detalhe = (f"{origem_local.capitalize()}: km {formatar_km(km)}; solicitação: km {formatar_km(s.km)} "
                   f"(diferença de {diferenca * 1000:.0f} m).")
        if diferenca <= lim["tolerancia_km_ok"]:
            v.append(Verificacao("LOCAL", "Local do serviço", "OK", detalhe))
        elif diferenca <= lim["tolerancia_km_alerta"]:
            v.append(Verificacao("LOCAL", "Local do serviço", "ALERTA", detalhe + " Confirmar se é o mesmo ponto."))
        else:
            v.append(Verificacao("LOCAL", "Local do serviço", "BLOQUEIO", detalhe + " Local diferente do solicitado."))

    # V4 — evidência mínima (exceção que impede a fila de aprovação) -------
    tipos = tipos_das_fotos(leitura, ficha, fotos)
    n_depois, n_antes = tipos.count("DEPOIS"), tipos.count("ANTES")
    falta: list[str] = []
    if n_depois == 0:
        falta.append("foto DEPOIS do serviço")
    if ficha is None and not relato.strip():
        falta.append("ficha de atendimento ou relato do serviço")
    if falta:
        v.append(Verificacao("EVIDENCIA", "Evidências mínimas", "BLOQUEIO", "Falta: " + ", ".join(falta) + "."))
    else:
        detalhe = f"{n_depois} foto(s) depois" + (f" e {n_antes} antes." if n_antes else "; nenhuma foto antes para comparar.")
        v.append(Verificacao("EVIDENCIA", "Evidências mínimas", "OK" if n_antes else "ALERTA", detalhe))

    # V5 — resultado do serviço visto nas fotos ----------------------------
    r = leitura.resultado_servico
    declarado = leitura.servico_declarado_concluido
    divergencia = " A ficha declara concluído, mas as fotos não confirmam." if declarado and r in ("PARCIAL", "NAO_CONCLUIDO") else ""
    if r == "CONCLUIDO":
        v.append(Verificacao("RESULTADO", "Resultado nas fotos", "OK", leitura.justificativa_resultado))
    elif r == "INCONCLUSIVO":
        v.append(Verificacao("RESULTADO", "Resultado nas fotos", "ALERTA",
                             leitura.justificativa_resultado + " O aprovador deve conferir as fotos.",
                             exige_justificativa=True))
    else:
        texto = "parcial" if r == "PARCIAL" else "não concluído"
        v.append(Verificacao("RESULTADO", "Resultado nas fotos", "BLOQUEIO",
                             f"Serviço {texto}: {leitura.justificativa_resultado}{divergencia}"
                             + (f" Pendências: {leitura.pendencias.rstrip('.')}." if leitura.pendencias else "")))

    # V6 — serviço executado x categoria da solicitação ---------------------
    if leitura.categoria_servico == s.categoria:
        v.append(Verificacao("SERVICO", "Serviço x solicitação", "OK", f"Serviço compatível com {s.categoria}."))
    elif leitura.categoria_servico == "NAO_IDENTIFICADO":
        v.append(Verificacao("SERVICO", "Serviço x solicitação", "ALERTA", "Não foi possível identificar o tipo de serviço feito."))
    else:
        v.append(Verificacao("SERVICO", "Serviço x solicitação", "ALERTA",
                             f"Serviço executado é de {leitura.categoria_servico}, mas a solicitação é de {s.categoria}."))

    # V7 — prazo (SLA) ----------------------------------------------------
    chegada = _data_hora(leitura.data_atendimento, leitura.hora_chegada)
    prazo = _iso(s.prazo_retorno)
    sla_cumprido = None
    if chegada is None or prazo is None:
        v.append(Verificacao("SLA", "Prazo de atendimento", "ALERTA", "Data/hora de chegada não informada; prazo não verificado."))
    elif chegada <= prazo:
        sla_cumprido = True
        v.append(Verificacao("SLA", "Prazo de atendimento", "OK", f"Cumprido: chegada {_fmt(chegada)}, prazo {_fmt(prazo)}."))
    else:
        sla_cumprido = False
        atraso = chegada - prazo
        horas = atraso.total_seconds() / 3600
        base = f"Vencido em {horas:.1f} h: chegada {_fmt(chegada)}, prazo {_fmt(prazo)}."
        if leitura.justificativa_atraso:
            v.append(Verificacao("SLA", "Prazo de atendimento", "ALERTA", base + f" Justificativa da equipe: {leitura.justificativa_atraso}"))
        else:
            v.append(Verificacao("SLA", "Prazo de atendimento", "ALERTA",
                                 base + " Sem justificativa na ficha: o aprovador precisa registrar o motivo.",
                                 exige_justificativa=True))

    # V8 — data das fotos -------------------------------------------------
    aberta = _iso(s.recebido_em)
    datas = []
    for f in leitura.fotos:
        d = _iso(f.carimbo_data_hora)
        if d:
            datas.append((f, d))
    antigas = [f"foto {f.indice} ({_fmt(d)})" for f, d in datas if f.tipo in ("ANTES", "DEPOIS") and aberta and d < aberta]
    if antigas:
        v.append(Verificacao("DATA_FOTOS", "Data das fotos", "ALERTA",
                             "Foto anterior à abertura da solicitação: " + ", ".join(antigas) + ". Pode não ser deste atendimento."))
    elif datas:
        v.append(Verificacao("DATA_FOTOS", "Data das fotos", "OK", "Fotos com data posterior à abertura da solicitação."))

    # V9 — segurança do trabalho em pista ------------------------------------
    sinal_foto = any(f.sinalizacao_obra_visivel for f in leitura.fotos)
    if leitura.interdicao_faixa and not (leitura.sinalizacao_obra or sinal_foto):
        v.append(Verificacao("SEGURANCA", "Sinalização de obra", "ALERTA",
                             "Houve interdição de faixa, mas não há registro de cones/placas na ficha nem nas fotos."))
    elif leitura.sinalizacao_obra or sinal_foto:
        v.append(Verificacao("SEGURANCA", "Sinalização de obra", "OK", "Sinalização de obra registrada."))

    # V10 — responsável -----------------------------------------------------
    if ficha is not None and (leitura.assinatura_presente is False or not leitura.encarregado):
        v.append(Verificacao("RESPONSAVEL", "Responsável pela ficha", "ALERTA", "Ficha sem nome ou assinatura do encarregado."))

    # V11 — qualidade da leitura --------------------------------------------
    if not motor_ia.startswith("openai"):
        v.append(Verificacao("LEITURA_IA", "Leitura automática", "ALERTA",
                             "IA indisponível: fotos não analisadas e ficha lida por regras. Conferir tudo manualmente.",
                             exige_justificativa=True))
    elif leitura.confianca_leitura < lim["confianca_minima_leitura"]:
        v.append(Verificacao("LEITURA_IA", "Leitura automática", "ALERTA",
                             f"Confiança da leitura {leitura.confianca_leitura:.0%}: conferir os documentos.",
                             exige_justificativa=True))

    # Regra de decisão — alçada ----------------------------------------------
    regras_alcada = regras["alcada"]
    custo = estimar_custo(leitura, regras)
    motivos = []
    if custo.total > regras_alcada["limite_custo_supervisor"]:
        motivos.append(f"custo estimado {brl(custo.total)} acima do limite de {brl(regras_alcada['limite_custo_supervisor'])}")
    if s.categoria in regras_alcada["categorias_exigem_engenharia"]:
        motivos.append(f"categoria {s.categoria} exige avaliação técnica")
    if (leitura.horas_interdicao or 0) > regras_alcada["horas_interdicao_exigem_engenharia"]:
        motivos.append(f"interdição de {leitura.horas_interdicao:g} h")
    alcada = "SUPERVISOR_ENGENHARIA" if motivos else "SUPERVISOR"
    motivo = ("Supervisor + Engenharia: " + "; ".join(motivos) + ".") if motivos else (
        f"Somente supervisor: custo estimado {brl(custo.total)} dentro do limite de "
        f"{brl(regras_alcada['limite_custo_supervisor'])}.")

    return Avaliacao(v, custo, alcada, motivo, sla_cumprido, falta)