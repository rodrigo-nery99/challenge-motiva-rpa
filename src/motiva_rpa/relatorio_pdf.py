"""Gera o PDF do Relatório de Atendimento de Campo (a "ação final" anexa este arquivo)."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .config import RAIZ
from .modelos import CATEGORIAS, URGENCIAS, Solicitacao
from .modelos_campo import RESULTADOS, Atendimento
from .notificacao import formatar_data
from .regras_campo import brl

AZUL = colors.HexColor("#1d4ed8")
CINZA = colors.HexColor("#475467")
CORES = {"OK": colors.HexColor("#067647"), "ALERTA": colors.HexColor("#b54708"), "BLOQUEIO": colors.HexColor("#b42318")}

_base = getSampleStyleSheet()
ESTILO = {
    "titulo": ParagraphStyle("t", parent=_base["Title"], fontSize=16, alignment=TA_LEFT, spaceAfter=2, textColor=AZUL),
    "sub": ParagraphStyle("s", parent=_base["Normal"], fontSize=8.5, textColor=CINZA, spaceAfter=8),
    "h2": ParagraphStyle("h", parent=_base["Heading2"], fontSize=11.5, spaceBefore=10, spaceAfter=4, textColor=AZUL),
    "txt": ParagraphStyle("p", parent=_base["Normal"], fontSize=9.5, leading=13),
    "cel": ParagraphStyle("c", parent=_base["Normal"], fontSize=8.5, leading=10.5),
    "rot": ParagraphStyle("r", parent=_base["Normal"], fontSize=8.5, leading=10.5, textColor=CINZA),
}


def _p(texto, estilo="cel") -> Paragraph:
    return Paragraph(escape(str(texto if texto not in (None, "") else "—")).replace("\n", "<br/>"), ESTILO[estilo])


def _tabela(linhas, larguras, cabecalho=False) -> Table:
    t = Table(linhas, colWidths=larguras, hAlign="LEFT")
    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d5dd")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if cabecalho:
        estilo.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f6")))
    t.setStyle(TableStyle(estilo))
    return t


def _data_br(iso: str | None) -> str:
    if not iso or len(iso) != 10:
        return iso or "—"
    return f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}"


def _imagem(caminho: Path, largura: float, altura_max: float) -> Image | None:
    try:
        from PIL import Image as PILImage

        with PILImage.open(caminho) as im:
            w, h = im.size
        escala = min(largura / w, altura_max / h)
        return Image(str(caminho), width=w * escala, height=h * escala)
    except Exception:
        return None


def gerar_pdf(a: Atendimento, s: Solicitacao, destino: Path) -> Path:
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    l, r = a.leitura, a.relatorio
    doc = SimpleDocTemplate(str(destino), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Relatório de Atendimento {s.protocolo}", author="Robô de Conservação Motiva")
    largura = A4[0] - 32 * mm
    corpo = [
        Paragraph(escape(r.get("titulo") or f"Relatório de Atendimento — {s.protocolo}"), ESTILO["titulo"]),
        Paragraph(f"Motiva · Conservação Rodoviária · Baixa nº {a.id} · gerado em {formatar_data(a.encerrado_em or a.atualizado_em)} "
                  "· protótipo acadêmico (Challenge Motiva)", ESTILO["sub"]),
    ]

    resumo = [
        ("Protocolo", s.protocolo), ("Categoria", CATEGORIAS.get(s.categoria, s.categoria)),
        ("Urgência", URGENCIAS.get(s.urgencia, s.urgencia)), ("Local", s.localizacao),
        ("Trecho / base", " · ".join(x for x in [s.trecho, s.base_conservacao] if x) or "—"),
        ("Solicitação aberta em", formatar_data(s.recebido_em)), ("Prazo de atendimento", formatar_data(s.prazo_retorno)),
        ("Atendimento", f"{_data_br(l.get('data_atendimento'))} · chegada {l.get('hora_chegada') or '—'} · saída {l.get('hora_saida') or '—'}"),
        ("Equipe / encarregado", " · ".join(x for x in [l.get("equipe"), l.get("encarregado")] if x) or "—"),
        ("Resultado nas fotos", RESULTADOS.get(a.resultado_servico, a.resultado_servico)),
        ("Prazo (SLA)", {True: "Cumprido", False: "Vencido", None: "Não verificado"}[a.sla_cumprido]),
        ("Alçada", a.motivo_alcada),
    ]
    corpo.append(_tabela([[_p(k, "rot"), _p(v)] for k, v in resumo], [42 * mm, largura - 42 * mm]))

    corpo.append(Paragraph("Relatório técnico", ESTILO["h2"]))
    corpo.append(_p(r.get("relatorio_tecnico"), "txt"))
    if a.relatorio_editado:
        corpo.append(Paragraph("<i>Texto revisado pelo aprovador antes da aprovação.</i>", ESTILO["sub"]))

    if a.custo_detalhe:
        corpo.append(Paragraph("Materiais e custo estimado (referência para alçada)", ESTILO["h2"]))
        linhas = [[_p("Item"), _p("Quantidade"), _p("Preço ref."), _p("Valor")]]
        for item in a.custo_detalhe:
            linhas.append([_p(item["descricao"]), _p(f"{item['quantidade']:g} {item['unidade']}"),
                           _p(brl(float(item["preco_unitario"]))), _p(brl(float(item["valor"])))])
        linhas.append([_p("Total estimado"), _p(""), _p(""), _p(brl(a.custo_estimado))])
        corpo.append(_tabela(linhas, [largura - 90 * mm, 30 * mm, 30 * mm, 30 * mm], cabecalho=True))

    corpo.append(Paragraph("Verificações automáticas", ESTILO["h2"]))
    linhas = [[_p("Verificação"), _p("Resultado"), _p("Detalhe")]]
    for v in a.verificacoes:
        cor = CORES.get(v["severidade"], CINZA).hexval()[2:]
        linhas.append([_p(v["titulo"]), Paragraph(f'<font color="#{cor}"><b>{v["severidade"]}</b></font>', ESTILO["cel"]),
                       _p(v["detalhe"])])
    corpo.append(_tabela(linhas, [40 * mm, 22 * mm, largura - 62 * mm], cabecalho=True))

    fotos = [f for f in a.arquivos if f["tipo"] == "FOTO"]
    if fotos:
        celulas = []
        for f in fotos[:6]:
            img = _imagem(RAIZ / f["caminho"], largura / 2 - 6 * mm, 62 * mm)
            legenda = _p(f"{f.get('rotulo') or 'Foto'} — {f['nome']}", "rot")
            celulas.append([img or _p("(imagem indisponível)"), legenda])
        grade = []
        for i in range(0, len(celulas), 2):
            par = celulas[i:i + 2] + ([["", ""]] if len(celulas[i:i + 2]) == 1 else [])
            grade.append([par[0][0], par[1][0]])
            grade.append([par[0][1], par[1][1]])
        t = Table(grade, colWidths=[largura / 2, largura / 2], hAlign="LEFT")
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
        corpo.append(KeepTogether([Paragraph("Fotos", ESTILO["h2"]), t]))

    corpo.append(Paragraph("Aprovação humana", ESTILO["h2"]))
    linhas = [[_p("Papel"), _p("Aprovador"), _p("Decisão"), _p("Data"), _p("Comentário")]]
    for ap in a.aprovacoes:
        decisao = ap["decisao"] + (" (forçada, com justificativa)" if ap.get("forcou") else "")
        linhas.append([_p(ap["papel"]), _p(ap["aprovador"]), _p(decisao), _p(formatar_data(ap["data"])), _p(ap.get("comentario"))])
    corpo.append(KeepTogether(_tabela(linhas, [24 * mm, 34 * mm, 30 * mm, 26 * mm, largura - 114 * mm], cabecalho=True)))

    corpo.append(Spacer(1, 8))
    corpo.append(Paragraph(
        f"Leitura da ficha e das fotos e redação do relatório: {escape(a.motor_ia)}. Decisão final: aprovação humana registrada acima.",
        ESTILO["sub"]))
    doc.build(corpo)
    return destino