"""Gera documentos de campo SINTÉTICOS para demonstração e testes.

- Ficha de atendimento em PDF (como exportada por um app de campo).
- Ficha em papel fotografada (preenchida "à caneta", sobre a mesa, levemente torta).
- Fotos antes/depois desenhadas por código, com o carimbo de data, km e
  protocolo que as câmeras de campo costumam imprimir.

São ilustrações, não fotos reais. Para uma demonstração mais fiel, troquem por
fotos tiradas pela equipe (o fluxo aceita qualquer JPG/PNG).
"""

from __future__ import annotations

import math
import random
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

LARGURA, ALTURA = 1280, 960

# ---------------------------------------------------------------------------
# Fontes (DejaVu no Linux, Arial/Segoe no Windows; senão a fonte padrão)
# ---------------------------------------------------------------------------
_FONTES = {
    "normal": ["DejaVuSans.ttf", "arial.ttf", "segoeui.ttf", "Arial.ttf"],
    "negrito": ["DejaVuSans-Bold.ttf", "arialbd.ttf", "segoeuib.ttf", "Arial Bold.ttf"],
    "caneta": ["DejaVuSerif-Italic.ttf", "DejaVuSans-Oblique.ttf", "segoepr.ttf", "ariali.ttf", "Arial Italic.ttf"],
}


def fonte(tipo: str, tamanho: int) -> ImageFont.ImageFont:
    for nome in _FONTES[tipo]:
        for base in ("", "/usr/share/fonts/truetype/dejavu/", "C:/Windows/Fonts/", "/Library/Fonts/"):
            try:
                return ImageFont.truetype(base + nome, tamanho)
            except OSError:
                continue
    try:
        return ImageFont.load_default(tamanho)
    except TypeError:
        return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Texturas e elementos
# ---------------------------------------------------------------------------


def _ruido(h: int, w: int, base: tuple, sigma: float, rng: np.random.Generator) -> np.ndarray:
    arr = np.ones((h, w, 3), dtype=np.float32) * np.array(base, dtype=np.float32)
    arr += rng.normal(0, sigma, (h, w, 1))
    arr += rng.normal(0, sigma * 0.35, (h, w, 3))
    return arr


def _fundo(rng: np.random.Generator, noite: bool = False) -> Image.Image:
    arr = np.zeros((ALTURA, LARGURA, 3), dtype=np.float32)
    ceu = int(ALTURA * 0.2)
    mato = int(ALTURA * 0.3)
    topo, baixo = ((18, 24, 48), (40, 52, 90)) if noite else ((150, 190, 230), (205, 225, 240))
    for y in range(ceu):
        t = y / ceu
        arr[y, :] = [topo[i] * (1 - t) + baixo[i] * t for i in range(3)]
    verde = (35, 55, 30) if noite else (78, 112, 58)
    arr[ceu:mato] = _ruido(mato - ceu, LARGURA, verde, 16, rng)
    asfalto = (40, 40, 44) if noite else (92, 92, 96)
    arr[mato:] = _ruido(ALTURA - mato, LARGURA, asfalto, 15, rng)
    # agregado do asfalto (pontinhos claros e escuros)
    for _ in range(9000):
        x, y = rng.integers(0, LARGURA), rng.integers(mato, ALTURA)
        arr[y, x] += rng.choice([45, -35])
    # vinheta
    yy, xx = np.mgrid[0:ALTURA, 0:LARGURA]
    dist = np.sqrt(((xx - LARGURA / 2) / LARGURA) ** 2 + ((yy - ALTURA / 2) / ALTURA) ** 2)
    arr *= (1 - 0.35 * dist[..., None])
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _faixas(d: ImageDraw.ImageDraw, cor=(235, 235, 225)) -> None:
    topo = int(ALTURA * 0.3)
    # linha de bordo contínua (direita) e tracejada (centro), em perspectiva
    d.polygon([(1180, ALTURA), (1215, ALTURA), (930, topo), (918, topo)], fill=cor)
    for i in range(6):
        y1 = ALTURA - i * 120
        y2 = y1 - 70
        f1, f2 = (y1 - topo) / (ALTURA - topo), (y2 - topo) / (ALTURA - topo)
        x1, x2 = 330 + (520 - 330) * (1 - f1), 330 + (520 - 330) * (1 - f2)
        w1, w2 = 26 * f1 + 3, 26 * f2 + 3
        d.polygon([(x1 - w1, y1), (x1 + w1, y1), (x2 + w2, y2), (x2 - w2, y2)], fill=(230, 200, 60))


def _cone(d: ImageDraw.ImageDraw, x: int, y: int, escala: float = 1.0) -> None:
    h, b = 150 * escala, 46 * escala
    d.rectangle([x - b - 12 * escala, y - 10 * escala, x + b + 12 * escala, y + 6 * escala], fill=(25, 25, 25))
    d.polygon([(x - b, y - 10 * escala), (x + b, y - 10 * escala), (x + 8 * escala, y - h), (x - 8 * escala, y - h)],
              fill=(245, 110, 20))
    for t in (0.35, 0.62):
        yb = y - 10 * escala - (h - 10 * escala) * t
        w = b - (b - 8 * escala) * t
        d.polygon([(x - w, yb), (x + w, yb), (x + w * 0.9, yb - 16 * escala), (x - w * 0.9, yb - 16 * escala)],
                  fill=(245, 245, 245))


def _blob(cx: float, cy: float, rx: float, ry: float, rng: random.Random, n: int = 40, irregular: float = 0.22):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        r = 1 + rng.uniform(-irregular, irregular)
        pts.append((cx + rx * r * math.cos(a), cy + ry * r * math.sin(a)))
    return pts


def _carimbo(img: Image.Image, texto: str) -> None:
    camada = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    d.rectangle([0, ALTURA - 58, LARGURA, ALTURA], fill=(0, 0, 0, 150))
    d.text((18, ALTURA - 46), texto, font=fonte("negrito", 25), fill=(255, 220, 60, 255))
    img.paste(Image.alpha_composite(img.convert("RGBA"), camada).convert("RGB"))


# ---------------------------------------------------------------------------
# Cenas por categoria
# ---------------------------------------------------------------------------


def _cena_pavimento(img, d, estado, rng):
    _faixas(d)
    cx, cy = 690, 640
    if estado == "ANTES" or estado == "DEPOIS_PARCIAL":
        borda = _blob(cx, cy, 235, 120, rng)
        d.polygon(borda, fill=(120, 118, 112))
        d.polygon(_blob(cx, cy + 6, 215, 102, rng), fill=(42, 38, 34))
        for _ in range(500):  # brita solta no fundo
            x, y = rng.uniform(cx - 180, cx + 180), rng.uniform(cy - 70, cy + 80)
            d.ellipse([x, y, x + rng.uniform(3, 9), y + rng.uniform(2, 6)], fill=rng.choice([(95, 90, 82), (60, 56, 50), (130, 125, 115)]))
        d.polygon(_blob(cx + 40, cy + 30, 90, 30, rng, irregular=0.3), fill=(70, 80, 92))  # água
        for _ in range(9):  # trincas
            a = rng.uniform(0, 2 * math.pi)
            x0, y0 = cx + 230 * math.cos(a), cy + 118 * math.sin(a)
            pts = [(x0, y0)]
            for _ in range(5):
                x0 += 28 * math.cos(a) + rng.uniform(-14, 14)
                y0 += 16 * math.sin(a) + rng.uniform(-10, 10)
                pts.append((x0, y0))
            d.line(pts, fill=(35, 35, 35), width=3)
    if estado in ("DEPOIS", "DEPOIS_PARCIAL"):
        x1, y1, x2, y2 = cx - 270, cy - 140, cx + 270, cy + 150
        if estado == "DEPOIS_PARCIAL":
            x2 = cx - 20  # só metade recomposta
        rem = Image.fromarray(np.clip(_ruido(int(y2 - y1), int(x2 - x1), (36, 36, 39), 6, np.random.default_rng(3)), 0, 255).astype(np.uint8))
        img.paste(rem, (int(x1), int(y1)))
        d.rectangle([x1, y1, x2, y2], outline=(150, 150, 150), width=4)
    for x, y, e in ((200, 900, 1.0), (420, 520, 0.6), (1060, 560, 0.62)):
        _cone(d, x, y, e)


def _cena_sinalizacao(img, d, estado, rng):
    _faixas(d)
    d.polygon([(960, ALTURA), (LARGURA, ALTURA), (LARGURA, 300), (1000, 288)], fill=(96, 120, 70))  # acostamento gramado
    if estado == "ANTES":
        placa = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
        dp = ImageDraw.Draw(placa)
        dp.ellipse([5, 5, 295, 295], fill=(235, 235, 235), outline=(200, 30, 30), width=34)
        dp.text((150, 152), "100", font=fonte("negrito", 96), fill=(20, 20, 20), anchor="mm")
        placa = placa.resize((300, 130)).rotate(-12, expand=True)
        img.paste(placa, (930, 690), placa)
        d.line([(880, 860), (1240, 760)], fill=(130, 130, 130), width=14)  # poste caído
    else:
        d.rectangle([1088, 250, 1104, 820], fill=(140, 140, 145))
        d.ellipse([948, 120, 1244, 416], fill=(240, 240, 240), outline=(205, 25, 25), width=34)
        d.text((1096, 270), "100", font=fonte("negrito", 100), fill=(15, 15, 15), anchor="mm")
        d.rectangle([1060, 800, 1132, 830], fill=(170, 170, 170))  # base de concreto nova
    _cone(d, 820, 900, 0.9)


def _cena_defensa(img, d, estado, rng):
    _faixas(d)
    for i in range(7):  # postes em perspectiva
        f = i / 6
        x = 80 + 1100 * f
        h = 260 - 150 * f
        y = 860 - 300 * f
        d.rectangle([x - 9 * (1 - f * 0.6), y - h, x + 9 * (1 - f * 0.6), y], fill=(70, 72, 76))
    def faixa(pts_sup, cor):
        pts_inf = [(x, y + 70 * (1 - (x / LARGURA) * 0.6)) for x, y in reversed(pts_sup)]
        d.polygon(pts_sup + pts_inf, fill=cor)
    xs = np.linspace(40, 1240, 40)
    if estado == "ANTES":
        sup = []
        for x in xs:
            y = 620 - 300 * (x - 40) / 1200
            if 420 < x < 820:  # trecho amassado e caído
                y += 150 * math.sin((x - 420) / 400 * math.pi) + rng.uniform(-12, 12)
            sup.append((x, y))
        faixa(sup, (150, 132, 110))
        for _ in range(300):  # ferrugem
            x, y = rng.uniform(430, 810), rng.uniform(560, 720)
            d.ellipse([x, y, x + 6, y + 4], fill=(140, 80, 40))
        d.polygon([(500, 860), (760, 820), (790, 870), (520, 910)], fill=(120, 110, 100))  # lâmina no chão
    else:
        sup = [(x, 620 - 300 * (x - 40) / 1200) for x in xs]
        faixa(sup, (196, 200, 206))
        faixa([(x, y + 22 * (1 - x / LARGURA * 0.6)) for x, y in sup], (220, 224, 230))
    _cone(d, 260, 930, 0.9)


def _cena_drenagem(img, d, estado, rng):
    _faixas(d)
    d.polygon([(900, ALTURA), (LARGURA, ALTURA), (LARGURA, 300), (960, 288)], fill=(150, 148, 140))  # acostamento
    d.rectangle([1000, 560, 1210, 700], fill=(60, 60, 60))  # boca de lobo
    for x in range(1012, 1210, 22):
        d.rectangle([x, 570, x + 10, 690], fill=(25, 25, 25))
    tamanho = {"ANTES": 1.0, "DEPOIS_PARCIAL": 0.7, "DEPOIS": 0.0}[estado]
    if tamanho:
        agua = Image.new("RGBA", img.size, (0, 0, 0, 0))
        da = ImageDraw.Draw(agua)
        da.polygon(_blob(900, 690, 420 * tamanho, 150 * tamanho, rng, irregular=0.15), fill=(110, 130, 150, 200))
        da.polygon(_blob(860, 650, 220 * tamanho, 40 * tamanho, rng, irregular=0.2), fill=(190, 210, 230, 120))  # reflexo do céu
        img.paste(Image.alpha_composite(img.convert("RGBA"), agua).convert("RGB"))
        d = ImageDraw.Draw(img)
        for _ in range(int(160 * tamanho)):  # galhos e folhas sobre a grade
            x, y = rng.uniform(980, 1230), rng.uniform(540, 720)
            d.line([(x, y), (x + rng.uniform(-40, 40), y + rng.uniform(-12, 12))], fill=(90, 70, 40), width=4)
            d.ellipse([x, y, x + 10, y + 6], fill=(120, 100, 50))
    _cone(d, 700, 900, 0.9)
    return d


def _cena_vegetacao(img, d, estado, rng):
    _faixas(d)
    d.rectangle([1050, 260, 1064, 760], fill=(140, 140, 145))
    d.rectangle([930, 250, 1184, 400], fill=(20, 110, 60))
    d.text((1057, 325), "SAÍDA 88", font=fonte("negrito", 44), fill=(255, 255, 255), anchor="mm")
    altura = 520 if estado == "ANTES" else (330 if estado == "DEPOIS_PARCIAL" else 60)
    for _ in range(2600):
        x = rng.uniform(880, LARGURA)
        base = rng.uniform(720, 900)
        h = rng.uniform(0.5, 1.0) * altura
        d.line([(x, base), (x + rng.uniform(-30, 30), base - h)], fill=rng.choice([(70, 120, 50), (95, 140, 60), (60, 100, 40), (130, 150, 70)]), width=3)


def _cena_iluminacao(img, d, estado, rng):
    _faixas(d, cor=(170, 170, 160))
    for x, escala in ((1080, 1.0), (760, 0.6)):
        d.rectangle([x - 8 * escala, 140, x + 8 * escala, 900 - 300 * (1 - escala)], fill=(120, 120, 125))
        d.line([(x, 150), (x - 140 * escala, 150)], fill=(120, 120, 125), width=int(10 * escala))
        lx = x - 150 * escala
        if estado == "DEPOIS":
            brilho = Image.new("RGBA", img.size, (0, 0, 0, 0))
            db = ImageDraw.Draw(brilho)
            for r in range(260, 0, -20):
                db.ellipse([lx - r, 170 - r * 0.5, lx + r, 170 + r * 1.6], fill=(255, 220, 140, int(10 + (260 - r) / 4)))
            img.paste(Image.alpha_composite(img.convert("RGBA"), brilho).convert("RGB"))
            d = ImageDraw.Draw(img)
            d.ellipse([lx - 40 * escala, 150, lx + 40 * escala, 185], fill=(255, 240, 190))
        else:
            d.ellipse([lx - 40 * escala, 150, lx + 40 * escala, 185], fill=(55, 55, 60))
    return d


CENAS = {
    "PAVIMENTO": _cena_pavimento,
    "SINALIZACAO": _cena_sinalizacao,
    "DISPOSITIVOS_SEGURANCA": _cena_defensa,
    "DRENAGEM_TALUDES": _cena_drenagem,
    "VEGETACAO_LIMPEZA": _cena_vegetacao,
    "ILUMINACAO": _cena_iluminacao,
}


def foto(categoria: str, estado: str, carimbo: str, semente: int = 7) -> Image.Image:
    """estado: ANTES | DEPOIS | DEPOIS_PARCIAL"""
    rng_np, rng = np.random.default_rng(semente), random.Random(semente)
    img = _fundo(rng_np, noite=categoria == "ILUMINACAO")
    d = ImageDraw.Draw(img)
    CENAS.get(categoria, _cena_pavimento)(img, d, estado, rng)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    _carimbo(img, carimbo)
    return img


# ---------------------------------------------------------------------------
# Ficha de atendimento
# ---------------------------------------------------------------------------

CAMPOS = [
    ("Protocolo", "protocolo"), ("Equipe", "equipe"), ("Encarregado", "encarregado"),
    ("Data", "linha_data"), ("Rodovia", "linha_local"), ("Posição na via", "posicao"),
    ("Serviço executado", "servico"),
]
CAMPOS_FINAIS = [
    ("Interdição de faixa", "interdicao"), ("Sinalização de obra", "sinalizacao"), ("Situação", "situacao"),
    ("Pendências", "pendencias"), ("Justificativa de atraso", "justificativa"), ("Observações", "observacoes"),
    ("Assinatura do encarregado", "assinatura"),
]


def _preparar(dados: dict) -> dict:
    d = dict(dados)
    d["linha_data"] = f"{d['data']}   Chegada: {d['chegada']}   Saída: {d['saida']}"
    d["linha_local"] = f"{d['rodovia']}   KM: {d['km']}   Sentido: {d['sentido']}"
    for k in ("pendencias", "justificativa", "observacoes", "posicao"):
        d[k] = d.get(k) or "—"
    d.setdefault("assinatura", d["encarregado"])
    return d


def ficha_pdf(dados: dict, destino: Path) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    d = _preparar(dados)
    destino.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(destino), pagesize=A4)
    c.setTitle(f"Ficha de atendimento {d['protocolo']}")
    w, h = A4
    c.setFillColorRGB(0.11, 0.30, 0.85)
    c.rect(0, h - 70, w, 70, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, h - 38, "FICHA DE ATENDIMENTO DE CAMPO")
    c.setFont("Helvetica", 9)
    c.drawString(40, h - 55, "Motiva · Conservação Rodoviária · exportado do app de campo (exemplo fictício)")
    c.setFillColorRGB(0, 0, 0)
    y = h - 105

    def linha(rotulo: str, valor: str):
        nonlocal y
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(40, y, f"{rotulo}:")
        c.setFont("Helvetica", 10.5)
        largura_rot = c.stringWidth(f"{rotulo}: ", "Helvetica-Bold", 10.5)
        texto = str(valor)
        palavras, atual, linhas = texto.split(), "", []
        for p in palavras:
            teste = (atual + " " + p).strip()
            if c.stringWidth(teste, "Helvetica", 10.5) > w - 80 - largura_rot:
                linhas.append(atual)
                atual = p
            else:
                atual = teste
        linhas.append(atual)
        c.drawString(40 + largura_rot, y, linhas[0])
        for extra in linhas[1:]:
            y -= 14
            c.drawString(40 + largura_rot, y, extra)
        y -= 22

    for rotulo, chave in CAMPOS:
        linha(rotulo, d[chave])
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(40, y, "Materiais:")
    y -= 16
    c.setFont("Helvetica", 10.5)
    for m in d["materiais"]:
        c.drawString(56, y, f"- {m}")
        y -= 15
    y -= 8
    for rotulo, chave in CAMPOS_FINAIS:
        linha(rotulo, d[chave])
    c.setStrokeColorRGB(0.6, 0.6, 0.6)
    c.line(40, 60, w - 40, 60)
    c.setFont("Helvetica", 8)
    c.drawString(40, 48, "Documento gerado para demonstração acadêmica (Challenge Motiva). Dados fictícios.")
    c.save()
    return destino


def ficha_foto(dados: dict, destino: Path, semente: int = 11) -> Path:
    """A mesma ficha impressa, preenchida à caneta e fotografada sobre a mesa."""
    d = _preparar(dados)
    rng = random.Random(semente)
    papel = Image.new("RGB", (1240, 1700), (248, 246, 238))
    dp = ImageDraw.Draw(papel)
    dp.rectangle([0, 0, 1240, 120], fill=(30, 77, 216))
    dp.text((50, 34), "FICHA DE ATENDIMENTO DE CAMPO", font=fonte("negrito", 44), fill=(255, 255, 255))
    dp.text((50, 88), "Motiva · Conservação Rodoviária · preenchimento manual", font=fonte("normal", 22), fill=(220, 230, 255))
    rot, caneta = fonte("negrito", 27), fonte("caneta", 31)
    azul = (25, 45, 140)
    y = 170

    def campo(rotulo: str, valor: str, largura_max: int = 46):
        nonlocal y
        dp.text((50, y), f"{rotulo}:", font=rot, fill=(30, 30, 30))
        x = 50 + dp.textlength(f"{rotulo}: ", font=rot)
        palavras, atual, linhas = str(valor).split(), "", []
        for p in palavras:
            if len(atual) + len(p) > largura_max:
                linhas.append(atual)
                atual = p
            else:
                atual = (atual + " " + p).strip()
        linhas.append(atual)
        for i, texto in enumerate(linhas):
            dp.text((x + rng.uniform(-3, 3), y - 4 + i * 40 + rng.uniform(-2, 2)), texto, font=caneta, fill=azul)
            dp.line([(x, y + 34 + i * 40), (1190, y + 34 + i * 40)], fill=(190, 190, 190), width=1)
        y += 40 * len(linhas) + 26

    for rotulo, chave in CAMPOS:
        campo(rotulo, d[chave], 40 if chave != "servico" else 44)
    dp.text((50, y), "Materiais:", font=rot, fill=(30, 30, 30))
    y += 44
    for m in d["materiais"]:
        dp.text((90 + rng.uniform(-3, 3), y), f"- {m}", font=caneta, fill=azul)
        y += 44
    y += 10
    for rotulo, chave in CAMPOS_FINAIS:
        campo(rotulo, d[chave], 38)
    # assinatura rabiscada
    pts = [(700 + i * 18, y - 40 + 18 * math.sin(i / 1.7) + rng.uniform(-6, 6)) for i in range(22)]
    dp.line(pts, fill=azul, width=3)

    papel = papel.rotate(rng.uniform(-3.5, 3.5), expand=True, fillcolor=(0, 0, 0), resample=Image.BICUBIC)
    mesa = Image.fromarray(np.clip(_ruido(2000, 1600, (120, 86, 55), 14, np.random.default_rng(semente)), 0, 255).astype(np.uint8))
    sombra = Image.new("L", papel.size, 0)
    ImageDraw.Draw(sombra).rectangle([20, 20, papel.size[0] - 20, papel.size[1] - 20], fill=140)
    mesa.paste((30, 20, 10), (190, 170), sombra.filter(ImageFilter.GaussianBlur(25)))
    mascara = papel.convert("L").point(lambda v: 255 if v > 0 else 0)
    mesa.paste(papel, (160, 140), mascara)
    # luz desigual de foto de celular
    arr = np.asarray(mesa).astype(np.float32)
    yy, xx = np.mgrid[0:arr.shape[0], 0:arr.shape[1]]
    arr *= (1.05 - 0.25 * (xx / arr.shape[1]) - 0.1 * (yy / arr.shape[0]))[..., None]
    imagem = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    destino.parent.mkdir(parents=True, exist_ok=True)
    imagem.save(destino, quality=88)
    return destino


# ---------------------------------------------------------------------------
# Kit completo para um atendimento
# ---------------------------------------------------------------------------


def gerar_kit(dados: dict, categoria: str, pasta: Path, formato_ficha: str = "pdf",
              resultado: str = "concluido", com_fotos: bool = True, semente: int = 7) -> dict:
    """Gera ficha + fotos antes/depois. resultado: concluido | parcial."""
    pasta.mkdir(parents=True, exist_ok=True)
    kit = {"ficha": None, "fotos": []}
    kit["ficha"] = (ficha_foto(dados, pasta / "ficha_foto.jpg", semente) if formato_ficha == "foto"
                    else ficha_pdf(dados, pasta / "ficha.pdf"))
    if com_fotos:
        local = f"{dados['rodovia']} km {dados['km']} {dados['sentido']}"
        for estado, hora, nome in (("ANTES", dados["hora_foto_antes"], "antes"),
                                   ("DEPOIS" if resultado == "concluido" else "DEPOIS_PARCIAL", dados["hora_foto_depois"], "depois")):
            carimbo = f"{dados['data']} {hora}  |  {local}  |  {dados['protocolo']}  |  {nome.upper()}"
            caminho = pasta / f"foto_{nome}.jpg"
            foto(categoria, estado, carimbo, semente).save(caminho, quality=88)
            kit["fotos"].append((caminho, nome.upper()))
    return kit


def dados_para(s, agora: datetime, resultado: str = "concluido", atrasado: bool = False) -> dict:
    """Monta dados de ficha coerentes com uma solicitação real do registro (para demos ao vivo)."""
    from .modelos import formatar_km

    servicos = {
        "PAVIMENTO": ("Recomposição do pavimento com corte, limpeza, pintura de ligação e CBUQ compactado.",
                      ["Massa asfáltica (CBUQ): 0,6 t", "Emulsão asfáltica: 15 L"]),
        "SINALIZACAO": ("Reinstalação da placa de sinalização com novo suporte e base de concreto.",
                        ["Placa de sinalização com suporte: 1 un", "Concreto: 0,1 m³"]),
        "DISPOSITIVOS_SEGURANCA": ("Substituição do trecho danificado de defensa metálica e terminais.",
                                   ["Defensa metálica: 24 m", "Terminal de defensa: 2 un"]),
        "DRENAGEM_TALUDES": ("Desobstrução do dispositivo de drenagem e limpeza da sarjeta.", ["Brita: 0,5 m³"]),
        "ILUMINACAO": ("Troca de lâmpadas e reatores das luminárias apagadas.", ["Lâmpada / reator: 4 un"]),
        "VEGETACAO_LIMPEZA": ("Roçada manual e mecanizada do trecho e remoção do material.", []),
    }
    servico, materiais = servicos.get(s.categoria, ("Serviço de conservação.", []))
    chegada = agora.replace(second=0, microsecond=0)
    from datetime import timedelta

    if not atrasado and s.prazo_retorno:
        prazo = datetime.fromisoformat(s.prazo_retorno)
        if chegada > prazo:
            chegada = prazo - timedelta(minutes=20)
    saida = chegada + timedelta(minutes=55)
    return {
        "protocolo": s.protocolo, "equipe": f"{s.base_conservacao or 'Base de Conservação'} — Turma 1",
        "encarregado": "Marcos Antônio Ribeiro", "data": chegada.strftime("%d/%m/%Y"),
        "chegada": chegada.strftime("%H:%M"), "saida": saida.strftime("%H:%M"),
        "hora_foto_antes": (chegada + timedelta(minutes=4)).strftime("%H:%M"),
        "hora_foto_depois": (saida - timedelta(minutes=4)).strftime("%H:%M"),
        "rodovia": s.rodovia or "—", "km": formatar_km(s.km).replace(",", "+") if s.km is not None else "—",
        "sentido": (s.sentido or "—").title(), "posicao": s.local_na_via or "—",
        "servico": servico if resultado == "concluido" else servico + " Serviço interrompido antes do fim.",
        "materiais": materiais,
        "interdicao": f"Sim ({(chegada + timedelta(minutes=5)):%H:%M} às {(saida - timedelta(minutes=5)):%H:%M})",
        "sinalizacao": "Sim (cones e placa de obra)",
        "situacao": "Concluído" if resultado == "concluido" else "Parcial",
        "pendencias": None if resultado == "concluido" else "Retornar para concluir o serviço.",
        "justificativa": None, "observacoes": None,
    }