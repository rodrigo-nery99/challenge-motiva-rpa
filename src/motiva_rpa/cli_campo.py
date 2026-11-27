"""Comandos da Sprint 2 (baixa do atendimento de campo) para python main.py <comando>."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .config import RAIZ, carregar_config

AMOSTRAS_CAMPO = RAIZ / "amostras" / "campo"

# Cenários da demonstração: (pasta em amostras/campo, protocolo, o que mostra)
CENARIOS = [
    ("A_buraco_bandeirantes_ok", "CNS-2026-000001", "tudo certo — só supervisor"),
    ("B_defensa_dutra_engenharia", "CNS-2026-000003", "ficha em FOTO do papel + alçada da engenharia"),
    ("C_placa_castello_sla_vencido", "CNS-2026-000002", "prazo vencido sem justificativa"),
    ("D_bueiro_raposo_nao_concluido", "CNS-2026-000004", "fotos mostram que não terminou — bloqueio"),
]


def _fluxo(cfg=None):
    from .fluxo_campo import FluxoCampo
    from .pipeline import Pipeline

    return FluxoCampo(Pipeline.criar(cfg or carregar_config()))


def kit_da_pasta(pasta: Path) -> tuple[Path | None, list[tuple[Path, str]]]:
    ficha = next((p for p in sorted(pasta.glob("ficha*")) if p.suffix.lower() in (".pdf", ".jpg", ".jpeg", ".png")), None)
    fotos = [(p, "ANTES") for p in sorted(pasta.glob("foto_antes*"))] + [(p, "DEPOIS") for p in sorted(pasta.glob("foto_depois*"))]
    return ficha, fotos


def _tabela(linhas: list[list], cab: list[str]) -> str:
    larg = [max(len(str(x)) for x in col) for col in zip(cab, *linhas)]
    fmt = "  ".join(f"{{:<{w}}}" for w in larg)
    return "\n".join([fmt.format(*cab), fmt.format(*["-" * w for w in larg])] + [fmt.format(*map(str, l)) for l in linhas])


def _linha(a) -> list:
    return [f"nº {a.id}", a.protocolo, a.status, a.resultado_servico, f"{len(a.bloqueios)}/{len(a.alertas)}",
            "SUP+ENG" if a.alcada == "SUPERVISOR_ENGENHARIA" else "SUP", f"{a.segundos_processamento:.1f}s"]


CAB = ["baixa", "protocolo", "status", "resultado", "bloq/alert", "alçada", "tempo"]


# ---------------------------------------------------------------------------


def cmd_campo_demo(args) -> None:
    from .modelos_campo import ErroAtendimento
    from .robo import processar_pasta_eml

    cfg = carregar_config()
    if cfg.envio_modo == "smtp" and not cfg.envio_redirecionar_para:
        print("ENVIO_MODO=smtp sem ENVIO_REDIRECIONAR_PARA: usando modo arquivo nesta execução.")
        cfg.envio_modo = "arquivo"
    if args.limpar:
        if cfg.banco_dados.exists():
            cfg.banco_dados.unlink()
        for pasta in (cfg.pasta_atendimentos, cfg.pasta_saida / "relatorios", cfg.pasta_saida / "emails"):
            shutil.rmtree(pasta, ignore_errors=True)
        print("Banco, baixas, relatórios e e-mails anteriores apagados.")
    fluxo = _fluxo(cfg)
    print(f"IA da Sprint 1: {fluxo.pipeline.motor.nome} · IA de campo: {fluxo.motor.nome} · envio: {cfg.envio_modo}\n")

    if not fluxo.pipeline.repo.listar(limite=1):
        print("== 1/2  Criando as solicitações da Sprint 1 a partir de amostras/emails/ ==")
        processar_pasta_eml(fluxo.pipeline, RAIZ / "amostras" / "emails")
        print()

    print("== 2/2  Registrando as baixas de campo (ficha + fotos) ==")
    resultados = []
    for pasta, protocolo, descricao in CENARIOS:
        ficha, fotos = kit_da_pasta(AMOSTRAS_CAMPO / pasta)
        try:
            a = fluxo.registrar(protocolo, ficha, fotos, canal="cli", enviado_por=f"demo: {descricao}")
            resultados.append(_linha(a) + [descricao])
        except ErroAtendimento as exc:
            resultados.append(["—", protocolo, exc.codigo, "", "", "", "", exc.mensagem])
    print()
    print(_tabela(resultados, CAB + ["cenário"]))
    print("\nNenhuma baixa foi encerrada: todas esperam a decisão humana.")
    print("Abra o painel para aprovar:  python main.py web   →  http://localhost:8000/aprovacoes")


def cmd_baixa(args) -> None:
    from .modelos_campo import ErroAtendimento

    ficha = Path(args.ficha) if args.ficha else None
    fotos = [(Path(p), "ANTES") for p in args.antes or []] + [(Path(p), "DEPOIS") for p in args.depois or []]
    if args.kit:
        ficha_kit, fotos_kit = kit_da_pasta(Path(args.kit))
        ficha, fotos = ficha or ficha_kit, fotos or fotos_kit
    try:
        a = _fluxo().registrar(args.protocolo, ficha, fotos, args.relato or "", canal="cli")
    except ErroAtendimento as exc:
        print(f"Baixa não registrada ({exc.codigo}): {exc.mensagem}")
        return
    print(_tabela([_linha(a)], CAB))
    for v in a.verificacoes:
        if v["severidade"] != "OK":
            print(f"  [{v['severidade']}] {v['titulo']}: {v['detalhe']}")
    print(f"\nRelatório da IA:\n{a.relatorio.get('relatorio_tecnico', '')}")
    if a.status == "PENDENTE_EVIDENCIA":
        print(f"\nExceção: {a.motivo_status}. A equipe foi avisada; esta baixa não vai para aprovação.")
    else:
        print(f"\nDecida no painel: http://localhost:8000/aprovacoes/{a.id}")


def cmd_aprovacoes(args) -> None:
    pendentes = _fluxo().pendentes()
    print(_tabela([_linha(a) for a in pendentes], CAB) if pendentes else "Nenhuma baixa aguardando aprovação.")


def cmd_decidir(args) -> None:
    from .fluxo_campo import ErroAprovacao

    decisao = "APROVAR" if args.aprovar else "DEVOLVER"
    try:
        a = _fluxo().decidir(args.id, args.aprovador, decisao, args.comentario or "", forcar=args.forcar)
    except ErroAprovacao as exc:
        print(f"Decisão recusada: {exc}")
        return
    print(f"Baixa nº {a.id}: {a.status_descricao}." + (f" Relatório: {a.pdf_relatorio}" if a.pdf_relatorio else ""))


def cmd_gerar_ficha(args) -> None:
    from .amostras_campo import dados_para, gerar_kit
    from .modelos import agora
    from .registro import Repositorio

    cfg = carregar_config()
    s = Repositorio(cfg.banco_dados).por_protocolo(args.protocolo.upper())
    if s is None:
        print(f"Protocolo {args.protocolo} não encontrado. Liste com: python main.py listar")
        return
    resultado = "parcial" if args.parcial else "concluido"
    dados = dados_para(s, agora(), resultado, atrasado=args.atrasado)
    pasta = cfg.pasta_saida / "kits" / s.protocolo
    shutil.rmtree(pasta, ignore_errors=True)
    kit = gerar_kit(dados, s.categoria, pasta, args.formato, resultado, com_fotos=not args.sem_fotos)
    print(f"Kit gerado em {pasta.relative_to(RAIZ) if pasta.is_relative_to(RAIZ) else pasta}:")
    for p in [kit["ficha"], *[f for f, _ in kit["fotos"]]]:
        print(f"  {p.name}")
    print(f"\nRegistre pelo painel (Registrar baixa) ou com:\n  python main.py baixa {s.protocolo} --kit \"{pasta}\"")


def cmd_voz_campo(args) -> None:
    from . import agente_voz

    def chamar(nome, argumentos):
        print(f"\nAgente de voz → {nome}({json.dumps(argumentos, ensure_ascii=False)})")
        r = agente_voz.executar_ferramenta(nome, argumentos)
        print(f"  fala: {r.get('mensagem_para_falar')}")
        return r

    kit = AMOSTRAS_CAMPO / "E_iluminacao_freeway_voz"
    print("Simulação: eletricista da ViaSul termina a troca de lâmpadas e fala com o agente.")
    chamar("registrar_baixa_campo", {"protocolo": "CNS-2026-999999", "relato": "terminei o serviço"})
    chamar("registrar_baixa_campo", {
        "protocolo": "CNS-2026-000005", "nome_profissional": "Gustavo Hoffmann",
        "relato": "Troquei seis lâmpadas e dois reatores da passarela do km 18 da Freeway. Cheguei às 19:10 e saí às 20:25. "
                  "Tudo acendeu. Usei cones na base da escada."})
    chamar("registrar_baixa_campo", {
        "protocolo": "CNS-2026-000005", "nome_profissional": "Gustavo Hoffmann",
        "relato": "Mandei as fotos agora pelo aplicativo, junto com a ficha.",
        "ficha": str(kit / "ficha.pdf"),
        "fotos_antes": [str(kit / "foto_antes.jpg")], "fotos_depois": [str(kit / "foto_depois.jpg")]})
    chamar("consultar_baixa", {"protocolo": "CNS-2026-000005"})
    chamar("listar_baixas_pendentes", {})


def cmd_web(args) -> None:
    import uvicorn

    print(f"Painel em http://localhost:{args.porta}  ·  API e agente de voz em http://localhost:{args.porta}/docs")
    uvicorn.run("motiva_rpa.web.app:fabrica", factory=True, host=args.host, port=args.porta, reload=False)


def cmd_ganho(args) -> None:
    from .ganho import executar
    from .registro_campo import RepositorioAtendimentos

    cfg = carregar_config()
    segundos = None
    if cfg.banco_dados.exists():
        # só conta baixas lidas pela OpenAI: o motor de contingência é instantâneo e distorceria a média
        medidos = [a.segundos_processamento for a in RepositorioAtendimentos(cfg.banco_dados).listar(limite=1000)
                   if a.segundos_processamento and (a.motor_ia or "").startswith("openai")]
        segundos = sum(medidos) / len(medidos) if medidos else None
    r, destino = executar(segundos_robo=segundos)
    print(f"Tempo de pessoas por baixa: {r['min_manual']:g} min → {r['min_auto']:g} min (−{r['reducao_pct']:.0%})")
    print(f"Horas liberadas por mês: {r['horas_mes_economizadas']:,.0f} h · economia: R$ {r['economia_mes']:,.0f}/mês"
          .replace(",", "."))
    if segundos:
        print(f"Tempo medido do robô: {segundos:.1f} s por baixa")
    print(f"Relatório: {destino.relative_to(RAIZ)}")


# ---------------------------------------------------------------------------


def registrar_comandos(sub) -> None:
    p = sub.add_parser("campo-demo", help="Sprint 2: cria as solicitações e registra 4 baixas de campo de exemplo")
    p.add_argument("--limpar", action="store_true", help="apaga banco, baixas, relatórios e e-mails antes")
    p.set_defaults(func=cmd_campo_demo)

    p = sub.add_parser("baixa", help="Sprint 2: registra a baixa de um protocolo (ficha + fotos)")
    p.add_argument("protocolo")
    p.add_argument("--ficha")
    p.add_argument("--antes", nargs="*")
    p.add_argument("--depois", nargs="*")
    p.add_argument("--relato")
    p.add_argument("--kit", help="pasta com ficha.* e foto_antes*/foto_depois* (ex.: saída do gerar-ficha)")
    p.set_defaults(func=cmd_baixa)

    sub.add_parser("aprovacoes", help="Sprint 2: lista baixas aguardando aprovação").set_defaults(func=cmd_aprovacoes)

    p = sub.add_parser("decidir", help="Sprint 2: aprova ou devolve uma baixa")
    p.add_argument("id", type=int)
    p.add_argument("--aprovador", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--aprovar", action="store_true")
    g.add_argument("--devolver", action="store_true")
    p.add_argument("--comentario")
    p.add_argument("--forcar", action="store_true", help="aprova mesmo com bloqueio (exige comentário)")
    p.set_defaults(func=cmd_decidir)

    p = sub.add_parser("gerar-ficha", help="Sprint 2: gera ficha e fotos sintéticas para um protocolo (demo ao vivo)")
    p.add_argument("protocolo")
    p.add_argument("--formato", choices=["pdf", "foto"], default="pdf")
    p.add_argument("--parcial", action="store_true", help="fotos e ficha de serviço não concluído")
    p.add_argument("--atrasado", action="store_true", help="horário de chegada depois do prazo")
    p.add_argument("--sem-fotos", action="store_true", help="só a ficha (para mostrar a exceção de evidência)")
    p.set_defaults(func=cmd_gerar_ficha)

    sub.add_parser("voz-campo", help="Sprint 2: simula a equipe dando baixa pelo agente de voz").set_defaults(func=cmd_voz_campo)

    p = sub.add_parser("web", help="painel web + API + agente de voz (http://localhost:8000)")
    p.add_argument("--porta", type=int, default=8000)
    p.add_argument("--host", default="127.0.0.1")
    p.set_defaults(func=cmd_web)

    sub.add_parser("ganho", help="Sprint 2: calcula a estimativa de ganho (docs/estimativa_ganho.md)").set_defaults(func=cmd_ganho)