# Roteiro do vídeo — Sprint 2: baixa do atendimento (4 a 5 minutos)

A avaliação pesa **fluxo ponta a ponta (40%)**, **uso da IA (25%)**, **aprovação humana e exceções (20%)** e **documentação e ganho (15%)**. O roteiro mostra cada um desses pontos na tela, nessa ordem de importância.

## Antes de gravar

- [ ] `.env` com `OPENAI_API_KEY` e `OPENAI_MODEL=gpt-4.1-mini`. **Grave com a IA ligada** — sem a chave as fotos não são analisadas.
- [ ] `python main.py testar-ia` responde com `Motor: openai:...`.
- [ ] `python main.py campo-demo --limpar` rodado (a coluna "tempo" deve mostrar alguns segundos por baixa, não 0.1 s).
- [ ] Confira no painel que a IA leu os 4 kits como esperado (A concluído, B engenharia, C prazo vencido, D parcial). Se algo vier diferente, ajuste as falas.
- [ ] Gere os kits da demonstração ao vivo (ficam em `saida/kits/<protocolo>/`):
  - `python main.py gerar-ficha CNS-2026-000010 --formato foto` (cena 3)
  - `python main.py gerar-ficha CNS-2026-000006 --sem-fotos` (cena 9)
- [ ] Confira com `python main.py listar` que CNS-2026-000010 é de iluminação, 000006 de roçada/limpeza e 000008 de ouvidoria (a numeração segue a ordem das amostras; se a IA classificar diferente, escolha outros protocolos). Não use o 000005 nas cenas do painel: ele é o protocolo do agente de voz (cena 10).
- [ ] `python main.py web` rodando; navegador em http://localhost:8000 com zoom 110–125%.
- [ ] Opcional: `ENVIO_MODO=smtp` + `ENVIO_REDIRECIONAR_PARA` para mostrar o PDF chegando no Gmail.
- [ ] Abertos: `docs/baixa_as_is.svg`, `docs/baixa_to_be.svg`, `docs/estimativa_ganho.md`, terminal com fonte grande.

## Cenas

| # | Tempo | O que mostrar | Fala sugerida |
|---|---|---|---|
| 1 | 0:00–0:25 | `docs/baixa_as_is.svg` | "Na Sprint 1 o robô recebia e encaminhava as solicitações de conservação. Agora fechamos o ciclo: a baixa do atendimento. Hoje a equipe termina o serviço, preenche uma ficha em papel, manda fotos no WhatsApp, alguém redigita, o supervisor confere no olho, calcula o custo à mão e o relatório depende de alguém lembrar." |
| 2 | 0:25–0:45 | `docs/baixa_to_be.svg` | "No fluxo novo a equipe envia a ficha e as fotos, a IA lê e compara antes e depois, as regras checam local, prazo e alçada, a IA escreve o relatório, e **só depois da aprovação de uma pessoa** o robô encerra a solicitação." |
| 3 | 0:45–1:25 | Painel → **Registrar baixa**: protocolo CNS-2026-000010, ficha = **foto do papel** do kit gerado (`saida/kits/CNS-2026-000010/`), fotos antes e depois → **Enviar** | "A equipe de elétrica terminou a troca de lâmpadas no trevo da SP-330. A ficha é uma foto do papel escrito à mão." Na página da baixa: "A IA leu a ficha da foto: equipe, horários, materiais. E olhou as fotos: antes as luminárias apagadas, depois acesas. Resultado: concluído." |
| 4 | 1:25–1:50 | Mesma página: cartões "O que a IA leu", "Custo estimado e alçada", "Verificações" | "Tudo virou dado estruturado. O robô calculou o custo pelos materiais e horas, aplicou a regra de alçada — abaixo de 5 mil reais, só supervisor — e rodou as verificações: protocolo da ficha, km, prazo, data das fotos, sinalização." |
| 5 | 1:50–2:15 | Cartão "Relatório escrito pela IA" → editar uma frase → escolher a supervisora → **Aprovar** → abrir o PDF | "A IA escreveu o relatório técnico e a mensagem para o solicitante. A supervisora pode corrigir o texto. Ao aprovar, o robô gera este PDF, encerra a solicitação, mede o SLA e avisa a equipe, o CCO e quem pediu." |
| 6 | 2:15–2:45 | **Aprovações → baixa nº 2 (defensa na Dutra)** → aprovar como supervisor → a baixa vai para engenharia → aprovar como engenheira | "Aqui a regra de decisão manda mais longe: defensa, custo acima de 5 mil e seis horas de interdição. O supervisor aprova, mas a baixa só fecha depois da engenharia — e a lista já mostra só engenheiros." |
| 7 | 2:45–3:20 | **Baixa nº 4 (bueiro na Raposo)** → mostrar as fotos e o BLOQUEIO → clicar Aprovar → erro → **Devolver** com motivo | "Exceção: a ficha diz parcial e a IA viu na foto depois que o bueiro continua com água. O robô bloqueia. Aprovar só marcando que assume a responsabilidade e escrevendo o porquê. O certo aqui é devolver — a solicitação continua aberta e a equipe recebe o motivo." |
| 8 | 3:20–3:40 | **Baixa nº 3 (placa na Castello)** → Aprovar sem comentário → recusa | "Outra exceção: a equipe chegou depois do prazo e não explicou. O robô não deixa aprovar sem justificativa." |
| 9 | 3:40–4:00 | **Registrar baixa** de CNS-2026-000006 só com a ficha (sem foto depois). Depois abra `/baixas/nova?protocolo=CNS-2026-000008` (ouvidoria — o formulário normal nem lista esse protocolo) e envie | "E se faltar evidência? A baixa nem entra na fila: fica pendente e a equipe é avisada do que falta. E um protocolo que não é de conservação é recusado na entrada." |
| 10 | 4:00–4:20 | Terminal: `python main.py voz-campo` | "O mesmo fluxo pode ser disparado pelo agente de voz: o encarregado fala o protocolo, o agente avisa o que falta e, com as fotos, manda para aprovação. O supervisor também pode listar e decidir por voz — menos forçar bloqueio, que exige o painel." |
| 11 | 4:20–4:50 | `docs/estimativa_ganho.md` | "Nas nossas premissas, cada baixa passa de 49 para 7 minutos de trabalho de pessoas, 86% a menos — cerca de 1.260 horas por mês. A IA custa uns 3 centavos por baixa. Os 7 minutos que ficam incluem de propósito a revisão do supervisor." |

## Dicas

- Grave em 1080p e corte as esperas da IA (cada leitura leva alguns segundos).
- Se a IA classificar algo diferente do esperado (ex.: kit A como "inconclusivo"), mostre isso como ponto a favor: a regra pede justificativa e a pessoa decide.
- Plano B sem internet: rode tudo sem a chave e explique a contingência (cena 3 vira "a IA está fora; o robô leu a ficha por regras e obriga o aprovador a conferir as fotos").
- Não mostre o `.env` na tela.