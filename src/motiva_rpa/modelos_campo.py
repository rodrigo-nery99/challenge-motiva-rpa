"""Modelos da Sprint 2 — baixa do atendimento de campo.

Quando a equipe termina o serviço de uma solicitação (protocolo CNS-…), ela
envia a ficha de atendimento (PDF ou foto do papel) e fotos antes/depois.

- ``LeituraAtendimento``: o que a IA lê da ficha e das fotos (Structured Outputs).
- ``RelatorioAtendimento``: o texto operacional que a IA escreve.
- ``Verificacao``: resultado de cada regra de decisão / exceção.
- ``Atendimento``: o registro da baixa, com a fila de aprovação humana.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal, Optional

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Domínio
# ---------------------------------------------------------------------------

CodigoMaterial = Literal[
    "MASSA_ASFALTICA_T", "EMULSAO_L", "DEFENSA_M", "TERMINAL_DEFENSA_UN", "PLACA_UN", "TACHA_UN",
    "PINTURA_M2", "LUMINARIA_UN", "LAMPADA_UN", "CABO_M", "TUBO_DRENAGEM_M", "CONCRETO_M3", "BRITA_M3", "OUTRO",
]
CategoriaServico = Literal[
    "PAVIMENTO", "SINALIZACAO", "DISPOSITIVOS_SEGURANCA", "DRENAGEM_TALUDES", "ILUMINACAO",
    "VEGETACAO_LIMPEZA", "NAO_IDENTIFICADO",
]
ResultadoServico = Literal["CONCLUIDO", "PARCIAL", "NAO_CONCLUIDO", "INCONCLUSIVO"]
TipoFoto = Literal["ANTES", "DEPOIS", "FICHA", "OUTRA"]

RESULTADOS = {
    "CONCLUIDO": "Serviço concluído",
    "PARCIAL": "Serviço parcial",
    "NAO_CONCLUIDO": "Serviço não concluído",
    "INCONCLUSIVO": "Não foi possível confirmar pelas fotos",
}

# Ciclo de vida da baixa
STATUS_ATENDIMENTO = {
    "PENDENTE_EVIDENCIA": "Aguardando evidência da equipe",
    "AGUARDANDO_SUPERVISOR": "Aguardando aprovação do supervisor",
    "AGUARDANDO_ENGENHARIA": "Aguardando aprovação da engenharia",
    "ENCERRADO": "Aprovado e encerrado",
    "DEVOLVIDO_EQUIPE": "Devolvido à equipe",
    "SUBSTITUIDA": "Substituída por nova baixa",
}
STATUS_EM_ABERTO = ("PENDENTE_EVIDENCIA", "AGUARDANDO_SUPERVISOR", "AGUARDANDO_ENGENHARIA")

SEVERIDADES = ("OK", "ALERTA", "BLOQUEIO")


# ---------------------------------------------------------------------------
# Saída estruturada da IA — leitura da ficha e das fotos
# ---------------------------------------------------------------------------


class MaterialUsado(BaseModel):
    codigo: CodigoMaterial = Field(description="Código do material na tabela de referência (OUTRO se não houver).")
    descricao: str = Field(description="Material como escrito na ficha.")
    quantidade: float = Field(description="Quantidade numérica.")
    unidade: str = Field(description="Unidade como escrita (t, kg, m, un, L, m², m³…).")


class AnaliseFoto(BaseModel):
    indice: int = Field(description="Número da imagem, na ordem em que foi enviada (começa em 1).")
    tipo: TipoFoto = Field(description="ANTES do serviço, DEPOIS do serviço, foto da FICHA em papel, ou OUTRA.")
    descricao: str = Field(description="O que aparece na foto, em uma frase.")
    problema_visivel: Optional[bool] = Field(
        description="true se o defeito da solicitação aparece na foto; false se não aparece; null se não der para saber."
    )
    sinalizacao_obra_visivel: Optional[bool] = Field(description="Cones, cavaletes ou placas de obra visíveis.")
    carimbo_data_hora: Optional[str] = Field(description="Data/hora impressa na foto (AAAA-MM-DD HH:MM), se houver.")
    carimbo_local: Optional[str] = Field(description="Rodovia/km impressos na foto, se houver.")


class LeituraAtendimento(BaseModel):
    """O que a IA lê da ficha de atendimento e das fotos."""

    protocolo_ficha: Optional[str] = Field(description="Protocolo escrito na ficha (CNS-AAAA-NNNNNN).")
    equipe: Optional[str] = Field(description="Equipe ou viatura que executou.")
    encarregado: Optional[str] = Field(description="Nome do encarregado/responsável que assina a ficha.")
    assinatura_presente: Optional[bool] = Field(description="true se há assinatura ou nome do responsável no campo de assinatura.")
    data_atendimento: Optional[str] = Field(description="Data do serviço (AAAA-MM-DD).")
    hora_chegada: Optional[str] = Field(description="Hora de chegada ao local (HH:MM).")
    hora_saida: Optional[str] = Field(description="Hora de saída do local (HH:MM).")
    rodovia: Optional[str] = Field(description="Rodovia como escrita (código ou nome).")
    km: Optional[float] = Field(description="Km do serviço em decimal (54+300 -> 54.3).")
    sentido: Optional[str] = Field(description="Sentido como escrito.")
    servico_executado: str = Field(description="Descrição do serviço feito, em uma ou duas frases.")
    categoria_servico: CategoriaServico = Field(description="Categoria do serviço executado.")
    materiais: list[MaterialUsado] = Field(description="Materiais e quantidades lançados na ficha.")
    interdicao_faixa: Optional[bool] = Field(description="true se houve interdição/bloqueio de faixa.")
    horas_interdicao: Optional[float] = Field(description="Duração da interdição em horas, se informada.")
    sinalizacao_obra: Optional[bool] = Field(description="true se a ficha registra cones/placas/sinalização de obra.")
    servico_declarado_concluido: Optional[bool] = Field(
        description="true se a ficha diz que o serviço foi concluído; false se diz parcial/pendente."
    )
    pendencias: Optional[str] = Field(description="Pendências ou retorno necessário escritos na ficha.")
    justificativa_atraso: Optional[str] = Field(description="Justificativa de atraso, se escrita.")
    observacoes: Optional[str] = Field(description="Outras observações relevantes.")

    fotos: list[AnaliseFoto] = Field(description="Uma análise para cada imagem recebida.")
    resultado_servico: ResultadoServico = Field(
        description="Comparando antes e depois: CONCLUIDO, PARCIAL, NAO_CONCLUIDO ou INCONCLUSIVO."
    )
    justificativa_resultado: str = Field(description="Por que escolheu o resultado, citando as fotos.")
    confianca_leitura: float = Field(description="Confiança na leitura da ficha e das fotos, de 0.0 a 1.0.")


# ---------------------------------------------------------------------------
# Saída estruturada da IA — texto operacional
# ---------------------------------------------------------------------------


class RelatorioAtendimento(BaseModel):
    titulo: str = Field(description="Título curto do relatório.")
    relatorio_tecnico: str = Field(
        description="Relatório para supervisor e CCO: o que, onde, quando, materiais, resultado nas fotos, "
        "pendências e alertas. 5 a 9 frases, linguagem técnica e objetiva."
    )
    mensagem_solicitante: str = Field(
        description="Mensagem curta e simples para quem abriu a solicitação, dizendo o que foi feito. 2 a 3 frases."
    )
    resumo_voz: str = Field(description="Uma frase curta para o agente de voz falar.")
    pontos_atencao: list[str] = Field(description="Itens que o aprovador deve conferir (pode ser vazio).")


# ---------------------------------------------------------------------------
# Regras
# ---------------------------------------------------------------------------


@dataclass
class Verificacao:
    codigo: str
    titulo: str
    severidade: str  # OK | ALERTA | BLOQUEIO
    detalhe: str
    exige_justificativa: bool = False

    def como_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Registro da baixa
# ---------------------------------------------------------------------------


@dataclass
class Arquivo:
    nome: str
    caminho: str  # relativo à raiz do projeto
    tipo: str  # FICHA_PDF | FICHA_IMAGEM | FOTO
    rotulo: str = ""  # ANTES | DEPOIS | "" (informado por quem enviou)


@dataclass
class Atendimento:
    id: Optional[int] = None
    protocolo: str = ""
    criado_em: Optional[str] = None
    atualizado_em: Optional[str] = None
    canal: str = ""  # web | voz | email | cli
    enviado_por: Optional[str] = None
    relato: str = ""  # texto livre da equipe (fala ou campo do formulário)

    arquivos: list[dict] = field(default_factory=list)
    leitura: dict = field(default_factory=dict)  # LeituraAtendimento
    relatorio: dict = field(default_factory=dict)  # RelatorioAtendimento (versão final, pode ter edição humana)
    relatorio_editado: bool = False
    verificacoes: list[dict] = field(default_factory=list)
    motor_ia: str = ""
    avisos_ia: list[str] = field(default_factory=list)

    custo_estimado: float = 0.0
    custo_detalhe: list[dict] = field(default_factory=list)
    alcada: str = "SUPERVISOR"  # SUPERVISOR | SUPERVISOR_ENGENHARIA
    motivo_alcada: str = ""
    sla_cumprido: Optional[bool] = None

    status: str = ""
    motivo_status: str = ""
    aprovacoes: list[dict] = field(default_factory=list)  # {papel, aprovador, decisao, comentario, data, forcou}
    pdf_relatorio: Optional[str] = None
    encerrado_em: Optional[str] = None
    segundos_processamento: float = 0.0

    def como_dict(self) -> dict:
        return asdict(self)

    @property
    def bloqueios(self) -> list[dict]:
        return [v for v in self.verificacoes if v["severidade"] == "BLOQUEIO"]

    @property
    def alertas(self) -> list[dict]:
        return [v for v in self.verificacoes if v["severidade"] == "ALERTA"]

    @property
    def exige_justificativa(self) -> bool:
        return any(v.get("exige_justificativa") for v in self.verificacoes) or bool(self.bloqueios)

    @property
    def status_descricao(self) -> str:
        return STATUS_ATENDIMENTO.get(self.status, self.status)

    @property
    def resultado_servico(self) -> str:
        return self.leitura.get("resultado_servico", "INCONCLUSIVO")


class ErroAtendimento(Exception):
    """Exceção de entrada: a baixa não pode nem ser registrada (protocolo inexistente, já encerrado…)."""

    def __init__(self, codigo: str, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem