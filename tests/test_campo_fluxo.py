"""Fluxo de ponta a ponta da baixa (Sprint 2): registro, exceções, aprovação humana e ação final."""

import email
import email.policy
from datetime import timedelta
from types import SimpleNamespace

import pytest
from conftest import RAIZ, kit, leitura

from motiva_rpa.documentos import ErroDocumento, ler_documento
from motiva_rpa.fluxo_campo import ErroAprovacao, caminho_absoluto
from motiva_rpa.ia_campo import IACampoOpenAI, IACampoRegras
from motiva_rpa.modelos import agora
from motiva_rpa.modelos_campo import ErroAtendimento, LeituraAtendimento


def ler(caminho):
    return email.message_from_bytes(caminho.read_bytes(), policy=email.policy.default)


def no_prazo(protocolo, **kw):
    chegada = agora() - timedelta(minutes=90)
    return leitura(protocolo_ficha=protocolo, data_atendimento=chegada.strftime("%Y-%m-%d"),
                   hora_chegada=chegada.strftime("%H:%M"), hora_saida=(chegada + timedelta(hours=1)).strftime("%H:%M"), **kw)


def test_registra_e_espera_aprovacao_humana(campo, emails_gerados):
    fluxo, ia, protocolo = campo
    ia.resposta = no_prazo(protocolo)
    ficha, fotos = kit()
    a = fluxo.registrar(protocolo, ficha, fotos, canal="web")
    assert a.status == "AGUARDANDO_SUPERVISOR" and a.alcada == "SUPERVISOR"
    assert len(a.arquivos) == 3 and all(caminho_absoluto(x["caminho"]).exists() for x in a.arquivos)
    assert a.relatorio["relatorio_tecnico"] and a.custo_estimado > 0
    _, ficha_lida, fotos_lidas, _ = ia.chamadas[0]
    assert ficha_lida.tipo == "FICHA_PDF" and [f.rotulo for f in fotos_lidas] == ["ANTES", "DEPOIS"]
    assert fluxo.pipeline.repo.por_protocolo(protocolo).status == "ENCAMINHADA"  # nada encerrado ainda
    [aviso] = emails_gerados("aprovacao_pendente")
    assert f"/aprovacoes/{a.id}" in ler(aviso).get_body(("plain",)).get_content()
    eventos = [h["evento"] for h in fluxo.pipeline.repo.historico(protocolo)]
    assert {"BAIXA_RECEBIDA", "BAIXA_ANALISADA", "BAIXA_AGUARDANDO_SUPERVISOR"} <= set(eventos)


def test_aprovacao_executa_a_acao_final(campo, emails_gerados):
    fluxo, ia, protocolo = campo
    ia.resposta = no_prazo(protocolo)
    a = fluxo.registrar(protocolo, *kit())
    a = fluxo.decidir(a.id, "Ana Paula Souza", "APROVAR", relatorio_tecnico="Texto revisado pela supervisora.")
    assert a.status == "ENCERRADO" and a.relatorio_editado and a.relatorio["relatorio_tecnico"] == "Texto revisado pela supervisora."
    assert caminho_absoluto(a.pdf_relatorio).read_bytes()[:4] == b"%PDF"
    s = fluxo.pipeline.repo.por_protocolo(protocolo)
    assert s.status == "CONCLUIDA" and s.concluida_em and s.sla_cumprido is True
    [equipe] = emails_gerados("encerramento_equipe")
    [solicitante] = emails_gerados("encerramento_solicitante")
    msg = ler(solicitante)
    assert msg["To"] == "usuario@exemplo.example"
    assert [p.get_filename() for p in msg.iter_attachments()] == [f"{protocolo}_baixa{a.id:04d}.pdf"]
    assert "cco@example.com" in ler(equipe)["Cc"]
    with pytest.raises(ErroAtendimento) as exc:
        fluxo.registrar(protocolo, *kit())
    assert exc.value.codigo == "JA_ENCERRADA"


def test_alcada_exige_supervisor_e_depois_engenharia(campo):
    fluxo, ia, protocolo = campo
    ia.resposta = no_prazo(protocolo, horas_interdicao=6)
    a = fluxo.registrar(protocolo, *kit())
    assert a.alcada == "SUPERVISOR_ENGENHARIA"
    with pytest.raises(ErroAprovacao, match="exige aprovação de SUPERVISOR"):
        fluxo.decidir(a.id, "Eng. Beatriz Lima", "APROVAR")
    a = fluxo.decidir(a.id, "Carlos Menezes", "APROVAR")
    assert a.status == "AGUARDANDO_ENGENHARIA"
    assert fluxo.pipeline.repo.por_protocolo(protocolo).status == "ENCAMINHADA"
    with pytest.raises(ErroAprovacao, match="exige aprovação de ENGENHARIA"):
        fluxo.decidir(a.id, "Ana Paula Souza", "APROVAR")
    a = fluxo.decidir(a.id, "Eng. Beatriz Lima", "APROVAR")
    assert a.status == "ENCERRADO" and [ap["papel"] for ap in a.aprovacoes] == ["SUPERVISOR", "ENGENHARIA"]


def test_bloqueio_so_aprova_forcando_com_justificativa(campo):
    fluxo, ia, protocolo = campo
    ia.resposta = no_prazo(protocolo, resultado_servico="NAO_CONCLUIDO")
    a = fluxo.registrar(protocolo, *kit())
    assert a.bloqueios and a.status == "AGUARDANDO_SUPERVISOR"
    with pytest.raises(ErroAprovacao, match="BLOQUEIO"):
        fluxo.decidir(a.id, "Ana Paula Souza", "APROVAR", "ok")
    with pytest.raises(ErroAprovacao, match="justificativa"):
        fluxo.decidir(a.id, "Ana Paula Souza", "APROVAR", forcar=True)
    a = fluxo.decidir(a.id, "Ana Paula Souza", "APROVAR", "Vistoria no local confirmou o reparo.", forcar=True)
    assert a.status == "ENCERRADO" and a.aprovacoes[0]["forcou"]


def test_devolver_mantem_a_solicitacao_aberta(campo, emails_gerados):
    fluxo, ia, protocolo = campo
    ia.resposta = no_prazo(protocolo, resultado_servico="PARCIAL")
    a = fluxo.registrar(protocolo, *kit())
    with pytest.raises(ErroAprovacao, match="motivo"):
        fluxo.decidir(a.id, "Ana Paula Souza", "DEVOLVER")
    a = fluxo.decidir(a.id, "Ana Paula Souza", "DEVOLVER", "Buraco ainda aberto na foto depois.")
    assert a.status == "DEVOLVIDO_EQUIPE"
    assert fluxo.pipeline.repo.por_protocolo(protocolo).status == "ENCAMINHADA"
    assert len(emails_gerados("devolucao_equipe")) == 1
    ia.resposta = no_prazo(protocolo)
    assert fluxo.registrar(protocolo, *kit()).status == "AGUARDANDO_SUPERVISOR"  # a equipe pode reenviar


def test_justificativa_obrigatoria_quando_a_regra_pede(campo):
    fluxo, ia, protocolo = campo
    ia.resposta = no_prazo(protocolo, resultado_servico="INCONCLUSIVO")
    a = fluxo.registrar(protocolo, *kit())
    with pytest.raises(ErroAprovacao, match="justificativa"):
        fluxo.decidir(a.id, "Ana Paula Souza", "APROVAR")


def test_aprovadores_validos(campo):
    fluxo, ia, protocolo = campo
    ia.resposta = no_prazo(protocolo)
    a = fluxo.registrar(protocolo, *kit())
    with pytest.raises(ErroAprovacao, match="lista de aprovadores"):
        fluxo.decidir(a.id, "Fulano Qualquer", "APROVAR")
    with pytest.raises(ErroAprovacao, match="APROVAR ou DEVOLVER"):
        fluxo.decidir(a.id, "Ana Paula Souza", "TALVEZ")
    with pytest.raises(ErroAprovacao, match="não encontrada"):
        fluxo.decidir(999, "Ana Paula Souza", "APROVAR")


def test_excecoes_de_entrada(campo):
    fluxo, ia, protocolo = campo
    with pytest.raises(ErroAtendimento) as exc:
        fluxo.registrar("CNS-1999-000001", *kit())
    assert exc.value.codigo == "PROTOCOLO_INEXISTENTE"
    ia.resposta = no_prazo(protocolo)
    fluxo.registrar(protocolo, *kit())
    with pytest.raises(ErroAtendimento) as exc:
        fluxo.registrar(protocolo, *kit())
    assert exc.value.codigo == "BAIXA_EM_ANDAMENTO"


def test_falta_de_evidencia_nao_entra_na_fila_e_e_substituida(campo, emails_gerados):
    fluxo, ia, protocolo = campo
    ia.resposta = no_prazo(protocolo)
    ficha, fotos = kit()
    a = fluxo.registrar(protocolo, ficha, fotos[:1])  # só a foto ANTES
    assert a.status == "PENDENTE_EVIDENCIA" and a not in fluxo.pendentes()
    assert len(emails_gerados("pedido_evidencia")) == 1
    b = fluxo.registrar(protocolo, ficha, fotos)
    assert b.status == "AGUARDANDO_SUPERVISOR" and fluxo.repo.obter(a.id).status == "SUBSTITUIDA"


def test_contingencia_quando_a_ia_de_campo_falha(campo):
    fluxo, ia, protocolo = campo
    ia.erro = TimeoutError("sem rede")
    a = fluxo.registrar(protocolo, *kit())
    assert a.motor_ia == "regras (contingência)" and any("OpenAI indisponível" in x for x in a.avisos_ia)
    assert a.leitura["materiais"]  # a ficha em PDF foi lida por regras
    assert any(v["codigo"] == "LEITURA_IA" and v["exige_justificativa"] for v in a.verificacoes)


def test_ficha_ilegivel_vira_aviso(campo, tmp_path):
    fluxo, ia, protocolo = campo
    ruim = tmp_path / "ficha.pdf"
    ruim.write_bytes(b"isto nao e um pdf")
    ia.resposta = no_prazo(protocolo)
    a = fluxo.registrar(protocolo, ruim, kit()[1])
    assert any("Ficha descartada" in x for x in a.avisos_ia)


def test_documentos():
    ficha = ler_documento(RAIZ / "amostras/campo/A_buraco_bandeirantes_ok/ficha.pdf", "FICHA")
    assert "CNS-2026-000001" in ficha.texto and not ficha.pdf_sem_texto
    foto_ficha = ler_documento(RAIZ / "amostras/campo/B_defensa_dutra_engenharia/ficha_foto.jpg", "FICHA")
    assert foto_ficha.tipo == "FICHA_IMAGEM" and max(foto_ficha.largura, foto_ficha.altura) <= 1600
    with pytest.raises(ErroDocumento):
        ler_documento(RAIZ / "README.md", "FOTO")
    with pytest.raises(ErroDocumento):
        ler_documento(RAIZ / "amostras/campo/A_buraco_bandeirantes_ok/ficha.pdf", "FOTO")


def test_leitor_de_regras_le_a_ficha_parcial():
    from motiva_rpa.modelos import Solicitacao

    doc = ler_documento(RAIZ / "amostras/campo/D_bueiro_raposo_nao_concluido/ficha.pdf", "FICHA")
    l = IACampoRegras().ler(Solicitacao(protocolo="CNS-2026-000004"), doc, [], "")
    assert l.resultado_servico == "PARCIAL" and l.km == 92 and "hidrojato" in l.pendencias
    assert l.categoria_servico == "DRENAGEM_TALUDES" and l.servico_declarado_concluido is False
    # valor quebrado em duas linhas pelo extrator e "Materiais:" vazio antes de outro rótulo
    assert l.servico_executado.endswith("galeria não realizada.") and l.horas_interdicao == 1.0


def test_ia_de_campo_envia_imagens_e_usa_structured_outputs():
    from motiva_rpa.documentos import Documento
    from motiva_rpa.modelos import Solicitacao

    chamadas = []

    def parse(**kwargs):
        chamadas.append(kwargs)
        parsed = leitura() if kwargs["response_format"] is LeituraAtendimento else None
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed, refusal=None))])

    cliente = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    ia = IACampoOpenAI("k", "gpt-teste", RAIZ / "prompts/leitura_atendimento.md", RAIZ / "prompts/relatorio_atendimento.md",
                       cliente=cliente)
    ficha = Documento(nome="ficha.jpg", tipo="FICHA_IMAGEM", imagem_base64="AAA")
    escaneada = Documento(nome="f.pdf", tipo="FICHA_PDF", pdf_base64="BBB")
    foto = Documento(nome="d.jpg", tipo="FOTO", rotulo="DEPOIS", imagem_base64="CCC")
    ia.ler(Solicitacao(protocolo="CNS-1", categoria="PAVIMENTO"), ficha, [foto], "relato")
    conteudo = chamadas[0]["messages"][1]["content"]
    imagens = [c for c in conteudo if c["type"] == "image_url"]
    assert len(imagens) == 2 and imagens[0]["image_url"]["url"].startswith("data:image/jpeg;base64,AAA")
    assert any("Imagem 2" in c.get("text", "") and "DEPOIS" in c.get("text", "") for c in conteudo)
    assert chamadas[0]["response_format"] is LeituraAtendimento
    ia.ler(Solicitacao(protocolo="CNS-1", categoria="PAVIMENTO"), escaneada, [foto], "")
    assert any(c["type"] == "file" and c["file"]["file_data"].endswith("BBB") for c in chamadas[1]["messages"][1]["content"])