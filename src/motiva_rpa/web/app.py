"""Painel web da Sprint 2 (FastAPI + Jinja2).

Rodar:  python main.py web     →  http://localhost:8000

- Painel: solicitações abertas, baixas aguardando aprovação, últimas decisões.
- Registrar baixa: a equipe (ou o CCO) envia ficha + fotos → dispara o fluxo.
- Aprovação: o supervisor (e a engenharia, quando a alçada exige) vê as fotos,
  o que a IA leu, as verificações e o relatório; pode editar o texto, aprovar
  ou devolver à equipe.

O mesmo servidor expõe a API da Sprint 1 e as ferramentas do agente de voz
(/voz/..., /docs).
"""

from __future__ import annotations

import shutil
import tempfile
from urllib.parse import urlencode
from collections import Counter
from pathlib import Path
from typing import Optional

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import agente_voz
from ..api import criar_app
from ..fluxo_campo import ErroAprovacao, FluxoCampo, PAPEL_DA_ETAPA, caminho_absoluto
from ..modelos import CATEGORIAS, STATUS, URGENCIAS, agora, formatar_km
from ..modelos_campo import RESULTADOS, STATUS_ATENDIMENTO, STATUS_EM_ABERTO, ErroAtendimento
from ..notificacao import formatar_data
from ..regras_campo import CATEGORIAS_CONSERVACAO, brl

PASTA = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(PASTA / "templates"))
templates.env.globals.update(
    CATEGORIAS=CATEGORIAS, URGENCIAS=URGENCIAS, STATUS=STATUS, STATUS_ATENDIMENTO=STATUS_ATENDIMENTO,
    RESULTADOS=RESULTADOS, data=formatar_data, brl=brl, km=formatar_km,
)


def criar_app_web(fluxo: FluxoCampo | None = None):
    fluxo = fluxo or FluxoCampo.criar()
    app = criar_app(fluxo.pipeline)  # API da Sprint 1 + agente de voz no mesmo servidor
    agente_voz.configurar_campo(fluxo)
    app.title = "Motiva — Robô de Conservação Rodoviária (Sprints 1 e 2)"
    app.mount("/static", StaticFiles(directory=str(PASTA / "static")), name="static")
    repo_s, repo_a = fluxo.pipeline.repo, fluxo.repo

    def render(request: Request, nome: str, **ctx):
        return templates.TemplateResponse(request, nome, {"motor": fluxo.motor.nome, **ctx})

    # ------------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def painel(request: Request):
        solicitacoes = repo_s.listar(limite=500)
        baixas = repo_a.listar(limite=500)
        abertas = [s for s in solicitacoes if s.status in ("ENCAMINHADA", "EM_TRIAGEM", "PENDENTE_INFORMACAO")
                   and s.categoria in CATEGORIAS_CONSERVACAO]
        em_aberto = {a.protocolo: a for a in reversed(baixas) if a.status in STATUS_EM_ABERTO}
        hoje = agora().date().isoformat()
        contagem = Counter(a.status for a in baixas)
        kpis = {
            "abertas": len(abertas),
            "supervisor": contagem["AGUARDANDO_SUPERVISOR"],
            "engenharia": contagem["AGUARDANDO_ENGENHARIA"],
            "evidencia": contagem["PENDENTE_EVIDENCIA"],
            "encerradas_hoje": sum(1 for a in baixas if a.status == "ENCERRADO" and (a.encerrado_em or "").startswith(hoje)),
            "devolvidas": contagem["DEVOLVIDO_EQUIPE"],
        }
        return render(request, "painel.html", kpis=kpis, abertas=abertas, em_aberto=em_aberto,
                      pendentes=fluxo.pendentes(), recentes=baixas[:12])

    @app.get("/aprovacoes", response_class=HTMLResponse, include_in_schema=False)
    def aprovacoes(request: Request):
        return render(request, "aprovacoes.html", pendentes=fluxo.pendentes())

    # ------------------------------------------------------------------
    @app.get("/baixas/nova", response_class=HTMLResponse, include_in_schema=False)
    def nova_baixa(request: Request, protocolo: str = "", erro: str = ""):
        abertas = [s for s in repo_s.listar(limite=500)
                   if s.status in ("ENCAMINHADA", "EM_TRIAGEM", "PENDENTE_INFORMACAO") and s.categoria in CATEGORIAS_CONSERVACAO]
        return render(request, "nova_baixa.html", abertas=abertas, protocolo=protocolo, erro=erro)

    @app.post("/baixas", include_in_schema=False)
    async def registrar_baixa(
        request: Request,
        protocolo: str = Form(...),
        enviado_por: str = Form(""),
        relato: str = Form(""),
        ficha: Optional[UploadFile] = File(None),
        fotos_antes: Optional[list[UploadFile]] = File(None),
        fotos_depois: Optional[list[UploadFile]] = File(None),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)

            def salvar(arq: UploadFile | None, nome: str) -> Path | None:
                if arq is None or not arq.filename:
                    return None
                destino = pasta / f"{nome}{Path(arq.filename).suffix.lower()}"
                with destino.open("wb") as f:
                    shutil.copyfileobj(arq.file, f)
                return destino if destino.stat().st_size else None

            caminho_ficha = salvar(ficha, "ficha")
            fotos = [(p, "ANTES") for i, a in enumerate(fotos_antes or []) if (p := salvar(a, f"antes{i}"))]
            fotos += [(p, "DEPOIS") for i, a in enumerate(fotos_depois or []) if (p := salvar(a, f"depois{i}"))]
            try:
                atendimento = fluxo.registrar(protocolo, caminho_ficha, fotos, relato, canal="web",
                                              enviado_por=enviado_por or None)
            except ErroAtendimento as exc:
                return RedirectResponse("/baixas/nova?" + urlencode({"protocolo": protocolo, "erro": exc.mensagem}),
                                        status_code=303)
        return RedirectResponse(f"/baixas/{atendimento.id}", status_code=303)

    # ------------------------------------------------------------------
    @app.get("/baixas/{atendimento_id}", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/aprovacoes/{atendimento_id}", response_class=HTMLResponse, include_in_schema=False)
    def detalhe(request: Request, atendimento_id: int, erro: str = "", ok: str = ""):
        a = repo_a.obter(atendimento_id)
        if a is None:
            raise HTTPException(404, "Baixa não encontrada")
        s = repo_s.por_protocolo(a.protocolo)
        papel = PAPEL_DA_ETAPA.get(a.status)
        aprovadores = [ap for ap in fluxo.aprovadores if ap["papel"] == papel]
        historico = repo_s.historico(a.protocolo)
        # liga cada foto à análise que a IA fez dela (a IA numera as imagens na ordem de envio)
        deslocamento = 1 if any(x["tipo"] == "FICHA_IMAGEM" for x in a.arquivos) else 0
        analises = {f["indice"]: f for f in a.leitura.get("fotos", [])}
        fotos, ficha, n = [], None, 0
        for i, arq in enumerate(a.arquivos):
            if arq["tipo"] == "FOTO":
                n += 1
                fotos.append({"i": i, **arq, "analise": analises.get(n + deslocamento)})
            else:
                ficha = {"i": i, **arq, "analise": analises.get(1) if arq["tipo"] == "FICHA_IMAGEM" else None}
        return render(request, "detalhe.html", a=a, s=s, papel=papel, aprovadores=aprovadores, fotos=fotos,
                      ficha=ficha, historico=historico, erro=erro, ok=ok, outras=repo_a.por_protocolo(a.protocolo))

    @app.post("/baixas/{atendimento_id}/decisao", include_in_schema=False)
    def decidir(
        atendimento_id: int,
        aprovador: str = Form(...),
        decisao: str = Form(...),
        comentario: str = Form(""),
        forcar: Optional[str] = Form(None),
        relatorio_tecnico: Optional[str] = Form(None),
        mensagem_solicitante: Optional[str] = Form(None),
    ):
        try:
            a = fluxo.decidir(atendimento_id, aprovador, decisao, comentario, forcar=bool(forcar),
                              relatorio_tecnico=relatorio_tecnico, mensagem_solicitante=mensagem_solicitante)
        except ErroAprovacao as exc:
            return RedirectResponse(f"/baixas/{atendimento_id}?" + urlencode({"erro": str(exc)}), status_code=303)
        mensagens = {
            "ENCERRADO": "Aprovado. Solicitação encerrada, relatório gerado e e-mails enviados.",
            "AGUARDANDO_ENGENHARIA": "Aprovado pelo supervisor. Agora aguarda a engenharia (alçada).",
            "DEVOLVIDO_EQUIPE": "Devolvido à equipe. A solicitação continua aberta.",
        }
        return RedirectResponse(f"/baixas/{atendimento_id}?" + urlencode({"ok": mensagens.get(a.status, a.status)}),
                                status_code=303)

    # ------------------------------------------------------------------
    @app.get("/arquivos/{atendimento_id}/{indice}", include_in_schema=False)
    def arquivo(atendimento_id: int, indice: int):
        a = repo_a.obter(atendimento_id)
        if a is None or not 0 <= indice < len(a.arquivos):
            raise HTTPException(404)
        caminho = caminho_absoluto(a.arquivos[indice]["caminho"])
        base = Path(fluxo.config.pasta_atendimentos).resolve()
        if not caminho.resolve().is_relative_to(base) or not caminho.exists():
            raise HTTPException(404)
        return FileResponse(caminho)

    @app.get("/relatorios/{atendimento_id}.pdf", include_in_schema=False)
    def relatorio(atendimento_id: int):
        a = repo_a.obter(atendimento_id)
        if a is None or not a.pdf_relatorio:
            raise HTTPException(404)
        return FileResponse(caminho_absoluto(a.pdf_relatorio), media_type="application/pdf",
                            filename=Path(a.pdf_relatorio).name)

    return app


app = None  # criado sob demanda por python main.py web (uvicorn usa a fábrica abaixo)


def fabrica():
    return criar_app_web()