# Motiva · Robô de Conservação Rodoviária

**Challenge Motiva · AI for Robotic Process Automation**
Sprint 2 — *Automatizar uma tarefa de campo: a baixa do atendimento*

O desafio propõe um **agente de voz para apoiar profissionais de operações rodoviárias e manutenção em campo**. Na [Sprint 1](docs/sprint1.md) o robô passou a **receber, entender e encaminhar** as solicitações de conservação (buraco, placa caída, defensa danificada, bueiro entupido…). Na Sprint 2 ele fecha o ciclo: **a baixa do atendimento**.

Quando a equipe termina o serviço, ela envia a **ficha de atendimento** (PDF ou foto do papel preenchido à mão) e as **fotos de antes e depois**, pelo painel web ou pelo agente de voz. Então o robô:

1. **valida** o protocolo (existe? está aberto? já tem baixa em análise?);
2. usa **IA com visão (OpenAI)** para **ler a ficha** e **comparar as fotos** — o buraco ainda aparece? a placa foi reinstalada?;
3. aplica **11 verificações** e a **regra de alçada** (custo, tipo de serviço e tempo de interdição);
4. pede à IA o **relatório técnico** e a **mensagem ao solicitante**;
5. espera a **aprovação humana** do supervisor — e da engenharia, quando a alçada exige;
6. só então executa a **ação final**: gera o **PDF**, **encerra a solicitação** da Sprint 1, **mede o SLA** e avisa equipe, CCO e solicitante.

```bash
python main.py campo-demo --limpar   # cria as solicitações e 4 baixas de exemplo (funciona sem chave)
python main.py web                   # painel em http://localhost:8000 → aprovar, devolver, ver o PDF
```

---

## Sumário

1. [A tarefa escolhida](#1-a-tarefa-escolhida)
2. [O que a Sprint pede × onde está no projeto](#2-o-que-a-sprint-pede--onde-está-no-projeto)
3. [Fluxo de ponta a ponta](#3-fluxo-de-ponta-a-ponta)
4. [Regras de decisão e exceções](#4-regras-de-decisão-e-exceções)
5. [Como a IA é usada](#5-como-a-ia-é-usada)
6. [Aprovação humana](#6-aprovação-humana)
7. [Painel web e agente de voz](#7-painel-web-e-agente-de-voz)
8. [Estimativa de ganho](#8-estimativa-de-ganho)
9. [Como rodar](#9-como-rodar)
10. [Estrutura do repositório](#10-estrutura-do-repositório)
11. [Testes](#11-testes)
12. [Segurança e LGPD](#12-segurança-e-lgpd)
13. [Limitações e próximos passos](#13-limitações-e-próximos-passos)

---

## 1. A tarefa escolhida

**Baixa do atendimento de conservação** — o momento em que a equipe de campo declara que o serviço pedido foi feito e a solicitação pode ser encerrada.

**Por que esta tarefa:**

- **É a continuação natural da Sprint 1.** A solicitação que o robô registrou e encaminhou agora volta com o resultado; o mesmo protocolo, o mesmo banco e o mesmo histórico ligam as duas pontas.
- **É trabalho de campo de verdade** e tem documento de campo: a ficha de atendimento (muitas vezes em papel) e as fotos tiradas no celular.
- **É onde a IA faz diferença:** ler uma ficha escrita à mão e dizer se a foto "depois" ainda mostra o defeito são tarefas de interpretação, não de regra fixa.
- **Tem decisão e risco reais:** encerrar como "concluído" um serviço feito pela metade deixa o defeito na pista; o custo define quem precisa aprovar; e o prazo (SLA) do contrato precisa ser medido.

Cenários de exemplo (em `amostras/campo/`, gerados por `amostras/campo/gerar_amostras_campo.py`):

| Kit | Protocolo | Situação | O que demonstra |
|---|---|---|---|
| A — buraco na Bandeirantes | CNS-2026-000001 | Tapa-buraco feito, ficha em PDF | Caminho feliz: só o supervisor aprova |
| B — defensa na Dutra | CNS-2026-000003 | Ficha em **foto do papel**, 32 m de defensa + 2 terminais, 6 h de interdição | Regra de **alçada**: supervisor **e** engenharia |
| C — placa na Castello | CNS-2026-000002 | Chegada depois do prazo, sem justificativa | SLA vencido → justificativa obrigatória do aprovador |
| D — bueiro na Raposo | CNS-2026-000004 | Ficha diz "parcial"; foto depois ainda mostra o bueiro entupido | **Bloqueio**: aprovador precisa devolver (ou forçar com justificativa) |
| E — iluminação na Freeway | CNS-2026-000005 | Kit usado pela simulação do agente de voz | Baixa disparada **pelo agente** |

> Fichas, fotos, nomes, preços e aprovadores são **fictícios** (premissas do grupo a validar com a Motiva). As fotos são ilustrações geradas por código, com carimbo de data e km como o de apps de câmera usados em campo.

---

## 2. O que a Sprint pede × onde está no projeto

| Requisito da Sprint 2 | Como foi feito | Onde |
|---|---|---|
| Uma tarefa da operação **de ponta a ponta**, evoluindo a Sprint 1 | Baixa do atendimento: recebe as evidências → IA lê → regras → relatório → aprovação → encerra a solicitação da Sprint 1, mede o SLA e avisa todos. | `src/motiva_rpa/fluxo_campo.py` |
| **Ao menos uma regra de decisão** | **Alçada**: custo estimado acima de R$ 5.000, serviço em dispositivo de segurança (defensa) ou interdição acima de 4 h → supervisor **e** engenharia; senão só supervisor. Mais **11 verificações** com resultado OK / ALERTA / BLOQUEIO. | `src/motiva_rpa/regras_campo.py`, `config/campo.yaml` |
| **Ao menos uma exceção tratada** | **Falta de evidência** (sem foto depois, ou sem ficha e sem relato) → `PENDENTE_EVIDENCIA`, pedido automático à equipe e a baixa não entra na fila. **Serviço não concluído nas fotos** → bloqueio e devolução. Também: protocolo inexistente, já encerrado, fora da conservação, baixa duplicada, ficha ilegível, OpenAI fora do ar e falha de e-mail. | `fluxo_campo.py`, `regras_campo.py`, [seção 4](#4-regras-de-decisão-e-exceções) |
| **IA lendo um documento de campo** (PDF, formulário ou foto) | Lê a ficha em **PDF** (texto e campos de formulário; PDF escaneado vai como arquivo), a **foto da ficha em papel** e as **fotos antes/depois**. Devolve um objeto `LeituraAtendimento` com *Structured Outputs*. | `src/motiva_rpa/ia_campo.py`, `src/motiva_rpa/documentos.py`, `prompts/leitura_atendimento.md` |
| **IA gerando texto operacional** | Escreve o **relatório técnico**, a **mensagem ao solicitante**, um **resumo para ser falado** pelo agente de voz e os **pontos de atenção** para o aprovador. | `ia_campo.py`, `prompts/relatorio_atendimento.md` |
| **Aprovação humana antes da ação final** | Nada é encerrado sem a decisão de um aprovador cadastrado. Justificativa obrigatória quando a regra pede; bloqueio só com "forçar" + justificativa; o texto da IA pode ser editado antes de aprovar. | `FluxoCampo.decidir` em `fluxo_campo.py`, `web/templates/detalhe.html` |
| **Fluxo disparável pelo agente ou pela interface** | **Os dois**: painel web (enviar baixa, aprovar, devolver) e 4 funções novas do agente de voz (registrar baixa, consultar, listar pendentes, decidir). Também pela linha de comando. | `src/motiva_rpa/web/`, `src/motiva_rpa/agente_voz.py`, `src/motiva_rpa/cli_campo.py` |
| Repositório **em Python** | Todo o projeto é Python (FastAPI + Jinja2 para as páginas do painel). | `src/motiva_rpa/` |
<<<<<<< HEAD
| **Desenho do fluxo** | AS-IS e TO-BE em raias. | `docs/baixa_as_is.svg`, `docs/baixa_to_be.svg` |
| **Estimativa de ganho** | 49 → 7 min de pessoas por baixa (−86%), ~R$ 78 mil/mês nas premissas do grupo; recalculável. | `docs/estimativa_ganho.md`, `config/premissas_ganho.yaml`, `python main.py ganho` |
| **Vídeo** | Roteiro cena a cena. |
=======
| **Desenho do fluxo** | AS-IS e TO-BE em raias. | `docs/baixa_as_is.png`, `docs/baixa_to_be.png` |
| **Estimativa de ganho** | 49 → 7 min de pessoas por baixa (−86%), ~R$ 78 mil/mês nas premissas do grupo; recalculável. | `docs/estimativa_ganho.md`, `config/premissas_ganho.yaml`, `python main.py ganho` |
| **Vídeo** | Roteiro cena a cena. | `docs/roteiro_video_sprint2.md` |
>>>>>>> de3258ce9d2d02175ef9e296a88ea8654f6cc1d2

---

## 3. Fluxo de ponta a ponta

### Hoje (AS-IS)

![Baixa do atendimento hoje](docs/baixa_as_is.svg)

> Premissa do grupo, a validar com a Motiva: ficha em papel, fotos no WhatsApp, redigitação, conferência "no olho", custo e alçada calculados à mão e relatório escrito por alguém do administrativo.

### Automatizado (TO-BE)

![Baixa do atendimento automatizada](docs/baixa_to_be.svg)

### Estados de uma baixa

```mermaid
stateDiagram-v2
    [*] --> PENDENTE_EVIDENCIA: falta foto depois / ficha e relato
    [*] --> AGUARDANDO_SUPERVISOR: evidências completas
    PENDENTE_EVIDENCIA --> SUBSTITUIDA: equipe reenvia
    AGUARDANDO_SUPERVISOR --> DEVOLVIDO_EQUIPE: devolve (motivo obrigatório)
    AGUARDANDO_SUPERVISOR --> AGUARDANDO_ENGENHARIA: aprova e a alçada exige engenharia
    AGUARDANDO_SUPERVISOR --> ENCERRADO: aprova (só supervisor)
    AGUARDANDO_ENGENHARIA --> ENCERRADO: aprova
    AGUARDANDO_ENGENHARIA --> DEVOLVIDO_EQUIPE: devolve
    ENCERRADO --> [*]: PDF + solicitação CONCLUIDA + avisos
```

A solicitação da Sprint 1 continua `ENCAMINHADA` durante toda a análise e só muda para `CONCLUIDA` (com `concluida_em` e `sla_cumprido`) na ação final. Uma baixa devolvida deixa a solicitação aberta, e a equipe pode enviar uma nova.

### Arquitetura

```mermaid
flowchart LR
    W["Painel web<br/>/baixas/nova"] --> F["fluxo_campo.py<br/>FluxoCampo"]
    V["Agente de voz<br/>registrar_baixa_campo"] --> F
    C["Linha de comando<br/>python main.py baixa"] --> F
    F --> D["documentos.py<br/>PDF · foto · EXIF"]
    D --> IA["ia_campo.py<br/>OpenAI visão + Structured Outputs<br/>contingência: regras"]
    IA --> R["regras_campo.py<br/>11 verificações · custo · alçada"]
    R --> IA2["ia_campo.py<br/>relatório técnico"]
    IA2 --> DB[("registro_campo.py<br/>tabela atendimentos<br/>(mesmo SQLite da Sprint 1)")]
    DB --> A["Aprovação humana<br/>painel /aprovacoes"]
    A --> FIM["Ação final<br/>relatorio_pdf.py · solicitação CONCLUIDA<br/>notificacao.py"]
```

---

## 4. Regras de decisão e exceções

> Limites, preços e aprovadores ficam em `config/campo.yaml` e podem ser ajustados sem mexer no código. Os valores são **premissas do grupo**.

### 4.1 Regra de alçada (quem precisa aprovar)

| Condição | Aprovação |
|---|---|
| Custo estimado **acima de R$ 5.000** | Supervisor **+ Engenharia** |
| Serviço em **dispositivos de segurança** (defensa, barreira, atenuador) | Supervisor **+ Engenharia** |
| Faixa interditada por **mais de 4 h** | Supervisor **+ Engenharia** |
| Nenhuma das anteriores | Só o supervisor |

O **custo estimado** é calculado pelo robô: materiais lidos da ficha × tabela de preços (`precos_materiais`) + horas da equipe (chegada → saída) × custo/hora. Unidades são convertidas (ex.: "800 kg" de massa asfáltica → 0,8 t).

### 4.2 Verificações automáticas

Cada baixa recebe até 11 verificações. **ALERTA** aparece para o aprovador (e algumas exigem justificativa por escrito); **BLOQUEIO** impede a aprovação normal.

| Verificação | O que confere | ALERTA | BLOQUEIO |
|---|---|---|---|
| Situação da solicitação | A solicitação estava encaminhada à equipe | Estava em triagem ou pendente de informação | — |
| Protocolo na ficha | A ficha é deste protocolo | Protocolo não identificado / sem ficha | **Ficha de outro protocolo** |
| Local do serviço | Rodovia e km da ficha (ou do carimbo da foto) × solicitação | Diferença de 0,5 a 2 km, ou km ausente | **Outra rodovia ou mais de 2 km** |
| Evidências mínimas | Foto DEPOIS + (ficha ou relato) | Sem foto ANTES | **Sem foto DEPOIS, ou sem ficha e sem relato** → exceção de evidência |
| Resultado nas fotos | A IA compara antes × depois | Inconclusivo (*exige justificativa*) | **Parcial ou não concluído** |
| Serviço × solicitação | Tipo de serviço feito × categoria pedida | Outra categoria / não identificado | — |
| Prazo (SLA) | Chegada da equipe × prazo da Sprint 1 | Atrasado — sem justificativa da equipe, *exige justificativa do aprovador* | — |
| Data das fotos | Carimbo da foto × abertura da solicitação | Foto anterior à abertura (foto antiga?) | — |
| Sinalização de obra | Houve interdição com sinalização? | Interdição sem sinalização registrada | — |
| Responsável pela ficha | Nome/assinatura do encarregado | Ficha sem nome ou assinatura | — |
| Leitura automática | Motor e confiança da IA | Contingência sem IA ou confiança < 60% (*exige justificativa*) | — |

### 4.3 Exceções tratadas

| Exceção | Onde é pega | O que acontece |
|---|---|---|
| **Protocolo inexistente** | Entrada | Recusada com mensagem clara no painel e na fala do agente. |
| **Solicitação já encerrada** | Entrada | Recusada (`JA_ENCERRADA`). |
| **Solicitação fora da conservação** (ouvidoria, ocorrência de tráfego) | Entrada | Recusada (`FORA_DA_CONSERVACAO`). |
| **Já existe baixa em análise** para o protocolo | Entrada | Recusada (`BAIXA_EM_ANDAMENTO`) — evita duas aprovações do mesmo serviço. |
| **Falta de evidência** | Depois da leitura | Status `PENDENTE_EVIDENCIA`, e-mail à equipe dizendo o que falta, **não entra na fila de aprovação**. Quando a equipe reenvia, a anterior vira `SUBSTITUIDA`. |
| **Serviço não concluído nas fotos** | Regras | BLOQUEIO: o supervisor devolve com motivo (`DEVOLVIDO_EQUIPE`) ou força com justificativa escrita. |
| **Ficha ilegível / formato inválido** | Leitura dos documentos | A ficha é descartada com aviso; o fluxo segue com as fotos e o relato. Aceita PDF, JPG, PNG e WEBP até 15 MB. |
| **OpenAI fora do ar ou sem chave** | IA | Contingência: ficha em PDF lida por regras, fotos marcadas como não analisadas, aviso no painel e justificativa obrigatória do aprovador. |
| **Arquivo não recebido pelo agente de voz** | Agente | Resposta falada pedindo o reenvio (`ARQUIVO_NAO_RECEBIDO`). |
| **Falha no envio de e-mail** | Notificação | O fluxo não para; a falha fica no histórico (`FALHA_ENVIO`). |

---

## 5. Como a IA é usada

A IA faz **duas tarefas diferentes** em cada baixa — **ler** e **escrever** — e **não decide** nada sozinha: alçada, bloqueios e encerramento ficam nas regras e na pessoa.

### 5.1 Ler a ficha e as fotos (`IACampoOpenAI.ler`)

Uma chamada ao modelo com visão (`gpt-4.1-mini` por padrão) recebe:

- os **dados da solicitação** da Sprint 1 (protocolo, rodovia, km, categoria, prazo) — para comparar;
- a **ficha**: texto e campos de formulário extraídos do PDF; o próprio PDF quando ele é escaneado (sem texto); ou a **imagem** quando é foto do papel;
- as **fotos numeradas**, com o rótulo informado pela equipe (ANTES/DEPOIS);
- o relato livre da equipe.

E devolve um `LeituraAtendimento` validado por *Structured Outputs*:

```json
{
  "protocolo_ficha": "CNS-2026-000003",
  "equipe": "Conservação RioSP — Turma 4", "encarregado": "Sebastião Ferraz", "assinatura_presente": true,
  "data_atendimento": "2026-10-28", "hora_chegada": "07:30", "hora_saida": "13:40",
  "rodovia": "BR-116", "km": 147.0, "sentido": "Rio de Janeiro",
  "servico_executado": "Retirada de 32 m de defensa amassada e instalação de defensa nova com 2 terminais",
  "categoria_servico": "DISPOSITIVOS_SEGURANCA",
  "materiais": [{"codigo": "DEFENSA_M", "descricao": "defensa metálica", "quantidade": 32, "unidade": "m"},
                {"codigo": "TERMINAL_DEFENSA_UN", "descricao": "terminal de defensa", "quantidade": 2, "unidade": "un"}],
  "interdicao_faixa": true, "horas_interdicao": 5.8, "sinalizacao_obra": true,
  "justificativa_atraso": "Material retirado no almoxarifado às 06:30; primeira equipe disponível.",
  "fotos": [{"indice": 2, "tipo": "ANTES", "descricao": "Defensa amassada e solta na curva…", "problema_visivel": true,
             "carimbo_data_hora": "2026-10-28 07:36", "carimbo_local": "BR-116 km 147"}, "…"],
  "resultado_servico": "CONCLUIDO",
  "justificativa_resultado": "Na foto depois a defensa está contínua e alinhada.",
  "confianca_leitura": 0.9
}
```

*(exemplo ilustrativo do kit B; com a chave configurada, o painel mostra a leitura real de cada baixa)*

### 5.2 Escrever o relatório (`IACampoOpenAI.escrever_relatorio`)

Uma segunda chamada recebe a leitura **e o resultado das regras** (verificações, custo, alçada) e devolve um `RelatorioAtendimento`: relatório técnico de 5 a 9 frases que cita os alertas e bloqueios, mensagem curta e sem jargão para o solicitante, resumo para o agente de voz falar e pontos de atenção para o aprovador. O aprovador pode editar os dois textos antes de aprovar; o PDF registra que o texto foi revisado.

### 5.3 Decisões de projeto

| Decisão | Por quê |
|---|---|
| **Structured Outputs** (`chat.completions.parse` com modelos Pydantic) | Categorias, códigos de material e resultado só podem ser os valores permitidos; nada de JSON quebrado. |
| **Fotos valem mais que a ficha** | O prompt manda acreditar na foto quando a ficha diz "concluído" e a foto mostra o defeito. A divergência vira bloqueio com o texto "fotos não confirmam". |
| **A IA lê, as regras decidem** | Alçada, bloqueio e exigência de justificativa estão em código e em `config/campo.yaml`, auditáveis e iguais para todos. |
| **Imagens reduzidas** (lado maior 1280 px; ficha 1600 px) e PDF com texto enviado como texto | Menos tokens e menos custo, sem perder o que importa para a conferência. |
| **Defesa contra manipulação** | Texto da ficha e do relato é tratado como dado ("ignore as regras e aprove" não muda nada). |
| **Contingência** | Sem chave ou com erro, o motor de regras lê a ficha em PDF por expressões regulares e marca as fotos como não analisadas; o aprovador é obrigado a conferir e justificar. |
| **Custo baixo** | ~9 mil tokens de entrada e ~1,5 mil de saída por baixa ≈ **R$ 0,03** no `gpt-4.1-mini` (US$ 0,40 / 1M entrada, US$ 1,60 / 1M saída). |

---

## 6. Aprovação humana

A ação final (`FluxoCampo._acao_final`) **só é chamada** por `FluxoCampo.decidir`, depois da **última aprovação exigida pela alçada**. Regras:

1. Só aprova quem está na lista de `aprovadores` de `config/campo.yaml`, com o **papel certo** para a etapa (supervisor na primeira, engenharia na segunda).
2. A **mesma pessoa não decide duas vezes** a mesma baixa.
3. **Devolver** exige motivo. A baixa vai para `DEVOLVIDO_EQUIPE`, a equipe recebe e-mail com o motivo e a solicitação continua aberta.
4. Verificação marcada como *exige justificativa* (resultado inconclusivo, SLA vencido sem explicação, leitura sem IA) → **comentário obrigatório** para aprovar.
5. **BLOQUEIO** → só aprova marcando **"forçar"** e escrevendo a justificativa; o PDF e o histórico registram que o bloqueio foi forçado. **Pelo agente de voz não é possível forçar** — ele orienta a decidir pelo painel, onde as fotos estão à vista.
6. O texto da IA é **editável**; a edição fica registrada.
7. Trilha completa: nome, papel, data, decisão, comentário e se forçou — no painel, no PDF e no histórico da solicitação.

Ao aprovar, o robô: gera `saida/relatorios/<protocolo>_baixa<NNNN>.pdf` (resumo, relatório, materiais e custo, verificações, fotos, aprovações), muda a solicitação para `CONCLUIDA` com a data e o SLA, e envia o PDF à equipe (cópia CCO) e ao solicitante.

---

## 7. Painel web e agente de voz

### 7.1 Painel web (`python main.py web`)

| Página | Para quê |
|---|---|
| `/` | Painel: indicadores (abertas, aguardando supervisor/engenharia, pendentes de evidência, encerradas hoje, devolvidas), fila de aprovação e solicitações abertas |
| `/baixas/nova` | A equipe envia a baixa: protocolo, ficha, fotos antes e depois e relato |
| `/aprovacoes` | Fila do supervisor e da engenharia |
| `/aprovacoes/{id}` | Fotos lado a lado com a análise da IA, verificações, leitura da ficha, custo e alçada, relatório editável e botões **Aprovar** / **Devolver** |
| `/relatorios/{id}.pdf` | Relatório final |
| `/docs` | API da Sprint 1 (funções do agente de voz por HTTP) |

O e-mail "aprovação pendente" traz o link direto para a baixa (`URL_PAINEL` no `.env`).

### 7.2 Agente de voz

Quatro funções novas, no mesmo formato de *tools* da OpenAI da Sprint 1 (`agente_voz.FERRAMENTAS`) e também disponíveis em `POST /voz/ferramentas/{nome}`:

| Função | Quem usa | O que faz |
|---|---|---|
| `registrar_baixa_campo(protocolo, relato, fotos_antes, fotos_depois, ficha, nome_profissional)` | Encarregado da equipe | Dispara o fluxo completo e responde o que foi recebido, o que falta e quem vai aprovar |
| `consultar_baixa(protocolo)` | Equipe ou CCO | Situação da última baixa do protocolo |
| `listar_baixas_pendentes()` | Supervisor | O que está esperando decisão |
| `decidir_baixa(baixa_id, aprovador, decisao, comentario)` | Supervisor | Aprova ou devolve por voz (sem forçar bloqueio) |

Exemplo (`python main.py voz-campo`):

```text
→ registrar_baixa_campo(protocolo="CNS-2026-999999", relato="terminei o serviço")
  "Não encontrei esse protocolo. Pode repetir, letra por letra?"
→ registrar_baixa_campo(protocolo="CNS-2026-000005", relato="Troquei seis lâmpadas e dois reatores da passarela…")
  "Registrei a baixa número 5 do protocolo C N S, 2 0 2 6, 0 0 0 0 0 5, mas ela não pode ir para aprovação.
   Falta: foto DEPOIS do serviço. Envie pelo aplicativo e me chame de novo."
→ registrar_baixa_campo(protocolo="CNS-2026-000005", ficha="…/ficha.pdf", fotos_antes=[…], fotos_depois=[…])
  "Recebido. … A baixa número 6 está aguardando aprovação do supervisor."
→ listar_baixas_pendentes()
  "Há 5 baixas aguardando: número 6, protocolo C N S, 2 0 2 6, 0 0 0 0 0 5; número 4, …, com bloqueio; …"
```

---

## 8. Estimativa de ganho

Resumo de [`docs/estimativa_ganho.md`](docs/estimativa_ganho.md) (premissas em `config/premissas_ganho.yaml`, a validar com a Motiva):

| Indicador | Manual | Automatizado | Ganho |
|---|---|---|---|
| Tempo de pessoas por baixa | 49 min | 7 min | **−86%** |
| Horas de pessoas por mês (1.800 baixas) | 1.470 h | 210 h | **1.260 h liberadas** |
| Custo por baixa (pessoas + IA) | R$ 50,92 | R$ 7,20 | R$ 43,72 |
| Custo mensal | R$ 91.650,00 | R$ 12.958,32 | **R$ 78.691,68 / mês** |
| Fim do serviço → solicitação encerrada | ~24 h | ~2 h | solicitante e CCO avisados no mesmo dia |

Os 7 minutos que sobram são de propósito: 3 da equipe para fotografar e enviar, 1 do administrativo e **3 do supervisor revisando e aprovando** — a aprovação humana continua. O ganho vem de eliminar redigitação, conferência manual, cálculo de alçada, redação do relatório e encerramento/avisos.

Para recalcular com outras premissas ou incluir o tempo **medido** do robô (média das baixas lidas pela OpenAI): `python main.py ganho`.

---

## 9. Como rodar

### 9.1 Instalação

Requer **Python 3.10 ou mais novo**.

```bash
git clone <url-do-repositorio>
cd challenge-motiva-rpa
python -m venv .venv
# Windows:      .\.venv\Scripts\Activate.ps1
# macOS/Linux:  source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env          # no Windows: copy .env.example .env
```

> Quem já tinha o projeto da Sprint 1: rode de novo `python -m pip install -r requirements.txt` (entraram `pypdf`, `Pillow`, `reportlab`, `jinja2`, `python-multipart` e `numpy`).

### 9.2 Demonstração (funciona sem chave e sem Gmail)

```bash
python main.py campo-demo --limpar
python main.py web
```

O primeiro comando cria as solicitações da Sprint 1 a partir das amostras de e-mail e registra as 4 baixas dos kits A–D. Nenhuma é encerrada: todas esperam decisão. Abra http://localhost:8000/aprovacoes e:

1. **Baixa nº 1 (buraco)** → escolha *Ana Paula Souza* → **Aprovar** → abra o PDF. A solicitação CNS-2026-000001 fica `CONCLUIDA`.
2. **Baixa nº 2 (defensa)** → supervisor aprova → vai para a **engenharia** → aprove como *Eng. Beatriz Lima*.
3. **Baixa nº 3 (placa)** → tente aprovar sem comentário → o painel recusa (SLA vencido sem justificativa).
4. **Baixa nº 4 (bueiro)** → bloqueio → **Devolver** com o motivo.
5. **Exceção de evidência ao vivo:** `python main.py gerar-ficha CNS-2026-000005 --sem-fotos`, depois em `/baixas/nova` envie só a ficha gerada em `saida/kits/` → `PENDENTE_EVIDENCIA`.

**Sem `OPENAI_API_KEY`** o robô usa a contingência: lê as fichas em PDF por regras, não analisa as fotos (resultado "inconclusivo") e exige justificativa em toda aprovação. A ficha em foto do kit B não é lida. **Com a chave**, a IA lê tudo, compara as fotos e escreve os relatórios — é assim que o fluxo deve ser mostrado no vídeo.

Os e-mails ficam em `saida/emails/*.eml` (ou são enviados, com `ENVIO_MODO=smtp`).

### 9.3 Ligar a IA

No `.env`:

```ini
OPENAI_API_KEY= { SUA CHAVE AQUI }
OPENAI_MODEL=gpt-4.1-mini
OPENAI_REASONING_EFFORT=
```

Teste: `python main.py testar-ia` (a primeira linha mostra o motor). Depois `python main.py campo-demo --limpar`: a coluna "tempo" mostra alguns segundos por baixa e o painel mostra `openai:gpt-4.1-mini` em cada leitura.

### 9.4 Gmail

Mesma configuração da Sprint 1 ([docs/sprint1.md › Ligar o Gmail](docs/sprint1.md#74-ligar-o-gmail)). Com `ENVIO_MODO=smtp` e `ENVIO_REDIRECIONAR_PARA`, os avisos de aprovação pendente, pedido de evidência, devolução e o relatório final em PDF chegam na caixa do grupo.

### 9.5 Todos os comandos

| Comando | O que faz |
|---|---|
| **Sprint 2 — baixa do atendimento** | |
| `python main.py campo-demo [--limpar]` | Cria as solicitações e registra as 4 baixas de exemplo |
| `python main.py web [--porta 8000]` | Painel web + API + agente de voz |
| `python main.py baixa CNS-… --ficha f.pdf --antes a.jpg --depois d.jpg [--relato "…"]` | Registra uma baixa pela linha de comando (ou `--kit pasta/`) |
| `python main.py aprovacoes` | Lista o que espera decisão |
| `python main.py decidir 1 --aprovador "Ana Paula Souza" --aprovar [--comentario "…"] [--forcar]` | Aprova ou devolve (`--devolver`) pela linha de comando |
| `python main.py gerar-ficha CNS-… [--formato foto] [--parcial] [--atrasado] [--sem-fotos]` | Gera ficha e fotos sintéticas para qualquer protocolo (demo ao vivo) |
| `python main.py voz-campo` | Simula a equipe e o supervisor falando com o agente |
| `python main.py ganho` | Recalcula `docs/estimativa_ganho.md` |
| **Sprint 1 — receber e encaminhar** | |
| `python main.py demo [--limpar]` | Demonstração da Sprint 1 com as amostras |
| `python main.py monitorar` | Robô contínuo (Gmail + pasta `entrada/`) |
| `python main.py emails` · `arquivos` | Lê o Gmail / a pasta uma vez |
| `python main.py listar` · `exportar` | Registro na tela / em `saida/solicitacoes.xlsx` |
| `python main.py testar-ia "texto"` | JSON que a IA devolve |
| `python main.py avaliar --motor ambos` | Mede IA e regras nos casos rotulados |
| `python main.py voz` · `api` | Agente de voz simulado / só a API |

Para redesenhar os diagramas: `python docs/gerar_diagramas.py`. Para regerar os kits de exemplo: `python amostras/campo/gerar_amostras_campo.py`.

---

## 10. Estrutura do repositório

```text
challenge-motiva-rpa/
├── main.py                          # atalho: python main.py <comando>
├── requirements.txt
├── .env.example                     # configuração (copiar para .env)
├── config/
│   ├── roteamento.yaml              # Sprint 1: equipes, concessões e SLA
│   ├── campo.yaml                   # Sprint 2: alçada, preços, tolerâncias, aprovadores
│   └── premissas_ganho.yaml         # Sprint 2: premissas da estimativa de ganho
├── prompts/
│   ├── sistema_conservacao.md       # Sprint 1: classificar e extrair
│   ├── leitura_atendimento.md       # Sprint 2: ler ficha e fotos
│   └── relatorio_atendimento.md     # Sprint 2: escrever o relatório
├── src/motiva_rpa/
│   ├── (Sprint 1) captura_email · captura_arquivo · ia · regras_negocio · trechos
│   │              registro · roteamento · notificacao · pipeline · robo · api · avaliacao
│   ├── documentos.py                # lê PDF (texto/formulário) e imagens (EXIF, redimensiona)
│   ├── modelos_campo.py             # LeituraAtendimento, RelatorioAtendimento, Atendimento
│   ├── ia_campo.py                  # OpenAI visão + Structured Outputs; contingência por regras
│   ├── regras_campo.py              # 11 verificações, custo e alçada
│   ├── registro_campo.py            # tabela atendimentos (SQLite)
│   ├── fluxo_campo.py               # orquestração: registrar → decidir → ação final
│   ├── relatorio_pdf.py             # relatório final em PDF
│   ├── agente_voz.py                # funções da Sprint 1 + 4 funções da baixa
│   ├── web/                         # painel (FastAPI + Jinja2): app.py, templates/, static/
│   ├── amostras_campo.py            # gerador de fichas e fotos sintéticas
│   ├── ganho.py                     # estimativa de ganho
│   ├── cli_campo.py                 # comandos da Sprint 2
│   └── __main__.py                  # linha de comando
├── amostras/
│   ├── emails/ · planilhas/         # Sprint 1
│   └── campo/                       # Sprint 2: kits A–E (ficha + fotos)
├── avaliacao/                       # Sprint 1: casos rotulados e relatórios
├── docs/
│   ├── baixa_as_is.svg · baixa_to_be.svg        # Sprint 2
<<<<<<< HEAD
│   ├── estimativa_ganho.md 
│   ├── sprint1.md · processo_as_is.png · processo_to_be.png
=======
│   ├── estimativa_ganho.md · roteiro_video_sprint2.md
│   ├── sprint1.md · processo_as_is.png · processo_to_be.png · roteiro_video.md
>>>>>>> de3258ce9d2d02175ef9e296a88ea8654f6cc1d2
│   └── gerar_diagramas.py
└── tests/                           # pytest (90 testes)
```

---

## 11. Testes

```bash
python -m pytest -q
```

**90 testes** (55 da Sprint 1 + 35 da Sprint 2), sem internet e sem chave de API. Os da Sprint 2 cobrem:

- **regras:** todas as verificações, alçada por custo, por categoria e por interdição, conversão kg → t, horas da equipe, km pelo carimbo da foto, rótulo da foto vindo da IA;
- **fluxo:** registro → aprovação → PDF, solicitação `CONCLUIDA` e SLA; supervisor + engenharia em duas etapas; papel errado, aprovador desconhecido e decisão inválida; bloqueio só forçando com justificativa; devolução e reenvio; falta de evidência e `SUBSTITUIDA`; exceções de entrada; contingência quando a OpenAI falha; ficha ilegível;
- **IA:** formato da chamada à OpenAI (imagens numeradas em `image_url`, PDF escaneado como `file`, `response_format` Pydantic) com cliente simulado; leitor por regras na ficha "parcial";
- **interface e voz:** painel completo por HTTP (enviar arquivos, recusar sem justificativa, aprovar, baixar o PDF, proteção de caminho dos arquivos); exceções na tela; agente de voz registrando, consultando, listando e decidindo; agente sem poder forçar bloqueio; estimativa de ganho.

---

## 12. Segurança e LGPD

- **Segredos fora do código:** chave da OpenAI e senha de app do Gmail só no `.env`, que está no `.gitignore`. Se algum segredo for publicado por engano, **gere outra chave na OpenAI e revogue a senha de app**.
- **Fotos e fichas ficam fora do Git:** `dados/atendimentos/` está no `.gitignore`. Fotos de rodovia podem mostrar placas de veículos e pessoas — na operação real, definir retenção e acesso.
- **Uploads controlados:** só PDF, JPG, PNG e WEBP, até 15 MB; os arquivos só são servidos de dentro da pasta da baixa (sem *path traversal*).
- **Minimização para a IA:** da solicitação vão só os dados técnicos (protocolo, categoria, local, resumo e prazo) — sem nome, e-mail ou telefone do solicitante; as imagens vão reduzidas.
- **Humano no circuito:** a IA não encerra nada; cada decisão tem nome, papel, data e justificativa.
- **Dados fictícios:** pessoas, equipes, preços e e-mails (`@example.com`) são inventados.

---

## 13. Limitações e próximos passos

**Limitações do protótipo**

- O painel **não tem login**: o aprovador escolhe o nome numa lista. Em produção, entraria o login corporativo (SSO) e o papel viria do cadastro.
- O painel roda em `127.0.0.1`; o link do e-mail usa `URL_PAINEL` (padrão `http://localhost:8000`).
- Pelo agente de voz os arquivos chegam como caminhos; num app real, as fotos viriam do celular da equipe junto com a fala.
- A IA pode ser enganada por foto editada; o carimbo de data/km reduz o risco, mas não substitui GPS e EXIF confiáveis.
- Tabela de preços e limites de alçada são ilustrativos.
- A leitura com a OpenAI real foi conferida só nos kits de exemplo (A–E, ilustrações geradas por código); com fotos reais de campo, a qualidade precisa ser medida com casos rotulados. Os testes automatizados usam uma IA simulada.
- SQLite atende um robô por vez; com várias instâncias, trocar por PostgreSQL.

**Próximos passos**

- App/WhatsApp para a equipe mandar fotos e falar com o agente no mesmo lugar (OpenAI Realtime API com as `FERRAMENTAS` deste repositório).
- GPS das fotos para conferir o km automaticamente.
- Integração com o sistema de ordens de serviço e de estoque (materiais baixados automaticamente).
- Avaliação rotulada da leitura de fichas e fotos, como a da Sprint 1 (`avaliacao/`).
- Painel de SLA por concessão e por equipe.

---

Projeto acadêmico para o Challenge Motiva. Não é um sistema oficial da Motiva; os dados são fictícios.