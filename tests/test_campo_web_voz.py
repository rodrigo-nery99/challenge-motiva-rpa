"""Painel web e agente de voz (Sprint 2)."""

from datetime import timedelta

import pytest
from conftest import RAIZ, kit, leitura
from fastapi.testclient import TestClient

from motiva_rpa import agente_voz
from motiva_rpa.ganho import calcular, executar
from motiva_rpa.modelos import agora
from motiva_rpa.web.app import criar_app_web


def no_prazo(protocolo, **kw):
    chegada = agora() - timedelta(minutes=90)
    return leitura(protocolo_ficha=protocolo, data_atendimento=chegada.strftime("%Y-%m-%d"),
                   hora_chegada=chegada.strftime("%H:%M"), hora_saida=(chegada + timedelta(hours=1)).strftime("%H:%M"), **kw)


@pytest.fixture
def cliente(campo):
    fluxo, ia, protocolo = campo
    c = TestClient(criar_app_web(fluxo))
    yield c, fluxo, ia, protocolo
    agente_voz.configurar(None)
    agente_voz.configurar_campo(None)


def enviar(c, protocolo, nome_kit="A_buraco_bandeirantes_ok", com_depois=True):
    ficha, fotos = kit(nome_kit)
    arquivos = [("ficha", (ficha.name, ficha.read_bytes(), "application/pdf")),
                ("fotos_antes", ("antes.jpg", fotos[0][0].read_bytes(), "image/jpeg"))]
    if com_depois:
        arquivos.append(("fotos_depois", ("depois.jpg", fotos[1][0].read_bytes(), "image/jpeg")))
    return c.post("/baixas", data={"protocolo": protocolo, "relato": "feito"}, files=arquivos, follow_redirects=False)


def test_painel_e_fluxo_completo_pela_interface(cliente):
    c, fluxo, ia, protocolo = cliente
    ia.resposta = no_prazo(protocolo, resultado_servico="INCONCLUSIVO")
    assert c.get("/").status_code == 200
    assert protocolo in c.get(f"/baixas/nova?protocolo={protocolo}").text

    r = enviar(c, protocolo)
    assert r.status_code == 303 and r.headers["location"].startswith("/baixas/")
    atendimento_id = int(r.headers["location"].rsplit("/", 1)[1])
    pagina = c.get(f"/aprovacoes/{atendimento_id}").text
    assert "Decisão — Supervisor" in pagina and "Ana Paula Souza" in pagina and "obrigatória" in pagina
    assert c.get(f"/arquivos/{atendimento_id}/1").headers["content-type"] == "image/jpeg"
    assert c.get(f"/arquivos/{atendimento_id}/99").status_code == 404

    # sem justificativa: recusa e mostra o motivo
    r = c.post(f"/baixas/{atendimento_id}/decisao", data={"aprovador": "Ana Paula Souza", "decisao": "APROVAR"},
               follow_redirects=False)
    assert "erro=" in r.headers["location"]
    r = c.post(f"/baixas/{atendimento_id}/decisao",
               data={"aprovador": "Ana Paula Souza", "decisao": "APROVAR", "comentario": "Conferi as fotos."})
    assert "Aprovado. Solicitação encerrada" in r.text
    pdf = c.get(f"/relatorios/{atendimento_id}.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert fluxo.pipeline.repo.por_protocolo(protocolo).status == "CONCLUIDA"


def test_interface_mostra_excecoes(cliente):
    c, fluxo, ia, protocolo = cliente
    r = c.post("/baixas", data={"protocolo": "CNS-1999-000001"}, follow_redirects=False)
    assert "erro=" in r.headers["location"] and "PROTOCOLO" not in r.headers["location"] and "existe+solicita" in r.headers["location"]
    ia.resposta = no_prazo(protocolo)
    r = enviar(c, protocolo, com_depois=False)
    pagina = c.get(r.headers["location"]).text
    assert "Exceção:" in pagina and "foto DEPOIS" in pagina


def test_agente_de_voz_registra_consulta_e_decide(cliente):
    c, fluxo, ia, protocolo = cliente
    assert agente_voz.registrar_baixa_campo("CNS-1999-000001")["codigo"] == "PROTOCOLO_INEXISTENTE"
    assert agente_voz.registrar_baixa_campo(protocolo, fotos_depois=["/nao/existe.jpg"])["codigo"] == "ARQUIVO_NAO_RECEBIDO"

    ia.resposta = no_prazo(protocolo)
    r = agente_voz.registrar_baixa_campo(protocolo, relato="Tapei o buraco")  # sem fotos
    assert r["status"] == "PENDENTE_EVIDENCIA" and "foto DEPOIS" in r["mensagem_para_falar"]

    ficha, fotos = kit()
    r = agente_voz.executar_ferramenta("registrar_baixa_campo", {
        "protocolo": protocolo, "relato": "Tapei o buraco", "ficha": str(ficha),
        "fotos_antes": [str(fotos[0][0])], "fotos_depois": [str(fotos[1][0])]})
    assert r["status"] == "AGUARDANDO_SUPERVISOR" and "aguardando aprovação do supervisor" in r["mensagem_para_falar"]
    assert fluxo.repo.obter(r["baixa_id"]).canal == "voz"
    assert agente_voz.consultar_baixa(protocolo)["status"] == "AGUARDANDO_SUPERVISOR"
    assert agente_voz.listar_baixas_pendentes()["total"] == 1
    d = agente_voz.decidir_baixa(r["baixa_id"], "Ana Paula Souza", "APROVAR")
    assert d["sucesso"] and d["status"] == "ENCERRADO"


def test_voz_nao_forca_bloqueio(cliente):
    c, fluxo, ia, protocolo = cliente
    ia.resposta = no_prazo(protocolo, resultado_servico="NAO_CONCLUIDO")
    ficha, fotos = kit()
    r = agente_voz.registrar_baixa_campo(protocolo, ficha=str(ficha), fotos_antes=[str(fotos[0][0])],
                                         fotos_depois=[str(fotos[1][0])])
    assert "bloqueante" in r["mensagem_para_falar"]
    d = agente_voz.decidir_baixa(r["baixa_id"], "Ana Paula Souza", "APROVAR", "ok")
    assert not d["sucesso"] and "painel" in d["mensagem_para_falar"]


def test_ferramentas_de_voz_batem_com_as_funcoes():
    import inspect

    nomes = [f["name"] for f in agente_voz.FERRAMENTAS]
    assert {"registrar_baixa_campo", "consultar_baixa", "listar_baixas_pendentes", "decidir_baixa"} <= set(nomes)
    for f in agente_voz.FERRAMENTAS:
        parametros = set(inspect.signature(getattr(agente_voz, f["name"])).parameters)
        assert set(f["parameters"]["properties"]) <= parametros



def test_estimativa_de_ganho(tmp_path):
    import yaml

    premissas = yaml.safe_load((RAIZ / "config" / "premissas_ganho.yaml").read_text(encoding="utf-8"))
    r = calcular(premissas, segundos_robo=12)
    assert r["min_manual"] == sum(e["manual"] for e in premissas["etapas"])
    assert 0 < r["min_auto"] < r["min_manual"] and r["economia_mes"] > 0
    _, destino = executar(destino=tmp_path / "ganho.md", segundos_robo=12)
    texto = destino.read_text(encoding="utf-8")
    assert "Tempo de pessoas por baixa" in texto and "12 s por baixa (medido)" in texto        