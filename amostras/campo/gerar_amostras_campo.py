"""Gera os kits de campo da demonstração da Sprint 2 (fichas + fotos sintéticas).

Os protocolos batem com as solicitações que a demo da Sprint 1 cria a partir de
amostras/emails/ (01 → CNS-2026-000001, 02 → 000002, …). Rode:

    python amostras/campo/gerar_amostras_campo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "src"))

from motiva_rpa.amostras_campo import gerar_kit  # noqa: E402

PASTA = Path(__file__).resolve().parent

CENARIOS = {
    # A) Tudo certo: só supervisor aprova
    "A_buraco_bandeirantes_ok": dict(
        categoria="PAVIMENTO", formato="pdf", resultado="concluido", semente=7,
        dados={
            "protocolo": "CNS-2026-000001", "equipe": "Conservação Itupeva — Turma 2", "encarregado": "João Batista Moreira",
            "data": "27/10/2026", "chegada": "08:10", "saida": "09:05", "hora_foto_antes": "08:14", "hora_foto_depois": "09:01",
            "rodovia": "SP-348", "km": "72+400", "sentido": "Capital", "posicao": "Faixa 3 (direita)",
            "servico": "Tapa-buraco com corte em retângulo, limpeza, pintura de ligação e aplicação de CBUQ compactado com placa vibratória.",
            "materiais": ["Massa asfáltica (CBUQ): 0,8 t", "Emulsão asfáltica: 20 L"],
            "interdicao": "Sim (faixa 3, 08:15 às 09:00)", "sinalizacao": "Sim (cones, cavaletes e placa \"Obras\")",
            "situacao": "Concluído", "pendencias": None, "justificativa": None,
            "observacoes": "Buraco de aproximadamente 0,9 x 0,6 m, 8 cm de profundidade.",
        },
    ),
    # B) Regra de alçada: custo alto + defensa → supervisor E engenharia; ficha em FOTO do papel
    "B_defensa_dutra_engenharia": dict(
        categoria="DISPOSITIVOS_SEGURANCA", formato="foto", resultado="concluido", semente=21,
        dados={
            "protocolo": "CNS-2026-000003", "equipe": "Conservação RioSP — Turma 4", "encarregado": "Sebastião Ferraz",
            "data": "28/10/2026", "chegada": "07:30", "saida": "13:40", "hora_foto_antes": "07:36", "hora_foto_depois": "13:31",
            "rodovia": "BR-116", "km": "147", "sentido": "Rio de Janeiro", "posicao": "Canteiro central, curva",
            "servico": "Retirada de 32 m de defensa amassada e instalação de defensa metálica nova com 2 terminais.",
            "materiais": ["Defensa metálica: 32 m", "Terminal de defensa: 2 un"],
            "interdicao": "Sim (faixa esquerda, 07:40 às 13:30)", "sinalizacao": "Sim (cones e caminhão com seta)",
            "situacao": "Concluído", "pendencias": None,
            "justificativa": "Material retirado no almoxarifado às 06:30; primeira equipe disponível.",
            "observacoes": "Postes reaproveitados.",
        },
    ),
    # C) Exceção de prazo: SLA vencido sem justificativa → aprovador precisa justificar
    "C_placa_castello_sla_vencido": dict(
        categoria="SINALIZACAO", formato="pdf", resultado="concluido", semente=33,
        dados={
            "protocolo": "CNS-2026-000002", "equipe": "Sinalização ViaOeste — Turma 1", "encarregado": "Paula Cristina Dias",
            "data": "30/10/2026", "chegada": "10:40", "saida": "11:30", "hora_foto_antes": "10:44", "hora_foto_depois": "11:25",
            "rodovia": "SP-280", "km": "45+300", "sentido": "Interior", "posicao": "Acostamento, após o viaduto",
            "servico": "Reinstalação da placa R-19 (velocidade máxima 100 km/h) com suporte novo e base de concreto.",
            "materiais": ["Placa de sinalização com suporte: 1 un", "Concreto: 0,1 m³"],
            "interdicao": "Não", "sinalizacao": "Sim (cones no acostamento)",
            "situacao": "Concluído", "pendencias": None, "justificativa": None, "observacoes": None,
        },
    ),
    # D) Exceção de resultado: fotos mostram que o problema continua → bloqueio, supervisor devolve
    "D_bueiro_raposo_nao_concluido": dict(
        categoria="DRENAGEM_TALUDES", formato="pdf", resultado="parcial", semente=45,
        dados={
            "protocolo": "CNS-2026-000004", "equipe": "Conservação Sorocaba — Turma 3", "encarregado": "Valdir Nogueira",
            "data": "27/10/2026", "chegada": "14:00", "saida": "15:10", "hora_foto_antes": "14:05", "hora_foto_depois": "15:04",
            "rodovia": "SP-270", "km": "92", "sentido": "Interior", "posicao": "Acostamento",
            "servico": "Retirada manual de galhos e terra da boca de lobo. Desobstrução da galeria não realizada.",
            "materiais": [], "interdicao": "Sim (acostamento, 14:05 às 15:05)", "sinalizacao": "Sim (cones)",
            "situacao": "Parcial", "pendencias": "Faltou caminhão hidrojato para desobstruir a galeria. Retornar 29/10.",
            "justificativa": None, "observacoes": "Água ainda acumulada junto à faixa da direita.",
        },
    ),
    # E) Agente de voz: equipe de iluminação relata por voz e manda as fotos
    "E_iluminacao_freeway_voz": dict(
        categoria="ILUMINACAO", formato="pdf", resultado="concluido", semente=57,
        dados={
            "protocolo": "CNS-2026-000005", "equipe": "Elétrica ViaSul — Turma 2", "encarregado": "Gustavo Hoffmann",
            "data": "28/10/2026", "chegada": "19:10", "saida": "20:25", "hora_foto_antes": "19:14", "hora_foto_depois": "20:20",
            "rodovia": "BR-290", "km": "18", "sentido": "Porto Alegre", "posicao": "Passarela",
            "servico": "Troca de 6 lâmpadas e 2 reatores da iluminação da passarela.",
            "materiais": ["Lâmpada / reator: 8 un"], "interdicao": "Não", "sinalizacao": "Sim (cones na base da escada)",
            "situacao": "Concluído", "pendencias": None, "justificativa": None, "observacoes": None,
        },
    ),
}


def main() -> None:
    for nome, c in CENARIOS.items():
        kit = gerar_kit(c["dados"], c["categoria"], PASTA / nome, c["formato"], c["resultado"], semente=c["semente"])
        print(f"{nome}: {kit['ficha'].name} + {len(kit['fotos'])} fotos")


if __name__ == "__main__":
    main()