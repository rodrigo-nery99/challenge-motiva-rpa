"""Leitura dos documentos de campo: ficha de atendimento (PDF ou foto) e fotos.

- PDF com texto (exportado de app ou formulário digital): extrai o texto e os
  campos de formulário (AcroForm) localmente, com pypdf.
- PDF digitalizado (só imagem): sem texto para extrair; vai inteiro para a IA.
- Foto (JPG/PNG/WEBP): corrige a rotação, reduz o tamanho e guarda a data da
  câmera (EXIF), quando existir.
"""

from __future__ import annotations

import base64
import io
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

EXTENSOES_IMAGEM = {".jpg", ".jpeg", ".png", ".webp"}
EXTENSOES_ACEITAS = EXTENSOES_IMAGEM | {".pdf"}
TAMANHO_MAXIMO_MB = 15


class ErroDocumento(Exception):
    pass


@dataclass
class Documento:
    nome: str
    tipo: str  # FICHA_PDF | FICHA_IMAGEM | FOTO
    rotulo: str = ""  # ANTES | DEPOIS | "" (informado por quem enviou)
    texto: str = ""  # texto extraído do PDF
    campos_formulario: dict[str, str] = field(default_factory=dict)
    pdf_base64: str | None = None  # PDF digitalizado (sem texto), enviado inteiro à IA
    imagem_base64: str | None = None  # JPEG reduzido
    data_exif: str | None = None  # AAAA-MM-DD HH:MM da câmera
    largura: int = 0
    altura: int = 0

    @property
    def eh_imagem(self) -> bool:
        return self.imagem_base64 is not None

    @property
    def pdf_sem_texto(self) -> bool:
        return self.tipo == "FICHA_PDF" and not self.texto.strip() and not self.campos_formulario


def _validar(caminho: Path) -> bytes:
    if not caminho.exists():
        raise ErroDocumento(f"Arquivo não encontrado: {caminho.name}")
    if caminho.suffix.lower() not in EXTENSOES_ACEITAS:
        raise ErroDocumento(f"Formato não aceito: {caminho.name} (use PDF, JPG, PNG ou WEBP)")
    conteudo = caminho.read_bytes()
    if len(conteudo) > TAMANHO_MAXIMO_MB * 1024 * 1024:
        raise ErroDocumento(f"Arquivo maior que {TAMANHO_MAXIMO_MB} MB: {caminho.name}")
    if not conteudo:
        raise ErroDocumento(f"Arquivo vazio: {caminho.name}")
    return conteudo


def ler_pdf(caminho: Path) -> Documento:
    from pypdf import PdfReader

    conteudo = _validar(caminho)
    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        texto = "\n".join((pagina.extract_text() or "") for pagina in leitor.pages[:10])
        campos = {k: str(v) for k, v in (leitor.get_form_text_fields() or {}).items() if v not in (None, "")}
    except Exception as exc:
        raise ErroDocumento(f"PDF ilegível ou corrompido: {caminho.name} ({exc})") from exc
    doc = Documento(nome=caminho.name, tipo="FICHA_PDF", texto=texto.strip(), campos_formulario=campos)
    if doc.pdf_sem_texto:
        doc.pdf_base64 = base64.b64encode(conteudo).decode()
    return doc


def ler_imagem(caminho: Path, tipo: str = "FOTO", rotulo: str = "", lado_maximo: int = 1280) -> Documento:
    from PIL import Image, ImageOps, UnidentifiedImageError

    conteudo = _validar(caminho)
    try:
        img = Image.open(io.BytesIO(conteudo))
        data_exif = None
        try:
            exif = img.getexif()
            bruto = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal / DateTime
            if bruto:
                data_exif = datetime.strptime(str(bruto), "%Y:%m:%d %H:%M:%S").strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((lado_maximo, lado_maximo))
        saida = io.BytesIO()
        img.save(saida, format="JPEG", quality=85)
    except (UnidentifiedImageError, OSError) as exc:
        raise ErroDocumento(f"Imagem ilegível: {caminho.name}") from exc
    return Documento(
        nome=caminho.name, tipo=tipo, rotulo=rotulo.upper(), data_exif=data_exif,
        imagem_base64=base64.b64encode(saida.getvalue()).decode(), largura=img.width, altura=img.height,
    )


def ler_documento(caminho: Path, tipo: str, rotulo: str = "") -> Documento:
    """tipo: FICHA (PDF ou imagem) ou FOTO."""
    caminho = Path(caminho)
    if tipo == "FICHA":
        if caminho.suffix.lower() == ".pdf":
            return ler_pdf(caminho)
        return ler_imagem(caminho, tipo="FICHA_IMAGEM", lado_maximo=1600)  # mais resolução para ler o papel
    if caminho.suffix.lower() == ".pdf":
        raise ErroDocumento(f"{caminho.name}: foto do serviço precisa ser imagem (JPG/PNG), não PDF")
    return ler_imagem(caminho, tipo="FOTO", rotulo=rotulo)