"""IA da Sprint 2: lê a ficha e as fotos do atendimento e escreve o relatório.

Duas chamadas à OpenAI, as duas com Structured Outputs:

1. **Leitura** (multimodal): ficha em texto/PDF/foto + fotos antes/depois →
   ``LeituraAtendimento`` (dados da ficha, materiais, análise de cada foto,
   resultado do serviço).
2. **Relatório**: dados lidos + verificações das regras → ``RelatorioAtendimento``
   (relatório técnico, mensagem ao solicitante, resumo para voz).

Sem chave ou com a API fora do ar, um leitor de regras lê a ficha em PDF pelo
modelo de texto conhecido e marca as fotos como "não analisadas" — o que vira
alerta para o aprovador. A operação não para, mas fica claro o que a IA não viu.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .documentos import Documento
from .modelos import CATEGORIAS, Solicitacao, formatar_km
from .modelos_campo import AnaliseFoto, LeituraAtendimento, MaterialUsado, RelatorioAtendimento
from .utils_texto import converter_km, limitar, normalizar_busca

log = logging.getLogger(__name__)


def contexto_solicitacao(s: Solicitacao) -> str:
    return "\n".join([
        f"PROTOCOLO: {s.protocolo}",
        f"CATEGORIA DA SOLICITAÇÃO: {s.categoria} — {CATEGORIAS.get(s.categoria, '')}",
        f"LOCAL: {s.localizacao}",
        f"RESUMO DA SOLICITAÇÃO: {s.resumo}",
        f"ABERTA EM: {s.recebido_em}  ·  PRAZO DE ATENDIMENTO: {s.prazo_retorno}",
    ])


# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------


class IACampoOpenAI:
    def __init__(self, api_key: str, modelo: str, prompt_leitura: Path, prompt_relatorio: Path,
                 reasoning_effort: str = "", cliente=None, timeout: float = 90.0):
        if cliente is None:
            from openai import OpenAI

            cliente = OpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self.cliente = cliente
        self.modelo = modelo
        self.reasoning_effort = reasoning_effort
        self.prompt_leitura = Path(prompt_leitura).read_text(encoding="utf-8")
        self.prompt_relatorio = Path(prompt_relatorio).read_text(encoding="utf-8")
        self.nome = f"openai:{modelo}"

    def _parse(self, mensagens: list[dict], formato):
        parse = getattr(self.cliente.chat.completions, "parse", None) or self.cliente.beta.chat.completions.parse
        extras = {"reasoning_effort": self.reasoning_effort} if self.reasoning_effort else {}
        try:
            resposta = parse(model=self.modelo, messages=mensagens, response_format=formato, **extras)
        except Exception as exc:
            if extras and "reasoning" in str(exc).lower():
                self.reasoning_effort = ""
                resposta = parse(model=self.modelo, messages=mensagens, response_format=formato)
            else:
                raise
        msg = resposta.choices[0].message
        if getattr(msg, "refusal", None):
            raise RuntimeError(f"A IA recusou: {msg.refusal}")
        if msg.parsed is None:
            raise RuntimeError("A IA não devolveu o formato esperado.")
        return msg.parsed

    def ler(self, s: Solicitacao, ficha: Documento | None, fotos: list[Documento], relato: str) -> LeituraAtendimento:
        conteudo: list[dict] = []
        partes = ["SOLICITAÇÃO ORIGINAL", contexto_solicitacao(s)]
        if relato.strip():
            partes += ["", "RELATO DA EQUIPE (texto ou fala transcrita):", "<<<", relato.strip(), ">>>"]
        if ficha is None:
            partes += ["", "FICHA DE ATENDIMENTO: não enviada."]
        elif ficha.tipo == "FICHA_PDF" and not ficha.pdf_sem_texto:
            partes += ["", f"FICHA DE ATENDIMENTO (texto extraído do PDF {ficha.nome}):", "<<<", ficha.texto, ">>>"]
            if ficha.campos_formulario:
                partes += ["CAMPOS DO FORMULÁRIO PDF:", json.dumps(ficha.campos_formulario, ensure_ascii=False)]
        else:
            partes += ["", f"FICHA DE ATENDIMENTO: enviada como {'PDF digitalizado' if ficha.pdf_base64 else 'foto'} "
                           f"({ficha.nome}) — leia o documento anexado."]
        conteudo.append({"type": "text", "text": "\n".join(partes)})

        indice = 0
        if ficha is not None and ficha.pdf_base64:
            conteudo.append({"type": "file", "file": {"filename": ficha.nome,
                                                       "file_data": f"data:application/pdf;base64,{ficha.pdf_base64}"}})
        if ficha is not None and ficha.eh_imagem:
            indice += 1
            conteudo.append({"type": "text", "text": f"Imagem {indice} — foto da FICHA em papel ({ficha.nome})"})
            conteudo.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{ficha.imagem_base64}",
                                                                 "detail": "high"}})
        for foto in fotos:
            indice += 1
            rotulo = f"rótulo informado: {foto.rotulo}" if foto.rotulo else "sem rótulo"
            exif = f"; data da câmera (EXIF): {foto.data_exif}" if foto.data_exif else ""
            conteudo.append({"type": "text", "text": f"Imagem {indice} — foto do serviço ({foto.nome}; {rotulo}{exif})"})
            conteudo.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{foto.imagem_base64}",
                                                                 "detail": "high"}})
        mensagens = [{"role": "system", "content": self.prompt_leitura}, {"role": "user", "content": conteudo}]
        return self._parse(mensagens, LeituraAtendimento)

    def escrever_relatorio(self, contexto: dict) -> RelatorioAtendimento:
        mensagens = [
            {"role": "system", "content": self.prompt_relatorio},
            {"role": "user", "content": json.dumps(contexto, ensure_ascii=False, indent=1)},
        ]
        return self._parse(mensagens, RelatorioAtendimento)


# ---------------------------------------------------------------------------
# Contingência sem IA
# ---------------------------------------------------------------------------

MATERIAIS_PALAVRAS = [
    ("MASSA_ASFALTICA_T", ("massa asfaltica", "cbuq", "asfalto")),
    ("EMULSAO_L", ("emulsao", "pintura de ligacao")),
    ("TERMINAL_DEFENSA_UN", ("terminal",)),
    ("DEFENSA_M", ("defensa", "guard rail", "lamina")),
    ("PLACA_UN", ("placa", "suporte")),
    ("TACHA_UN", ("tacha", "tachao")),
    ("PINTURA_M2", ("tinta", "pintura")),
    ("LUMINARIA_UN", ("luminaria",)),
    ("LAMPADA_UN", ("lampada", "reator", "rele")),
    ("CABO_M", ("cabo",)),
    ("TUBO_DRENAGEM_M", ("tubo",)),
    ("CONCRETO_M3", ("concreto",)),
    ("BRITA_M3", ("brita",)),
]
SERVICO_PALAVRAS = [
    ("PAVIMENTO", ("tapa buraco", "recomposicao", "fresagem", "pavimento", "massa asfaltica", "cbuq")),
    ("DISPOSITIVOS_SEGURANCA", ("defensa", "barreira", "atenuador", "cerca", "alambrado")),
    ("SINALIZACAO", ("placa", "pintura", "tacha", "sinalizacao vertical", "demarcacao")),
    ("DRENAGEM_TALUDES", ("bueiro", "canaleta", "sarjeta", "desobstru", "hidrojato", "drenagem", "talude")),
    ("ILUMINACAO", ("lampada", "luminaria", "poste", "iluminacao", "reator")),
    ("VEGETACAO_LIMPEZA", ("rocada", "poda", "arvore", "galho", "entulho", "lixo", "oleo")),
]


_ROTULO = re.compile(r"^\s*[A-Za-zÀ-ÿ][^:\n]{0,40}:(\s|$)")


def _campo(texto: str, rotulo: str) -> str | None:
    m = re.search(rf"^\s*{rotulo}\s*:\s*(.+?)\s*$", texto, re.IGNORECASE | re.MULTILINE)
    if not m:
        return None
    partes = [m.group(1).strip()]
    # o extrator quebra valores longos em várias linhas: junta até o próximo "Rótulo:" ou item de lista
    for linha in texto[m.end():].lstrip("\n").splitlines():
        if not linha.strip() or _ROTULO.match(linha) or linha.lstrip().startswith(("-", "•")):
            break
        partes.append(linha.strip())
    valor = " ".join(partes).strip()
    return None if valor in ("", "-", "—", "–") else valor


def _sim_nao(valor: str | None) -> bool | None:
    if not valor:
        return None
    t = normalizar_busca(valor)
    if t.startswith("sim"):
        return True
    if t.startswith("nao"):
        return False
    return None


def _numero(valor: str) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)", valor or "")
    return float(m.group(1).replace(",", ".")) if m else None


class IACampoRegras:
    """Lê o modelo de ficha em PDF da concessionária por expressões regulares. Não vê fotos."""

    nome = "regras"

    def ler(self, s: Solicitacao, ficha: Documento | None, fotos: list[Documento], relato: str) -> LeituraAtendimento:
        texto = ""
        if ficha is not None and ficha.tipo == "FICHA_PDF":
            texto = ficha.texto + "\n" + "\n".join(f"{k}: {v}" for k, v in ficha.campos_formulario.items())
            # o extrator de PDF às vezes põe o valor na linha de baixo do rótulo ("Equipe:\nTurma 2")
            # (não junta quando a linha de baixo já é outro rótulo, como em "Materiais:" vazio)
            texto = re.sub(r":[ \t]*\n(?![ \t]*[-•])(?![ \t]*[A-Za-zÀ-ÿ][^:\n]{0,40}:(?:\s|$))[ \t]*", ": ", texto)

        linha_data = _campo(texto, "Data") or ""
        data = None
        m = re.search(r"(\d{2})/(\d{2})/(\d{4})", linha_data)
        if m:
            data = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        chegada = re.search(r"Chegada\s*:\s*(\d{1,2}:\d{2})", texto, re.IGNORECASE)
        saida = re.search(r"Sa[ií]da\s*:\s*(\d{1,2}:\d{2})", texto, re.IGNORECASE)
        km_txt = re.search(r"\bKM\s*:\s*([\d+.,]+)", texto, re.IGNORECASE)
        rodovia = re.search(r"Rodovia\s*:\s*([A-Z]{2}\s?-?\s?\d{2,3})", texto, re.IGNORECASE)
        sentido = re.search(r"Sentido\s*:\s*([^\n]+?)\s*$", texto, re.IGNORECASE | re.MULTILINE)

        materiais: list[MaterialUsado] = []
        bloco = re.search(r"Materiais\s*:\s*\n((?:\s*[-•].+\n?)+)", texto, re.IGNORECASE)
        for linha in (bloco.group(1).splitlines() if bloco else []):
            linha = linha.strip(" -•\t")
            if ":" not in linha:
                continue
            desc, qtd = linha.rsplit(":", 1)
            quantidade = _numero(qtd)
            if quantidade is None:
                continue
            unidade = re.sub(r"[\d.,\s]+", "", qtd).strip() or "un"
            desc_norm = normalizar_busca(desc)
            codigo = next((c for c, palavras in MATERIAIS_PALAVRAS if any(p in desc_norm for p in palavras)), "OUTRO")
            materiais.append(MaterialUsado(codigo=codigo, descricao=desc.strip(), quantidade=quantidade, unidade=unidade))

        servico = _campo(texto, "Servi[cç]o executado") or limitar(relato, 200) or "Não informado"
        serv_norm = normalizar_busca(servico)
        categoria = next((c for c, palavras in SERVICO_PALAVRAS if any(p in serv_norm for p in palavras)),
                         "NAO_IDENTIFICADO")

        situacao = normalizar_busca(_campo(texto, "Situa[cç][aã]o") or "")
        if "parcial" in situacao or "pendente" in situacao or "nao concluido" in situacao:
            declarado = False
        elif "conclu" in situacao:
            declarado = True
        else:
            declarado = None

        interd = _campo(texto, "Interdi[cç][aã]o de faixa")
        horas = None
        m_h = re.search(r"(\d{1,2}):(\d{2})\s*(?:às|as|a)\s*(\d{1,2}):(\d{2})", interd or "")
        if m_h:
            h1, m1, h2, m2 = map(int, m_h.groups())
            horas = round(((h2 * 60 + m2) - (h1 * 60 + m1)) / 60, 2)

        assinatura = _campo(texto, "Assinatura do encarregado")
        inicio = 2 if ficha is not None and ficha.eh_imagem else 1  # mesma numeração da leitura por IA
        fotos_analise = [
            AnaliseFoto(indice=i, tipo=(f.rotulo if f.rotulo in ("ANTES", "DEPOIS") else "OUTRA"),
                        descricao="Foto não analisada (IA indisponível).", problema_visivel=None,
                        sinalizacao_obra_visivel=None, carimbo_data_hora=f.data_exif, carimbo_local=None)
            for i, f in enumerate(fotos, start=inicio)
        ]
        lida = bool(texto.strip())
        if declarado is False:
            resultado = "PARCIAL"
        else:
            resultado = "INCONCLUSIVO"
        return LeituraAtendimento(
            protocolo_ficha=(re.search(r"CNS-\d{4}-\d{6}", texto) or [None])[0] if texto else None,
            equipe=_campo(texto, "Equipe"),
            encarregado=_campo(texto, "Encarregado"),
            assinatura_presente=bool(assinatura) if lida else None,
            data_atendimento=data,
            hora_chegada=chegada.group(1) if chegada else None,
            hora_saida=saida.group(1) if saida else None,
            rodovia=rodovia.group(1) if rodovia else None,
            km=converter_km(km_txt.group(1)) if km_txt else None,
            sentido=sentido.group(1).strip() if sentido else None,
            servico_executado=servico,
            categoria_servico=categoria,
            materiais=materiais,
            interdicao_faixa=_sim_nao(interd),
            horas_interdicao=horas,
            sinalizacao_obra=_sim_nao(_campo(texto, "Sinaliza[cç][aã]o de obra")),
            servico_declarado_concluido=declarado,
            pendencias=_campo(texto, "Pend[eê]ncias"),
            justificativa_atraso=_campo(texto, "Justificativa de atraso"),
            observacoes=_campo(texto, "Observa[cç][oõ]es"),
            fotos=fotos_analise,
            resultado_servico=resultado,
            justificativa_resultado=(
                "Fotos não analisadas: IA indisponível. "
                + ("A ficha declara o serviço como parcial/pendente." if declarado is False else
                   "A ficha declara o serviço concluído, mas isso não foi conferido nas fotos." if declarado else "")
            ).strip(),
            confianca_leitura=0.5 if lida else 0.0,
        )

    def escrever_relatorio(self, contexto: dict) -> RelatorioAtendimento:
        s, l = contexto["solicitacao"], contexto["leitura"]
        materiais = "; ".join(f"{m['descricao']} {m['quantidade']:g} {m['unidade']}" for m in l["materiais"]) or "não informados"
        problemas = [v for v in contexto["verificacoes"] if v["severidade"] != "OK"]
        frases = [
            f"Atendimento do protocolo {s['protocolo']} ({s['categoria']}) em {s['localizacao']}.",
            f"Serviço executado: {(l['servico_executado'] or '').rstrip('.')}.",
            f"Data {'/'.join(reversed(l['data_atendimento'].split('-'))) if l.get('data_atendimento') else 'não informada'}, chegada {l.get('hora_chegada') or '—'}, "
            f"saída {l.get('hora_saida') or '—'}; equipe {l.get('equipe') or 'não informada'}.",
            f"Materiais: {materiais}.",
            f"Resultado: {l['resultado_servico']}. {l['justificativa_resultado']}",
        ]
        if problemas:
            frases.append("Pontos de atenção: " + "; ".join(f"{v['titulo']} ({v['severidade']})" for v in problemas) + ".")
        concluido = l["resultado_servico"] == "CONCLUIDO" or l.get("servico_declarado_concluido")
        return RelatorioAtendimento(
            titulo=f"Atendimento {s['protocolo']} — {s['localizacao']}",
            relatorio_tecnico=" ".join(frases),
            mensagem_solicitante=(
                f"A equipe de conservação esteve no local ({s['localizacao']}) e registrou o serviço: "
                f"{l['servico_executado']}." + ("" if concluido else " A equipe vai retornar para concluir.")
            ),
            resumo_voz=f"Atendimento do protocolo {s['protocolo']}: {l['resultado_servico'].lower().replace('_', ' ')}.",
            pontos_atencao=[f"{v['titulo']}: {v['detalhe']}" for v in problemas],
        )


# ---------------------------------------------------------------------------
# Motor com contingência
# ---------------------------------------------------------------------------


@dataclass
class ResultadoLeitura:
    leitura: LeituraAtendimento
    motor: str
    segundos: float
    aviso: str | None = None


class MotorCampo:
    def __init__(self, principal=None, reserva=None):
        self.principal = principal
        self.reserva = reserva or IACampoRegras()

    @property
    def nome(self) -> str:
        return self.principal.nome if self.principal else "regras (sem OpenAI)"

    def ler(self, s, ficha, fotos, relato) -> ResultadoLeitura:
        inicio = time.perf_counter()
        if self.principal is not None:
            try:
                return ResultadoLeitura(self.principal.ler(s, ficha, fotos, relato), self.principal.nome,
                                        time.perf_counter() - inicio)
            except Exception as exc:
                aviso = f"OpenAI indisponível na leitura ({type(exc).__name__}: {limitar(str(exc), 140)}); ficha lida por regras e fotos NÃO analisadas."
                log.warning(aviso)
                return ResultadoLeitura(self.reserva.ler(s, ficha, fotos, relato), "regras (contingência)",
                                        time.perf_counter() - inicio, aviso)
        return ResultadoLeitura(self.reserva.ler(s, ficha, fotos, relato), "regras (sem OpenAI)",
                                time.perf_counter() - inicio,
                                "OPENAI_API_KEY não configurada: ficha lida por regras e fotos NÃO analisadas.")

    def escrever_relatorio(self, contexto: dict) -> tuple[RelatorioAtendimento, str | None]:
        if self.principal is not None:
            try:
                return self.principal.escrever_relatorio(contexto), None
            except Exception as exc:
                aviso = f"OpenAI indisponível no relatório ({type(exc).__name__}); usado modelo de texto padrão."
                log.warning(aviso)
                return self.reserva.escrever_relatorio(contexto), aviso
        return self.reserva.escrever_relatorio(contexto), None


def criar_motor_campo(config) -> MotorCampo:
    principal = None
    if config.openai_configurada:
        principal = IACampoOpenAI(config.openai_api_key, config.openai_modelo, config.prompt_leitura_campo,
                                  config.prompt_relatorio_campo, config.openai_reasoning_effort)
    return MotorCampo(principal, IACampoRegras())


__all__ = ["MotorCampo", "IACampoOpenAI", "IACampoRegras", "criar_motor_campo", "contexto_solicitacao", "formatar_km"]