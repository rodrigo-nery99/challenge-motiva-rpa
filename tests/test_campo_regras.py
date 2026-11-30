"""Regras de decisão e exceções da baixa (Sprint 2)."""

from datetime import timedelta

from conftest import RAIZ, leitura

from motiva_rpa.documentos import Documento
from motiva_rpa.modelos import Solicitacao, agora
from motiva_rpa.modelos_campo import AnaliseFoto, MaterialUsado
from motiva_rpa.regras_campo import avaliar, brl, carregar_regras, estimar_custo
from motiva_rpa.trechos import CadastroTrechos

REGRAS = carregar_regras(RAIZ / "config" / "campo.yaml")
TRECHOS = CadastroTrechos(RAIZ / "dados" / "trechos_motiva.csv")
FICHA = Documento(nome="ficha.pdf", tipo="FICHA_PDF", texto="…")
FOTOS = [Documento(nome="a.jpg", tipo="FOTO", rotulo="ANTES", imagem_base64="x"),
         Documento(nome="d.jpg", tipo="FOTO", rotulo="DEPOIS", imagem_base64="x")]


def solicitacao(**kw) -> Solicitacao:
    aberta = agora() - timedelta(hours=10)
    base = dict(protocolo="CNS-2026-000001", categoria="PAVIMENTO", status="ENCAMINHADA", rodovia="SP-280", km=45.3,
                recebido_em=aberta.isoformat(), prazo_retorno=(aberta + timedelta(hours=24)).isoformat())
    base.update(kw)
    return Solicitacao(**base)


def hoje(**kw):
    """Leitura com data/hora de chegada dentro do prazo."""
    chegada = agora() - timedelta(hours=2)
    base = dict(protocolo_ficha="CNS-2026-000001", data_atendimento=chegada.strftime("%Y-%m-%d"),
                hora_chegada=chegada.strftime("%H:%M"), hora_saida=(chegada + timedelta(hours=1)).strftime("%H:%M"))
    base.update(kw)
    return leitura(**base)


def rodar(l, s=None, ficha=FICHA, fotos=FOTOS, relato="", motor="openai:teste"):
    return avaliar(s or solicitacao(), l, ficha, fotos, relato, REGRAS, TRECHOS, motor)


def por_codigo(av, codigo):
    return next(v for v in av.verificacoes if v.codigo == codigo)


def test_atendimento_completo_so_precisa_do_supervisor():
    av = rodar(hoje())
    assert not [v for v in av.verificacoes if v.severidade != "OK"], [v for v in av.verificacoes if v.severidade != "OK"]
    assert av.alcada == "SUPERVISOR" and av.sla_cumprido is True and av.falta_evidencia == []


def test_regra_de_alcada_por_custo_categoria_e_interdicao():
    caro = hoje(materiais=[MaterialUsado(codigo="DEFENSA_M", descricao="defensa", quantidade=20, unidade="m")])
    av = rodar(caro)
    assert av.alcada == "SUPERVISOR_ENGENHARIA" and "R$ 8.780,00" in av.motivo_alcada  # 20 m × R$ 420 + 1 h de equipe
    assert rodar(hoje(), s=solicitacao(categoria="DISPOSITIVOS_SEGURANCA")).alcada == "SUPERVISOR_ENGENHARIA"
    assert rodar(hoje(horas_interdicao=5)).alcada == "SUPERVISOR_ENGENHARIA"


def test_custo_converte_kg_para_tonelada_e_soma_mao_de_obra():
    l = leitura(materiais=[MaterialUsado(codigo="MASSA_ASFALTICA_T", descricao="CBUQ", quantidade=500, unidade="kg")],
                hora_chegada="08:00", hora_saida="09:30")
    c = estimar_custo(l, REGRAS)
    assert c.horas_equipe == 1.5 and c.total == 0.5 * 650 + 1.5 * 380
    assert brl(1234.5) == "R$ 1.234,50"


def test_ficha_de_outro_protocolo_bloqueia():
    assert por_codigo(rodar(hoje(protocolo_ficha="CNS-2026-000099")), "PROTOCOLO_FICHA").severidade == "BLOQUEIO"


def test_local_diferente():
    assert por_codigo(rodar(hoje(km=46.3)), "LOCAL").severidade == "ALERTA"
    assert por_codigo(rodar(hoje(km=60)), "LOCAL").severidade == "BLOQUEIO"
    assert por_codigo(rodar(hoje(rodovia="Raposo Tavares")), "LOCAL").severidade == "BLOQUEIO"


def test_km_do_carimbo_da_foto_quando_a_ficha_nao_tem():
    fotos = [AnaliseFoto(indice=1, tipo="DEPOIS", descricao="", problema_visivel=False, sinalizacao_obra_visivel=None,
                         carimbo_data_hora=None, carimbo_local="SP-280 km 45+300 Interior")]
    v = por_codigo(rodar(hoje(km=None, rodovia=None, fotos=fotos)), "LOCAL")
    assert v.severidade == "OK" and "carimbo" in v.detalhe.lower()


def test_sem_foto_depois_e_excecao_de_evidencia():
    av = rodar(hoje(), fotos=[FOTOS[0]])
    assert av.falta_evidencia == ["foto DEPOIS do serviço"]
    av = rodar(hoje(), ficha=None, fotos=FOTOS, relato="")
    assert "ficha de atendimento ou relato do serviço" in av.falta_evidencia
    assert rodar(hoje(), ficha=None, fotos=FOTOS, relato="Tapei o buraco").falta_evidencia == []


def test_rotulo_vem_da_ia_quando_a_equipe_nao_informa():
    sem_rotulo = [Documento(nome="1.jpg", tipo="FOTO", imagem_base64="x"), Documento(nome="2.jpg", tipo="FOTO", imagem_base64="x")]
    assert rodar(hoje(), fotos=sem_rotulo).falta_evidencia == []  # a IA viu ANTES e DEPOIS


def test_resultado_nas_fotos():
    assert por_codigo(rodar(hoje(resultado_servico="NAO_CONCLUIDO")), "RESULTADO").severidade == "BLOQUEIO"
    assert por_codigo(rodar(hoje(resultado_servico="PARCIAL")), "RESULTADO").severidade == "BLOQUEIO"
    inconclusivo = por_codigo(rodar(hoje(resultado_servico="INCONCLUSIVO")), "RESULTADO")
    assert inconclusivo.severidade == "ALERTA" and inconclusivo.exige_justificativa
    diverge = por_codigo(rodar(hoje(resultado_servico="NAO_CONCLUIDO", servico_declarado_concluido=True)), "RESULTADO")
    assert "fotos não confirmam" in diverge.detalhe


def test_servico_de_outra_categoria_gera_alerta():
    assert por_codigo(rodar(hoje(categoria_servico="SINALIZACAO")), "SERVICO").severidade == "ALERTA"


def test_sla_vencido_exige_justificativa_so_quando_a_equipe_nao_explicou():
    s = solicitacao(prazo_retorno=(agora() - timedelta(hours=5)).isoformat())
    sem = por_codigo(rodar(hoje(), s=s), "SLA")
    assert sem.severidade == "ALERTA" and sem.exige_justificativa
    com = por_codigo(rodar(hoje(justificativa_atraso="Chuva forte"), s=s), "SLA")
    assert com.severidade == "ALERTA" and not com.exige_justificativa and "Chuva forte" in com.detalhe
    assert rodar(hoje(), s=s).sla_cumprido is False


def test_foto_anterior_a_abertura_da_solicitacao():
    antiga = (agora() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M")
    fotos = [AnaliseFoto(indice=2, tipo="DEPOIS", descricao="", problema_visivel=False, sinalizacao_obra_visivel=True,
                         carimbo_data_hora=antiga, carimbo_local=None)]
    assert por_codigo(rodar(hoje(fotos=fotos)), "DATA_FOTOS").severidade == "ALERTA"


def test_interdicao_sem_sinalizacao_de_obra():
    fotos = [AnaliseFoto(indice=2, tipo="DEPOIS", descricao="", problema_visivel=False, sinalizacao_obra_visivel=False,
                         carimbo_data_hora=None, carimbo_local=None)]
    assert por_codigo(rodar(hoje(sinalizacao_obra=False, fotos=fotos)), "SEGURANCA").severidade == "ALERTA"


def test_leitura_sem_ia_ou_com_baixa_confianca_exige_conferencia():
    assert por_codigo(rodar(hoje(), motor="regras (sem OpenAI)"), "LEITURA_IA").exige_justificativa
    assert por_codigo(rodar(hoje(confianca_leitura=0.4)), "LEITURA_IA").severidade == "ALERTA"


def test_solicitacao_nao_encaminhada_gera_alerta():
    assert por_codigo(rodar(hoje(), s=solicitacao(status="EM_TRIAGEM")), "SITUACAO").severidade == "ALERTA"