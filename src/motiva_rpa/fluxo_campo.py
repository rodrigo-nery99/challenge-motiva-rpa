"""Fluxo da Sprint 2: baixa do atendimento de campo, de ponta a ponta.

    equipe envia ficha + fotos (painel web, agente de voz ou linha de comando)
      → exceções de entrada (protocolo inexistente, já encerrado, baixa em andamento)
      → IA lê a ficha e as fotos
      → regras: verificações (OK / ALERTA / BLOQUEIO) e alçada
      → IA escreve o relatório
      → falta evidência?  sim → PENDENTE_EVIDENCIA (pede à equipe)
                          não → AGUARDANDO_SUPERVISOR
      → aprovação humana (supervisor; engenharia quando a alçada exige)
          devolver → DEVOLVIDO_EQUIPE (solicitação continua aberta)
          aprovar  → AÇÃO FINAL: PDF do relatório, solicitação CONCLUIDA,
                     e-mails ao solicitante, à equipe e ao CCO

A IA nunca encerra uma solicitação sozinha: a ação final só roda depois da
última aprovação exigida pela alçada.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path

from .config import RAIZ
from .documentos import Documento, ErroDocumento, ler_documento
from .ia_campo import MotorCampo, contexto_solicitacao, criar_motor_campo
from .modelos import CATEGORIAS, Solicitacao, agora
from .modelos_campo import STATUS_EM_ABERTO, Atendimento, ErroAtendimento
from .pipeline import Pipeline
from .registro_campo import RepositorioAtendimentos
from .regras_campo import CATEGORIAS_CONSERVACAO, avaliar, carregar_regras, tipos_das_fotos
from .relatorio_pdf import gerar_pdf

log = logging.getLogger(__name__)

PAPEL_DA_ETAPA = {"AGUARDANDO_SUPERVISOR": "SUPERVISOR", "AGUARDANDO_ENGENHARIA": "ENGENHARIA"}


class ErroAprovacao(Exception):
    pass


def _rel(caminho: Path) -> str:
    try:
        return Path(caminho).resolve().relative_to(RAIZ).as_posix()
    except ValueError:
        return str(caminho)


def caminho_absoluto(caminho: str) -> Path:
    p = Path(caminho)
    return p if p.is_absolute() else RAIZ / p


class FluxoCampo:
    def __init__(self, pipeline: Pipeline, motor: MotorCampo | None = None,
                 repo: RepositorioAtendimentos | None = None, regras: dict | None = None,
                 url_painel: str | None = None):
        self.pipeline = pipeline
        self.config = pipeline.config
        self.motor = motor or criar_motor_campo(self.config)
        self.repo = repo or RepositorioAtendimentos(self.config.banco_dados)
        self.regras = regras or carregar_regras(self.config.config_campo)
        self.url_painel = (url_painel or os.environ.get("URL_PAINEL") or "http://localhost:8000").rstrip("/")

    @classmethod
    def criar(cls, config=None) -> "FluxoCampo":
        return cls(Pipeline.criar(config))

    # ------------------------------------------------------------------
    # Aprovadores
    # ------------------------------------------------------------------
    @property
    def aprovadores(self) -> list[dict]:
        return self.regras.get("aprovadores", [])

    def papel_de(self, nome: str) -> str | None:
        return next((ap["papel"] for ap in self.aprovadores if ap["nome"].lower() == (nome or "").strip().lower()), None)

    # ------------------------------------------------------------------
    # 1. Registrar a baixa
    # ------------------------------------------------------------------
    def registrar(
        self,
        protocolo: str,
        ficha: Path | None = None,
        fotos: list[tuple[Path, str]] | None = None,
        relato: str = "",
        canal: str = "web",
        enviado_por: str | None = None,
    ) -> Atendimento:
        inicio = time.perf_counter()
        protocolo = (protocolo or "").replace(" ", "").upper()
        s = self.pipeline.repo.por_protocolo(protocolo)

        # Exceções de entrada: a baixa nem é registrada
        if s is None:
            raise ErroAtendimento("PROTOCOLO_INEXISTENTE", f"Não existe solicitação com o protocolo {protocolo}.")
        if s.status in ("CONCLUIDA", "CANCELADA"):
            raise ErroAtendimento("JA_ENCERRADA", f"A solicitação {protocolo} já está {s.status.lower()}.")
        if s.categoria not in CATEGORIAS_CONSERVACAO:
            raise ErroAtendimento("FORA_DA_CONSERVACAO",
                                  f"{protocolo} é de {CATEGORIAS.get(s.categoria, s.categoria)}; não tem baixa de conservação.")
        anterior = self.repo.em_aberto_do_protocolo(protocolo)
        if anterior and anterior.status != "PENDENTE_EVIDENCIA":
            raise ErroAtendimento("BAIXA_EM_ANDAMENTO",
                                  f"A baixa nº {anterior.id} de {protocolo} já está {anterior.status_descricao.lower()}.")

        a = Atendimento(protocolo=protocolo, canal=canal, enviado_por=enviado_por, relato=relato.strip())
        a = self.repo.inserir(a)
        avisos: list[str] = []

        # Guarda os arquivos e lê os documentos
        pasta = Path(self.config.pasta_atendimentos) / protocolo / f"baixa_{a.id:04d}"
        pasta.mkdir(parents=True, exist_ok=True)
        doc_ficha: Documento | None = None
        docs_fotos: list[Documento] = []
        if ficha:
            destino = pasta / f"ficha{Path(ficha).suffix.lower()}"
            shutil.copy(ficha, destino)
            a.arquivos.append({"nome": Path(ficha).name, "caminho": _rel(destino),
                               "tipo": "FICHA_PDF" if destino.suffix == ".pdf" else "FICHA_IMAGEM", "rotulo": ""})
            try:
                doc_ficha = ler_documento(destino, "FICHA")
            except ErroDocumento as exc:
                avisos.append(f"Ficha descartada: {exc}")
        for n, (foto, rotulo) in enumerate(fotos or [], start=1):
            rotulo = (rotulo or "").upper().strip()
            rotulo = rotulo if rotulo in ("ANTES", "DEPOIS") else ""
            destino = pasta / f"foto{n}{('_' + rotulo.lower()) if rotulo else ''}{Path(foto).suffix.lower()}"
            shutil.copy(foto, destino)
            try:
                docs_fotos.append(ler_documento(destino, "FOTO", rotulo))
                a.arquivos.append({"nome": Path(foto).name, "caminho": _rel(destino), "tipo": "FOTO", "rotulo": rotulo})
            except ErroDocumento as exc:
                avisos.append(f"Foto descartada: {exc}")

        # IA lê a ficha e as fotos
        lido = self.motor.ler(s, doc_ficha, docs_fotos, a.relato)
        leitura = lido.leitura
        if lido.aviso:
            avisos.append(lido.aviso)
        # o tipo ANTES/DEPOIS que a IA viu completa o rótulo das fotos sem rótulo
        for arq, tipo in zip([x for x in a.arquivos if x["tipo"] == "FOTO"], tipos_das_fotos(leitura, doc_ficha, docs_fotos)):
            if not arq["rotulo"] and tipo in ("ANTES", "DEPOIS"):
                arq["rotulo"] = tipo

        # Regras de decisão e exceções
        av = avaliar(s, leitura, doc_ficha, docs_fotos, a.relato, self.regras, self.pipeline.trechos, lido.motor)
        a.leitura = leitura.model_dump()
        a.verificacoes = [v.como_dict() for v in av.verificacoes]
        a.custo_estimado, a.custo_detalhe = av.custo.total, av.custo.itens
        a.alcada, a.motivo_alcada, a.sla_cumprido = av.alcada, av.motivo_alcada, av.sla_cumprido
        a.motor_ia = lido.motor

        # IA escreve o relatório
        contexto = {
            "solicitacao": {"protocolo": s.protocolo, "categoria": s.categoria, "localizacao": s.localizacao,
                            "resumo": s.resumo, "aberta_em": s.recebido_em, "prazo": s.prazo_retorno},
            "leitura": a.leitura,
            "verificacoes": a.verificacoes,
            "alcada": a.motivo_alcada,
            "custo_estimado": a.custo_estimado,
            "relato_equipe": a.relato,
        }
        relatorio, aviso_rel = self.motor.escrever_relatorio(contexto)
        if aviso_rel:
            avisos.append(aviso_rel)
        a.relatorio = relatorio.model_dump()
        a.avisos_ia = avisos

        # Exceção: falta evidência → volta para a equipe, sem passar pela aprovação
        if av.falta_evidencia:
            a.status = "PENDENTE_EVIDENCIA"
            a.motivo_status = "Falta: " + ", ".join(av.falta_evidencia)
        else:
            a.status = "AGUARDANDO_SUPERVISOR"
            a.motivo_status = a.motivo_alcada
        if anterior:  # a nova baixa substitui a que esperava evidência
            anterior.status, anterior.motivo_status = "SUBSTITUIDA", f"Substituída pela baixa nº {a.id}."
            self.repo.atualizar(anterior)
        a.segundos_processamento = round(time.perf_counter() - inicio, 2)
        self.repo.atualizar(a)

        repo_s = self.pipeline.repo
        repo_s.registrar_evento(s, "BAIXA_RECEBIDA", f"baixa nº {a.id} · canal {canal} · {len(docs_fotos)} foto(s)"
                                + (" · ficha" if doc_ficha else ""))
        repo_s.registrar_evento(s, "BAIXA_ANALISADA",
                                f"resultado {leitura.resultado_servico} · {len(a.bloqueios)} bloqueio(s) · "
                                f"{len(a.alertas)} alerta(s) · {a.alcada} · motor {lido.motor}")
        if a.status == "PENDENTE_EVIDENCIA":
            repo_s.registrar_evento(s, "BAIXA_PENDENTE_EVIDENCIA", a.motivo_status)
            self._enviar("PEDIDO_EVIDENCIA", s, lambda: self.pipeline.notificador.pedido_evidencia(
                a, s, s.equipe_email or self._email_equipe("TRIAGEM_CONSERVACAO"), av.falta_evidencia))
        else:
            repo_s.registrar_evento(s, "BAIXA_AGUARDANDO_SUPERVISOR", a.motivo_alcada)
            self._avisar_aprovador(a, s, "SUPERVISOR")
        log.info("Baixa nº %s de %s → %s (%s, %.1f s)", a.id, protocolo, a.status, lido.motor, a.segundos_processamento)
        return a

    # ------------------------------------------------------------------
    # 2. Decisão humana
    # ------------------------------------------------------------------
    def decidir(
        self,
        atendimento_id: int,
        aprovador: str,
        decisao: str,
        comentario: str = "",
        forcar: bool = False,
        relatorio_tecnico: str | None = None,
        mensagem_solicitante: str | None = None,
    ) -> Atendimento:
        a = self.repo.obter(atendimento_id)
        if a is None:
            raise ErroAprovacao(f"Baixa nº {atendimento_id} não encontrada.")
        if a.status not in PAPEL_DA_ETAPA:
            raise ErroAprovacao(f"A baixa nº {a.id} está '{a.status_descricao}' e não espera aprovação.")
        papel_exigido = PAPEL_DA_ETAPA[a.status]
        papel = self.papel_de(aprovador)
        if papel is None:
            raise ErroAprovacao(f"'{aprovador}' não está na lista de aprovadores (config/campo.yaml).")
        if papel != papel_exigido:
            raise ErroAprovacao(f"Esta etapa exige aprovação de {papel_exigido}; {aprovador} é {papel}.")
        if any(ap["aprovador"].lower() == aprovador.lower() for ap in a.aprovacoes):
            raise ErroAprovacao(f"{aprovador} já decidiu nesta baixa; outra pessoa precisa aprovar esta etapa.")
        decisao = decisao.strip().upper()
        comentario = (comentario or "").strip()
        s = self.pipeline.repo.por_protocolo(a.protocolo)

        if decisao == "DEVOLVER":
            if not comentario:
                raise ErroAprovacao("Para devolver à equipe, escreva o motivo.")
            a.aprovacoes.append({"papel": papel, "aprovador": aprovador, "decisao": "DEVOLVIDO",
                                 "comentario": comentario, "data": agora().isoformat(), "forcou": False})
            a.status, a.motivo_status = "DEVOLVIDO_EQUIPE", f"Devolvido por {aprovador}: {comentario}"
            self.repo.atualizar(a)
            self.pipeline.repo.registrar_evento(s, "BAIXA_DEVOLVIDA", f"baixa nº {a.id} · {aprovador}: {comentario}")
            self._enviar("DEVOLUCAO_EQUIPE", s, lambda: self.pipeline.notificador.devolucao_equipe(
                a, s, s.equipe_email or self._email_equipe("TRIAGEM_CONSERVACAO"), aprovador, comentario))
            return a

        if decisao != "APROVAR":
            raise ErroAprovacao("Decisão deve ser APROVAR ou DEVOLVER.")
        if a.bloqueios and not forcar:
            raise ErroAprovacao("Há verificações com BLOQUEIO. Devolva à equipe ou marque 'Aprovar mesmo com bloqueio' "
                                "e escreva a justificativa.")
        if (a.bloqueios or a.exige_justificativa) and not comentario:
            raise ErroAprovacao("Esta baixa exige justificativa escrita do aprovador (veja as verificações marcadas).")

        editou = False
        if relatorio_tecnico is not None and relatorio_tecnico.strip() and relatorio_tecnico.strip() != a.relatorio.get("relatorio_tecnico", "").strip():
            a.relatorio["relatorio_tecnico"] = relatorio_tecnico.strip()
            editou = True
        if mensagem_solicitante is not None and mensagem_solicitante.strip() and mensagem_solicitante.strip() != a.relatorio.get("mensagem_solicitante", "").strip():
            a.relatorio["mensagem_solicitante"] = mensagem_solicitante.strip()
            editou = True
        a.relatorio_editado = a.relatorio_editado or editou
        a.aprovacoes.append({"papel": papel, "aprovador": aprovador, "decisao": "APROVADO", "comentario": comentario,
                             "data": agora().isoformat(), "forcou": bool(a.bloqueios), "editou_relatorio": editou})

        if papel == "SUPERVISOR" and a.alcada == "SUPERVISOR_ENGENHARIA":
            a.status, a.motivo_status = "AGUARDANDO_ENGENHARIA", f"Aprovado por {aprovador}; {a.motivo_alcada}"
            self.repo.atualizar(a)
            self.pipeline.repo.registrar_evento(s, "BAIXA_AGUARDANDO_ENGENHARIA", f"supervisor {aprovador} aprovou")
            self._avisar_aprovador(a, s, "ENGENHARIA")
            return a
        return self._acao_final(a, s)

    # ------------------------------------------------------------------
    # 3. Ação final (só depois da última aprovação)
    # ------------------------------------------------------------------
    def _acao_final(self, a: Atendimento, s: Solicitacao) -> Atendimento:
        momento = agora()
        a.status = "ENCERRADO"
        a.encerrado_em = momento.isoformat()
        aprovadores = ", ".join(ap["aprovador"] for ap in a.aprovacoes if ap["decisao"] == "APROVADO")
        a.motivo_status = f"Aprovado por {aprovadores}."
        pdf = Path(self.config.pasta_saida) / "relatorios" / f"{s.protocolo}_baixa{a.id:04d}.pdf"
        gerar_pdf(a, s, pdf)
        a.pdf_relatorio = _rel(pdf)
        self.repo.atualizar(a)

        s.status = "CONCLUIDA"
        s.motivo_status = f"Atendimento de campo aprovado (baixa nº {a.id}) por {aprovadores}."
        s.concluida_em = momento.isoformat()
        s.sla_cumprido = a.sla_cumprido
        self.pipeline.repo.atualizar(s)
        self.pipeline.repo.registrar_evento(s, "CONCLUIDA", f"baixa nº {a.id} · aprovada por {aprovadores} · {pdf.name}")

        copias = [self._email_equipe(eq) for eq in self.regras.get("copia_relatorio_final", [])]
        self._enviar("RELATORIO_ENVIADO_EQUIPE", s, lambda: self.pipeline.notificador.encerramento_equipe(
            a, s, s.equipe_email or self._email_equipe("TRIAGEM_CONSERVACAO"), copias, pdf))
        if s.solicitante_email and s.canal != "voz":
            self._enviar("RELATORIO_ENVIADO_SOLICITANTE", s,
                         lambda: self.pipeline.notificador.encerramento_solicitante(a, s, pdf))
        log.info("Baixa nº %s aprovada: %s CONCLUIDA, relatório %s", a.id, s.protocolo, pdf.name)
        return a

    # ------------------------------------------------------------------
    def pendentes(self) -> list[Atendimento]:
        return self.repo.listar(("AGUARDANDO_SUPERVISOR", "AGUARDANDO_ENGENHARIA"))

    def _email_equipe(self, equipe_id: str) -> str:
        try:
            return self.pipeline.roteador.equipe(equipe_id)["email"]
        except KeyError:
            return ""

    def _avisar_aprovador(self, a: Atendimento, s: Solicitacao, papel: str) -> None:
        equipe = "ENGENHARIA_CONSERVACAO" if papel == "ENGENHARIA" else "SUPERVISAO_CONSERVACAO"
        link = f"{self.url_painel}/aprovacoes/{a.id}"
        self._enviar(f"AVISO_APROVACAO_{papel}", s,
                     lambda: self.pipeline.notificador.aprovacao_pendente(a, s, papel, self._email_equipe(equipe), link))

    def _enviar(self, evento: str, s: Solicitacao, montar) -> None:
        try:
            destino = self.pipeline.notificador.enviar(montar(), s.protocolo)
            self.pipeline.repo.registrar_evento(s, evento, destino)
        except Exception as exc:  # e-mail não derruba o fluxo; fica registrado
            log.error("Falha no envio (%s) de %s: %s", evento, s.protocolo, exc)
            self.pipeline.repo.registrar_evento(s, "FALHA_ENVIO", f"{evento}: {exc}")


__all__ = ["FluxoCampo", "ErroAprovacao", "ErroAtendimento", "caminho_absoluto", "contexto_solicitacao", "STATUS_EM_ABERTO"]