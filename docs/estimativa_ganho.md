# Estimativa de ganho — baixa do atendimento de campo (Sprint 2)

> Números calculados por `python main.py ganho` a partir de `config/premissas_ganho.yaml`. Volumes, tempos e custos/hora são **premissas do grupo** e precisam ser validados com a Motiva. O tempo do robô é **medido** nas baixas já registradas com a OpenAI.

## Resumo

| Indicador | Manual | Automatizado | Ganho |
|---|---|---|---|
| Tempo de pessoas por baixa | 49 min | 7 min | **−86%** |
| Horas de pessoas por mês (1.800 baixas) | 1.470 h | 210 h | **1.260 h liberadas** |
| Custo por baixa (pessoas + IA) | R$ 50,92 | R$ 7,20 | R$ 43,72 |
| Custo mensal | R$ 91.650,00 | R$ 12.958,32 | **R$ 78.691,68 / mês** |
| Fim do serviço → solicitação encerrada | ~24 h | ~2 h | solicitante e CCO avisados no mesmo dia |
| Processamento do robô (leitura, regras, relatório) | — | 15 s por baixa (medido) | |

Custo da IA por baixa: R$ 0,03 (gpt-4.1-mini, preço público por token). Cerca de 15% das baixas também passam pela engenharia; esse tempo é igual nos dois cenários.

## Tempo por etapa (minutos de pessoas por baixa)

| Etapa | Quem | Manual | Automatizado | Como a automação faz |
|---|---|---|---|---|
| Preencher a ficha e transcrever no sistema | equipe | 12 | 3 | A IA lê a ficha (PDF ou foto do papel); ninguém digita. |
| Enviar e organizar as fotos | administrativo | 5 | 1 | Upload no painel/app; o robô guarda e liga ao protocolo. |
| Conferir fotos x ficha x solicitação (protocolo, local, horário, SLA) | supervisor | 8 | 0 | Regras automáticas (11 verificações) e IA comparando antes/depois. |
| Calcular custo e definir alçada | supervisor | 5 | 0 | Regra de alçada com tabela de preços. |
| Escrever o relatório de atendimento | supervisor | 10 | 0 | A IA escreve o relatório e a mensagem ao solicitante. |
| Revisar e aprovar | supervisor | 0 | 3 | Painel com fotos, verificações e texto editável. |
| Encerrar no sistema, avisar solicitante e CCO | administrativo | 6 | 0 | Ação final automática depois da aprovação. |
| Gerar e arquivar o relatório (PDF) | administrativo | 3 | 0 | PDF gerado e anexado automaticamente. |
| **Total** | | **49** | **7** | |

## Ganhos que não entram na conta

- **Padronização:** todo relatório tem a mesma estrutura, com fotos, materiais, prazo e quem aprovou.
- **Rastreabilidade:** cada decisão humana fica registrada com nome, data e justificativa (inclusive quando alguém força um bloqueio).
- **Qualidade da baixa:** o robô barra ficha de outro protocolo, local diferente e foto que ainda mostra o defeito — erros que no processo manual passam quando a conferência é feita com pressa.
- **Prazo (SLA):** o cumprimento é medido em toda baixa, e o atraso sem justificativa vira exigência para o aprovador.
- **Alçada:** o limite de custo é aplicado sempre do mesmo jeito; a engenharia só vê o que precisa ver.

## Riscos e como foram tratados

| Risco | Tratamento |
|---|---|
| IA ler errado a ficha ou a foto | Confiança da leitura exibida; abaixo de 60% vira alerta com justificativa obrigatória; a pessoa vê as fotos originais. |
| IA fora do ar | Contingência: ficha em PDF lida por regras, fotos marcadas como não analisadas, aprovador obrigado a justificar. |
| Aprovação automática indevida | Não existe: a ação final só roda depois da aprovação humana exigida pela alçada. |
| Foto antiga ou de outro local | Carimbo de data/km da foto comparado com a abertura e o local da solicitação. |
