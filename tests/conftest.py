import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from motiva_rpa.config import Config  # noqa: E402
from motiva_rpa.ia import ClassificadorRegras, MotorIA  # noqa: E402
from motiva_rpa.modelos import AnaliseSolicitacao  # noqa: E402
from motiva_rpa.pipeline import Pipeline  # noqa: E402


def analise(**alteracoes) -> AnaliseSolicitacao:
    """AnaliseSolicitacao com valores padrão — os testes mudam só o que importa."""
    base = dict(
        categoria="PAVIMENTO", urgencia="MEDIA", confianca=0.92,
        justificativa="teste", resumo="Buraco no acostamento", rodovia="SP-280", km=45.3, sentido="interior",
        local_na_via="acostamento", referencia=None, cidade=None, uf=None, obstrucao_pista=False,
        risco_imediato=False, interdicao_necessaria=None, multiplos_locais=False, dimensao=None, problemas=[],
        servicos_solicitados=[], data_preferencial=None, tipo_solicitante="INSPECAO_TRAFEGO",
        solicitante_nome="Fulano", solicitante_email=None, solicitante_telefone=None, equipe_origem=None,
    )
    base.update(alteracoes)
    return AnaliseSolicitacao(**base)


class IAFalsa:
    """Classificador de teste: devolve sempre a mesma análise."""

    nome = "falsa"

    def __init__(self, resposta: AnaliseSolicitacao | None = None, erro: Exception | None = None):
        self.resposta = resposta or analise()
        self.erro = erro
        self.chamadas = []

    def analisar(self, entrada):
        self.chamadas.append(entrada)
        if self.erro:
            raise self.erro
        return self.resposta


@pytest.fixture
def config(tmp_path) -> Config:
    return Config(
        pasta_entrada=tmp_path / "entrada",
        pasta_saida=tmp_path / "saida",
        banco_dados=tmp_path / "dados" / "teste.db",
        cadastro_trechos=RAIZ / "dados" / "trechos_motiva.csv",
        matriz_roteamento=RAIZ / "config" / "roteamento.yaml",
        arquivo_prompt=RAIZ / "prompts" / "sistema_conservacao.md",
        pasta_atendimentos=tmp_path / "dados" / "atendimentos",        
    )


@pytest.fixture
def pipeline_regras(config) -> Pipeline:
    return Pipeline(config, motor=MotorIA(None, ClassificadorRegras()))


@pytest.fixture
def criar_pipeline(config):
    def _criar(classificador, reserva=None) -> Pipeline:
        return Pipeline(config, motor=MotorIA(classificador, reserva))

    return _criar


@pytest.fixture
def emails_gerados(config):
    def _lista(tipo: str | None = None) -> list[Path]:
        arquivos = sorted((config.pasta_saida / "emails").glob("*.eml"))
        return [a for a in arquivos if tipo is None or a.stem.endswith(tipo)]

    return _lista



# ---------------------------------------------------------------------------
# Sprint 2 — baixa do atendimento de campo
# ---------------------------------------------------------------------------
from motiva_rpa.ia_campo import IACampoRegras, MotorCampo  # noqa: E402
from motiva_rpa.modelos_campo import AnaliseFoto, LeituraAtendimento, MaterialUsado, RelatorioAtendimento  # noqa: E402

AMOSTRAS_CAMPO = RAIZ / "amostras" / "campo"


def leitura(**alteracoes) -> LeituraAtendimento:
    """Leitura de ficha + fotos "perfeita" para o protocolo CNS-AAAA-000001 em SP-280 km 45,3."""
    base = dict(
        protocolo_ficha=None, equipe="Turma 1", encarregado="João", assinatura_presente=True,
        data_atendimento=None, hora_chegada="08:00", hora_saida="09:00", rodovia="SP-280", km=45.3,
        sentido="Interior", servico_executado="Tapa-buraco com CBUQ", categoria_servico="PAVIMENTO",
        materiais=[MaterialUsado(codigo="MASSA_ASFALTICA_T", descricao="CBUQ", quantidade=0.8, unidade="t")],
        interdicao_faixa=True, horas_interdicao=1.0, sinalizacao_obra=True, servico_declarado_concluido=True,
        pendencias=None, justificativa_atraso=None, observacoes=None,
        fotos=[
            AnaliseFoto(indice=1, tipo="ANTES", descricao="buraco", problema_visivel=True, sinalizacao_obra_visivel=True,
                        carimbo_data_hora=None, carimbo_local=None),
            AnaliseFoto(indice=2, tipo="DEPOIS", descricao="remendo", problema_visivel=False, sinalizacao_obra_visivel=True,
                        carimbo_data_hora=None, carimbo_local=None),
        ],
        resultado_servico="CONCLUIDO", justificativa_resultado="Remendo cobre o buraco.", confianca_leitura=0.95,
    )
    base.update(alteracoes)
    return LeituraAtendimento(**base)


def relatorio_falso() -> RelatorioAtendimento:
    return RelatorioAtendimento(titulo="Atendimento", relatorio_tecnico="Relatório técnico gerado.",
                                mensagem_solicitante="O buraco foi tapado.", resumo_voz="Serviço concluído.",
                                pontos_atencao=[])


class IACampoFalsa:
    """IA de campo de teste: devolve a leitura configurada e guarda o que recebeu."""

    nome = "openai:falsa"

    def __init__(self, resposta: LeituraAtendimento | None = None, erro: Exception | None = None):
        self.resposta = resposta
        self.erro = erro
        self.chamadas = []

    def ler(self, s, ficha, fotos, relato):
        self.chamadas.append((s, ficha, fotos, relato))
        if self.erro:
            raise self.erro
        return self.resposta or leitura(protocolo_ficha=s.protocolo)

    def escrever_relatorio(self, contexto):
        return relatorio_falso()


@pytest.fixture
def campo(config, criar_pipeline):
    """Cria uma solicitação ENCAMINHADA (SP-280 km 45,3, PAVIMENTO, prazo em 72 h) e devolve (fluxo, ia, protocolo)."""
    from motiva_rpa.fluxo_campo import FluxoCampo
    from motiva_rpa.modelos import Entrada

    p = criar_pipeline(IAFalsa(analise(solicitante_email="usuario@exemplo.example")))
    r = p.processar(Entrada(canal="email", origem_ref="msg-campo", texto="Buraco na Castello km 45+300",
                            remetente_email="usuario@exemplo.example"))
    ia = IACampoFalsa()
    fluxo = FluxoCampo(p, motor=MotorCampo(ia, IACampoRegras()))
    return fluxo, ia, r.protocolo


def kit(nome: str = "A_buraco_bandeirantes_ok"):
    pasta = AMOSTRAS_CAMPO / nome
    ficha = next(p for p in sorted(pasta.glob("ficha*")))
    return ficha, [(pasta / "foto_antes.jpg", "ANTES"), (pasta / "foto_depois.jpg", "DEPOIS")]