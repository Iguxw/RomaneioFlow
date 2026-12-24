# -*- coding: utf-8 -*-
"""Gerador de romaneios de entrega a partir de NF-e.
Instalação: python -m pip install -r requirements.txt
Execução: python RomaneioFlow.py
Leitor de código de barras no modo teclado, configurado para enviar Enter.
Validação local e consulta opcional pela API pública do Consulta DANFE.
Use apenas chaves para as quais você tem autorização.
"""
import math
import sqlite3
import zipfile
from xml.sax.saxutils import escape as xml_escape
import base64
import binascii
import json
import queue
import threading
import time
import urllib.request
import urllib.error
import os
import re
import sys
import argparse
import io
import secrets
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

try:
    from defusedxml import ElementTree as ET
    from PIL import Image
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.utils import ImageReader
except ImportError:
    raise SystemExit("Instale as dependências com python -m pip install -r requirements.txt")

pt = 1.0

# ═══════════════════════════════════════════════════════════════
# CONSTANTES DE LAYOUT
# ═══════════════════════════════════════════════════════════════
PAGE_W, PAGE_H = A4
MAR_T = 20 * pt
MAR_B = 20 * pt
MAR_L = 20 * pt
MAR_R = 20 * pt
CW = PAGE_W - MAR_L - MAR_R

P_C1 = 0.16
P_C2 = 0.58
P_C3 = 0.26

H_ROW1 = 38 * pt
H_ROW2 = 22 * pt
BLOCO_H = 75 * pt
MAX_BLOCOS = 8

PRETO = HexColor("#000000")
BRANCO = white


class RomaneioGenerator:
    def __init__(self, dados, notas, saida, logo_path=None, logo_secundaria=None):
        self.d = dados
        self.notas = notas
        self.saida = saida
        self.logo_path = logo_path
        self.logo_secundaria = logo_secundaria

    def gerar(self):
        c = canvas.Canvas(self.saida, pagesize=A4)
        c.setTitle("Romaneio de Entrega")
        total_pag = max(1, math.ceil(len(self.notas) / MAX_BLOCOS))
        pag = 1
        idx = 0

        while idx < len(self.notas):
            lote = self.notas[idx: idx + MAX_BLOCOS]
            self._pagina(c, lote, pag, total_pag)
            idx += MAX_BLOCOS
            if idx < len(self.notas):
                c.showPage()
                pag += 1

        c.save()

    def _pagina(self, c, notas, pag, total):
        y = PAGE_H - MAR_T
        y = self._cabecalho(c, y, pag, total)
        for nf in notas:
            y = self._bloco_nf(c, nf, y)
        self._assinaturas_finais(c, y)

    def _cabecalho(self, c, y, pag, total):
        x = MAR_L
        h1 = H_ROW1

        c.setStrokeColor(PRETO)
        c.setLineWidth(1.0)
        c.rect(x, y - h1, CW, h1, stroke=1, fill=0)

        logo_w = CW * P_C1
        if self.logo_path and os.path.exists(self.logo_path):
            c.drawImage(
                self.logo_path, x + 2, y - h1 + 5,
                width=logo_w - 4, height=h1 - 10,
                preserveAspectRatio=True, mask="auto"
            )

        if not (self.logo_path and os.path.exists(self.logo_path)):
            nome = self.d.get("empresa", "").strip()
            tamanho = 11
            while nome and c.stringWidth(nome, "Helvetica-Bold", tamanho) > logo_w - 8 and tamanho > 6:
                tamanho -= 0.25
            while nome and c.stringWidth(nome, "Helvetica-Bold", tamanho) > logo_w - 8:
                nome = nome[:-1]
            if nome:
                c.setFont("Helvetica-Bold", tamanho)
                c.drawString(x + 4, y - h1 + 12, nome)
        c.setFont("Helvetica-Bold", 11)
        c.drawCentredString(
            x + logo_w + (CW - logo_w) / 2, y - h1 + 12,
            "Relatório de Fechamento de Carga de Motorista"
        )

        c.setFont("Helvetica", 7)
        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        c.drawRightString(x + CW - 5, y - 9, f"Emissão: {agora}  |  Página {pag} de {total}")

        y2 = y - h1
        h2 = H_ROW2
        c.rect(x, y2 - h2, CW, h2, stroke=1, fill=0)

        c.setFont("Helvetica", 8)
        info_y = y2 - h2 + 7
        curr_x = x + 5

        infos = [
            ("Carregamento:", self.d.get("carregamento", "")),
            ("Motorista:", self.d.get("motorista", "")),
            ("Placa:", self.d.get("placa", "")),
        ]

        for (label, val), fraction in zip(infos, (0.25, 0.53, 0.22)):
            width = CW * fraction - 10
            text = f'{label} {val}'
            size = 8
            while c.stringWidth(text, 'Helvetica-Bold', size) > width and size > 4:
                size -= 0.25
            c.setFont('Helvetica-Bold', size)
            c.drawString(curr_x, info_y, text)
            curr_x += CW * fraction

        return y2 - h2

    def _bloco_nf(self, c, nf, y):
        x = MAR_L
        bh = BLOCO_H
        c1w = CW * P_C1
        c3w = CW * P_C3

        c.setLineWidth(0.8)
        c.rect(x, y - bh, CW, bh, stroke=1, fill=0)

        c.setLineWidth(0.5)
        h_mid = bh - 30
        c.line(x, y - h_mid, x + CW, y - h_mid)
        c.line(x + c1w, y - h_mid, x + c1w, y - bh)
        c.line(x + CW - c3w, y, x + CW - c3w, y - bh)

        ty = y - 8
        c.setFont("Helvetica", 6)
        c.drawString(
            x + 2, ty,
            "RECEBEMOS DE: OS PRODUTOS CONSTANTES NA NF E BOLETOS INDICADO(S) AO LADO"
        )

        c.setFont("Helvetica-Bold", 8)
        empresa_txt = f"Cliente: {nf.get('empresa') or 'NÃO INFORMADO'}"
        # Limita o tamanho para não invadir a coluna da NF.
        max_w = CW - c3w - 8
        while c.stringWidth(empresa_txt, "Helvetica-Bold", 8) > max_w and len(empresa_txt) > 10:
            empresa_txt = empresa_txt[:-5] + "..."
        c.drawString(x + 2, ty - 10, empresa_txt)
        c.setFont("Helvetica-Bold", 6)
        c.drawCentredString(
            x + (CW - c3w) / 2,
            y - h_mid + 4,
            "COMPROVANTE DE ENTREGA E ACEITE"
        )

        rx = x + CW - c3w + 5
        # Linhas independentes: número e valor nunca se sobrepõem.
        def fit(text, yy, font, size, width):
            while c.stringWidth(text, font, size) > width and size > 4:
                size -= 0.25
            c.setFont(font, size)
            c.drawString(rx, yy, text)
            return rx + c.stringWidth(text, font, size)

        # Preserva as posições e as larguras originais dos textos.
        nf_end = fit(f"NF: {nf.get('nf', '')}", y - 9, 'Helvetica-Bold', 9, c3w - 10)
        valor_end = fit(f"VALOR: {self._fmt_valor(nf.get('valor'))}", y - 18, 'Helvetica-Bold', 8, c3w - 10)
        logo_ok = self.logo_secundaria and os.path.exists(self.logo_secundaria)
        w = c3w - (62 if logo_ok else 10)
        codigo_end = fit(f"Cod Cli: {nf.get('cod_cli') or '—'}", y - 27, 'Helvetica', 6.5, w)
        numcar_end = fit(f"Numcar: {self.d.get('carregamento', '')}", y - 35, 'Helvetica', 7, w)
        vols = nf.get("volumes")
        vol_end = fit("Volumes: " + (str(vols) + (" (parcial)" if nf.get("volumes_parcial") else "") if vols is not None else "—"), y - 42, 'Helvetica', 6.5, w)
        if logo_ok:
            # Procura a maior área livre à direita das linhas da NF.
            # Os recuos também protegem a linha divisória e a borda do bloco.
            logo = ImageReader(self.logo_secundaria)
            img_w, img_h = logo.getSize()
            right = x + CW - 5
            bottom = y - h_mid + 4
            margin = 5
            areas = [
                (max(nf_end, valor_end, codigo_end, numcar_end, vol_end) + margin, y - 4),
                (max(valor_end, codigo_end, numcar_end, vol_end) + margin, y - 14),
                (max(codigo_end, numcar_end, vol_end) + margin, y - 24),
            ]
            best = None
            for left, top in areas:
                free_w, free_h = right - left, top - bottom
                if free_w <= 0 or free_h <= 0:
                    continue
                scale = min(free_w / img_w, free_h / img_h)
                if best is None or scale > best[0]:
                    best = (scale, left, top)

            if best is not None:
                scale, left, top = best
                draw_w, draw_h = img_w * scale, img_h * scale
                logo_x = left + (right - left - draw_w) / 2
                logo_y = bottom + (top - bottom - draw_h) / 2
                c.drawImage(logo, logo_x, logo_y, width=draw_w,
                            height=draw_h, preserveAspectRatio=True, mask='auto')

        by = y - h_mid
        c.setFont("Helvetica", 6)
        c.drawString(x + 2, by - 8, "DATA DE RECEBIMENTO")
        c.drawCentredString(x + c1w / 2, by - 22, "_______/_______/_______")

        c.setFont("Helvetica", 6)
        c.drawString(
            x + c1w + 5, by - 8,
            "IDENTIFICAÇÃO E ASSINATURA DO CLIENTE / RECEBEDOR"
        )
        c.drawString(x + CW - c3w - 60, by - 22, "RG / CPF:")
        c.line(x + c1w + 5, by - 25, x + CW - c3w - 70, by - 25)

        c.setFont("Helvetica-Bold", 6)
        c.drawString(x + CW - c3w + 5, by - 8, "Conferência")
        c.drawString(x + CW - 45, by - 8, "Volume")
        c.drawString(x + CW - 20, by - 8, "Item")

        c.rect(x + CW - c3w + 15, by - 25, 10, 10)
        c.rect(x + CW - 40, by - 25, 10, 10)
        c.rect(x + CW - 15, by - 25, 10, 10)

        return y - bh - 5

    def _assinaturas_finais(self, c, y):
        x = MAR_L
        y -= 30
        c.setFont("Helvetica-Bold", 10)

        c.drawString(x, y, "Assinatura Motorista:")
        c.line(x + 105, y, x + 380, y)

        c.drawString(x + 390, y, "Data:")
        c.line(x + 420, y, x + CW, y)

        y -= 40
        c.drawString(x, y, "Assinatura:")
        c.line(x + 65, y, x + 380, y)

    @staticmethod
    def _fmt_valor(v):
        return fmt_valor(v)



UFS = {11,12,13,14,15,16,17,21,22,23,24,25,26,27,28,29,31,32,33,35,41,42,43,50,51,52,53}
CAMPOS = ("empresa", "cnpj", "valor", "cod_cli", "pedido")
MAX_XML_BYTES = 5 * 1024 * 1024

def digito_verificador(base):
    soma = sum(int(d) * (2 + i % 8) for i, d in enumerate(reversed(base)))
    resto = soma % 11
    return str(0 if resto in (0, 1) else 11 - resto)

def documento(s):
    s = re.sub(r'[. /-]', '', s.strip())
    if re.fullmatch(r'[0-9]{14}', s):
        return f'{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:]}'
    if re.fullmatch(r'[0-9]{11}', s):
        return f'{s[:3]}.{s[3:6]}.{s[6:9]}-{s[9:]}'
    if not s:
        return ""
    raise ValueError("CNPJ/CPF deve ter 14 ou 11 dígitos.")

def ler_chave(texto):
    chave = re.sub(r'[\s.\-]', '', texto.strip())
    if chave.lower().startswith('nfe'):
        chave = chave[3:]
    if not re.fullmatch(r'[0-9]{44}', chave):
        raise ValueError("A chave deve ter exatamente 44 dígitos numéricos.")
    if digito_verificador(chave[:-1]) != chave[-1]:
        raise ValueError("Dígito verificador incorreto. Confira a chave e tente novamente.")
    if int(chave[:2]) not in UFS or not 1 <= int(chave[4:6]) <= 12:
        raise ValueError("UF ou mês inválido na chave.")
    if chave[20:22] != '55':
        raise ValueError("Apenas NF-e modelo 55 é aceita neste romaneio.")
    if int(chave[25:34]) == 0:
        raise ValueError("Número de NF inválido.")
    return dict(chave=chave, nf=chave[25:34], serie=chave[22:25],
                emitente=documento(chave[6:20]), emissao=f'{chave[4:6]}/20{chave[2:4]}',
                empresa="", cnpj="", valor=None, cod_cli="", pedido="", fonte="Chave")

def fmt_valor(v):
    if v is None or v == "":
        return "NÃO INFORMADO"
    return "R$ " + format(Decimal(v), ",.2f").replace(",", "|").replace(".", ",").replace("|", ".")

def valor_manual(s):
    s = s.strip().replace("R$", "").replace(" ", "")
    if not s:
        return None
    if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]{1,2})?', s):
        raise ValueError("Valor inválido. Use o padrão brasileiro, ex.: 1.234,56.")
    return Decimal(s.replace(".", "").replace(",", "."))

def ler_xml(path):
    with Path(path).open("rb") as arquivo:
        return ler_xml_bytes(arquivo.read(MAX_XML_BYTES + 1))

ENDERECO_TAGS = {"logradouro":"xLgr","numero":"nro","complemento":"xCpl",
                 "bairro":"xBairro","municipio":"xMun","codigo_municipio":"cMun",
                 "uf":"UF","cep":"CEP","pais":"xPais","codigo_pais":"cPais",
                 "telefone":"fone"}

def endereco_xml(no):
    if no is None: return {}
    return {nome:(no.findtext(tag) or "").strip() for nome,tag in ENDERECO_TAGS.items()
            if (no.findtext(tag) or "").strip()}

def campos_xml(no, caminho=None):
    """Todos os campos textuais e atributos do grupo fiscal, com caminho e índices."""
    if no is None: return []
    caminho=caminho or no.tag
    if no.tag in ("Signature","SignatureValue","X509Certificate"): return []
    linhas=[]
    for k,v in no.attrib.items():
        linhas.append({"campo":caminho+"/@"+k,"valor":v})
    valor=(no.text or "").strip()
    if valor: linhas.append({"campo":caminho,"valor":valor})
    contagem={}
    for filho in no: contagem[filho.tag]=contagem.get(filho.tag,0)+1
    indices={}
    for filho in no:
        indices[filho.tag]=indices.get(filho.tag,0)+1
        suf=f"[{indices[filho.tag]}]" if contagem[filho.tag]>1 else ""
        linhas.extend(campos_xml(filho,caminho+"/"+filho.tag+suf))
    return linhas

def soma_transporte(inf,tag,inteiro=False):
    vols=inf.findall("transp/vol")
    vals=[]
    for vol in vols:
        v=(vol.findtext(tag) or "").strip()
        if not re.fullmatch(r"[0-9]+" if inteiro else r"[0-9]+(?:\.[0-9]+)?",v): continue
        vals.append(int(v) if inteiro else Decimal(v))
    return (sum(vals) if vals else None, bool(vals and len(vals)!=len(vols)))

def detalhe_xml(inf,raiz,chave):
    end={}
    for nome,caminho in (("Destinatário","dest/enderDest"),("Emitente","emit/enderEmit"),
                         ("Entrega informada na NF","entrega"),("Retirada informada na NF","retirada")):
        loc=endereco_xml(inf.find(caminho))
        if loc: end[nome]=loc
    destino=end.get("Entrega informada na NF") or end.get("Destinatário") or {}
    origem="Local de entrega" if end.get("Entrega informada na NF") else "Endereço do destinatário"
    local=dict(destino,origem=origem) if destino else {}
    grupos={}
    for nome,caminho in (("Identificação","ide"),("Emitente","emit"),("Destinatário","dest"),
                          ("Local de entrega","entrega"),("Local de retirada","retirada"),
                          ("Totais e impostos","total"),("Transporte e volumes","transp"),
                          ("Cobrança","cobr"),("Pagamento","pag"),("Informações adicionais","infAdic"),
                          ("Intermediador","infIntermed"),("Exportação","exporta"),("Compra","compra")):
        c=campos_xml(inf.find(caminho))
        if c: grupos[nome]=c
    produtos=[]
    for det in inf.findall("det"):
        prod=det.find("prod")
        if prod is None: continue
        item={"item":det.get("nItem","")}
        for tag in ("cProd","xProd","cEAN","cEANTrib","NCM","CEST","CFOP","uCom","qCom","vUnCom","vProd","xPed","nItemPed"):
            item[tag]=(prod.findtext(tag) or "").strip()
        produtos.append(item)
    protocolo=next((pr for pr in raiz.findall(".//infProt") if (pr.findtext("chNFe") or "").strip()==chave),None)
    if protocolo is not None: grupos["Protocolo informado"]=campos_xml(protocolo)
    volumes,vol_parcial=soma_transporte(inf,"qVol",True)
    pesoB,pb_parcial=soma_transporte(inf,"pesoB")
    pesoL,pl_parcial=soma_transporte(inf,"pesoL")
    campos=campos_xml(inf)
    if protocolo is not None: campos.extend(campos_xml(protocolo))
    return dict(localizacao=local,volumes=volumes,volumes_parcial=vol_parcial,peso_bruto=pesoB,peso_liquido=pesoL,
                peso_bruto_parcial=pb_parcial,peso_liquido_parcial=pl_parcial,
                data_emissao=(inf.findtext("ide/dhEmi") or inf.findtext("ide/dEmi") or "").strip(),
                detalhes={"enderecos":end,"grupos":grupos,"produtos":produtos,"campos":campos})

def ler_xml_bytes(dados):
    if len(dados) > MAX_XML_BYTES:
        raise ValueError("XML acima de 5 MB.")
    raiz = ET.fromstring(dados, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    for no in raiz.iter():
        no.tag = no.tag.split('}')[-1]
    infs = [raiz] if raiz.tag == 'infNFe' else raiz.findall('.//infNFe')
    if not infs:
        raise ValueError("XML sem NF-e.")
    notas = []
    for inf in infs:
        def get(tag):
            return (inf.findtext(tag) or "").strip()
        nota = ler_chave(inf.get("Id", ""))
        if get("ide/mod") not in ("", "55"):
            raise ValueError("Modelo no XML diverge da chave de NF-e.")
        for campo, valor in (("nNF", nota["nf"]), ("serie", nota["serie"])):
            real = get("ide/" + campo)
            if not real.isdigit() or int(real) != int(valor):
                raise ValueError("Número/série no XML diverge da chave.")
        emitente = get("emit/CNPJ")
        if emitente and documento(emitente) != nota["emitente"]:
            raise ValueError("Emitente no XML diverge da chave.")
        valor = get("total/ICMSTot/vNF")
        if not re.fullmatch(r'[0-9]{1,13}(?:\.[0-9]{1,2})?', valor):
            raise ValueError("XML sem valor total válido.")
        adicional = get("infAdic/infCpl")
        cod = re.search(r'\b(?:C[ÓO]D(?:IGO)?\.?\s*(?:DO\s*)?CLIENTE|COD\.?\s*CLI)\s*[:\-]?\s*(\d+)', adicional, re.I)
        pedidos = list(dict.fromkeys((n.text or "").strip() for n in inf.findall("det/prod/xPed") if (n.text or "").strip()))
        if not pedidos:
            ped = re.search(r'\bPEDIDO\s*[:#-]\s*([A-Z0-9./-]+)', adicional, re.I)
            if ped:
                pedidos = [ped.group(1)]
        nota.update(empresa=get("dest/xNome"), cnpj=documento(get("dest/CNPJ") or get("dest/CPF")),
                    valor=Decimal(valor), cod_cli=cod.group(1) if cod else "",
                    pedido=", ".join(pedidos), fonte="XML local")
        nota.update(detalhe_xml(inf,raiz,nota["chave"]))
        notas.append(nota)
    return notas

API_URL = "https://consultadanfe.com/api/v1/consulta"
MAX_RESPONSE = 20 * 1024 * 1024

class ConsultaErro(Exception):
    def __init__(self, mensagem, espera=0):
        super().__init__(mensagem)
        self.espera = espera

class SemRedirecionamento(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def consulta_online(chave, opener=None):
    """Consulta a API documentada. Envia apenas a chave, não envia XML ou dados do motorista."""
    chave = ler_chave(chave)["chave"]
    req = urllib.request.Request(API_URL, data=json.dumps({"chave": chave, "format": "json"}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "User-Agent": "RomaneioPorChave/2.0"}, method="POST")
    opener = opener or urllib.request.build_opener(SemRedirecionamento())
    try:
        with opener.open(req, timeout=35) as resposta:
            if resposta.status == 202:
                raise ConsultaErro("NF pendente no serviço. Tente mais tarde.")
            if resposta.status != 200:
                raise ConsultaErro("Resposta inesperada do serviço.")
            bruto = resposta.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as exc:
        codigo = exc.headers.get("X-Error-Code", "")
        if exc.code == 429:
            try:
                espera = max(60, int(exc.headers.get("Retry-After", "60")))
            except ValueError:
                espera = 60
            raise ConsultaErro("Limite do serviço atingido. Aguarde o prazo indicado.", espera) from None
        if codigo == "data_fora_da_janela":
            raise ConsultaErro("NF fora da janela gratuita de consulta online.") from None
        mensagens = {400:"Chave rejeitada pela API ou fora da janela de datas.",
                     401:"API exige autenticação.",403:"Acesso à API não autorizado.",
                     404:"NF não localizada pelo Consulta DANFE.",
                     422:"A API não conseguiu recuperar os dados da nota.",
                     500:"Erro interno do Consulta DANFE.",503:"Serviço temporariamente indisponível. Tente mais tarde."}
        raise ConsultaErro(mensagens.get(exc.code, f"Consulta indisponível (HTTP {exc.code}).")) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ConsultaErro("Sem resposta da API. Verifique a internet e tente novamente.") from None
    if len(bruto) > MAX_RESPONSE:
        raise ConsultaErro("Resposta do serviço excede o tamanho permitido.")
    try:
        obj = json.loads(bruto)
        if not isinstance(obj, dict) or obj.get("status") != "ok" or obj.get("chave") != chave or obj.get("tipo") != "nfe":
            raise ValueError("Resposta não corresponde à chave solicitada.")
        if obj.get("xml_base64"):
            dados = base64.b64decode(obj["xml_base64"], validate=True)
        elif isinstance(obj.get("xml"), str) and obj["xml"].strip():
            dados = obj["xml"].encode("utf-8")
        else:
            raise ValueError("Consulta não retornou XML com os dados.")
        notas = ler_xml_bytes(dados)
        matches = [n for n in notas if n["chave"] == chave]
        if len(matches) != 1:
            raise ValueError("XML não corresponde à chave consultada.")
        nota = matches[0]
        nota["fonte"] = "Consulta DANFE"
        return nota
    except (ValueError, TypeError, binascii.Error, ET.ParseError, InvalidOperation) as exc:
        raise ConsultaErro("Resposta sem dados XML válidos para esta chave. Use XML local ou edição manual.") from exc

class FilaConsulta:
    """Um único worker, sem bloquear a bipagem. Respeita o limite e Retry-After."""
    def __init__(self, consultar=consulta_online):
        self.pedidos = queue.Queue()
        self.resultados = queue.Queue()
        self.consultar = consultar
        self.liberado = 0.0
        self.ultima = 0.0
        self.worker = threading.Thread(target=self._rodar, daemon=True)
        self.worker.start()

    def enviar(self, chave, token):
        self.pedidos.put((chave, token))

    def _rodar(self):
        while True:
            chave, token = self.pedidos.get()
            if time.monotonic() < self.liberado:
                restante = math.ceil(self.liberado-time.monotonic())
                self.resultados.put((chave,token,None,f"Limite da API: aguarde {restante} s para tentar novamente."))
                continue
            time.sleep(max(0, 1.1 - (time.monotonic() - self.ultima)))
            self.ultima = time.monotonic()
            try:
                nota = self.consultar(chave)
                self.resultados.put((chave,token,nota,""))
            except ConsultaErro as exc:
                if exc.espera:
                    self.liberado = time.monotonic() + exc.espera
                self.resultados.put((chave,token,None,str(exc)))
            except Exception:
                self.resultados.put((chave,token,None,"Falha inesperada na consulta. Tente novamente mais tarde."))


def incompleta(nota):
    return not nota["empresa"] or not nota["cnpj"] or nota["valor"] is None


# ── Aplicação web local ──────────────────────────────────────────
def json_default(o):
    if isinstance(o, Decimal): return str(o)
    raise TypeError(type(o).__name__)

def serializar(o):
    return json.dumps(o, ensure_ascii=False, default=json_default)

def texto(v, limite=200):
    return str(v or "").strip()[:limite]

def validar_logo(data):
    if not data: return ""
    if not isinstance(data,str) or not data.startswith("data:image/") or ";base64," not in data:
        raise ValueError("Selecione uma imagem PNG ou JPG válida.")
    raw=base64.b64decode(data.split(",",1)[1],validate=True)
    if len(raw)>4*1024*1024: raise ValueError("Logo limitada a 4 MB.")
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>16_000_000: raise ValueError("Imagem grande demais.")
        im.thumbnail((1000,500))
        im=im.convert("RGBA")
        out=io.BytesIO(); im.save(out,format="PNG")
    return "data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()

def chave_de_pdf(raw):
    if not raw.startswith(b"%PDF-"): raise ValueError("Arquivo não é PDF.")
    try:
        leitor = PdfReader(io.BytesIO(raw))
        if leitor.is_encrypted:
            raise ValueError("PDF protegido. Informe a chave ou importe o XML.")
        texto_pdf = "\n".join(page.extract_text() or "" for page in leitor.pages)
    except PyPdfError as exc:
        raise ValueError("Não foi possível ler o PDF. Informe a chave ou importe o XML.") from exc
    candidatos=set(re.findall(r"(?<![0-9])(?:[0-9]{4}[\s.\-]*){10}[0-9]{4}(?![0-9])",texto_pdf))
    chaves=set()
    for c in candidatos:
        try: chaves.add(ler_chave(c)["chave"])
        except ValueError: pass
    if len(chaves)!=1:
        raise ValueError("PDF sem uma chave NF-e única identificável. Bipe ou digite a chave; PDF digitalizado pode exigir leitura manual.")
    return next(iter(chaves))

class ConflitoAlocacao(Exception):
    def __init__(self, conflitos, destino):
        self.conflitos=conflitos
        self.destino=destino
        super().__init__("Uma ou mais NFs já possuem outra alocação. Confirme a mudança.")

def destino_carga(cfg):
    return {k:texto(cfg.get(k),140) for k in ("motorista","placa","carregamento")}

def identidade_carga(d):
    motorista=" ".join(str(d.get("motorista","")).split()).casefold()
    placa=re.sub(r"[\s-]+","",str(d.get("placa",""))).upper()
    carga=" ".join(str(d.get("carregamento","")).split()).casefold()
    if carga.isdigit(): carga=carga.lstrip("0") or "0"
    return motorista,placa,carga

class Flow:
    def __init__(self, diretorio, consultar=consulta_online):
        self.dir=Path(diretorio); self.dir.mkdir(parents=True,exist_ok=True)
        self.arquivo=self.dir/"dados.json"
        self.lock=threading.RLock()
        self.fila=FilaConsulta(consultar)
        self.seq=0
        self.state={"notas":{}, "base":{}, "config":{"empresa":"","motorista":"","placa":"","carregamento":"","logo1":"","logo2":"","online":False,"cor":"#176b61"}}
        if self.arquivo.exists():
            try:
                self.state=json.loads(self.arquivo.read_text(encoding="utf-8"))
            except (OSError,ValueError) as e:
                raise RuntimeError("Não foi possível ler os dados locais. Preserve a pasta antes de restaurar.") from e
        self.state.setdefault("alocacoes",{})
        self.state.setdefault("historico",[])
        for n in self.state["notas"].values():
            if n.get("consulta")=="fila":
                n.update(consulta="erro",erro="A consulta foi interrompida; tente novamente.")
        self.save()

    def save(self):
        tmp=self.arquivo.with_suffix(".tmp")
        tmp.write_text(serializar(self.state),encoding="utf-8")
        os.replace(tmp,self.arquivo)

    def drain(self):
        while True:
            try: k,t,n,erro=self.fila.resultados.get_nowait()
            except queue.Empty: break
            atual=self.state["notas"].get(k)
            if not atual or atual.get("token")!=t or atual.get("consulta")!="fila": continue
            if erro: atual.update(consulta="erro",erro=erro)
            else:
                n=json.loads(serializar(n)); n.update(arquivo="Consulta online",fonte="Consulta DANFE")
                self.state["base"][k]=dict(n)
                atual.update(n,consulta="ok",erro="")
            self.save()

    def enqueue(self,k):
        self.seq+=1; self.state["notas"][k].update(consulta="fila",token=self.seq,erro="")
        self.fila.enviar(k,self.seq)

    def conflitos(self,chaves,destino,confirmacoes=None):
        confirmacoes=confirmacoes if isinstance(confirmacoes,dict) else {}
        conflitos=[]
        for k in chaves:
            anterior=self.state["alocacoes"].get(k)
            if anterior and identidade_carga(anterior)!=identidade_carga(destino):
                # A confirmação está vinculada à versão exata da alocação e ao destino.
                esperado=confirmacoes.get(k)
                if not isinstance(esperado,dict) or esperado.get("id")!=anterior["id"] or identidade_carga(esperado.get("destino") or {})!=identidade_carga(destino):
                    conflitos.append(dict(anterior,chave=k))
        if conflitos: raise ConflitoAlocacao(conflitos,destino)

    def registrar(self,notas,destino,emissao_id):
        agora=datetime.now().isoformat(timespec="seconds")
        for n in notas:
            k=n["chave"]
            anterior=self.state["alocacoes"].get(k)
            evento="Alocada" if anterior is None else ("Reimpressão" if identidade_carga(anterior)==identidade_carga(destino) else "Realocada")
            atual=dict(destino,id=secrets.token_hex(12),chave=k,nf=n["nf"],cliente=n.get("empresa",""),data=agora,romaneio=emissao_id)
            self.state["alocacoes"][k]=atual
            self.state["historico"].append(dict(acao=evento,data=agora,chave=k,nf=n["nf"],anterior=anterior,atual=atual,romaneio=emissao_id))
        self.save()

    def scan(self,chave,confirmacoes=None,destino=None,selecionar_existente=False):
        nota=ler_chave(chave); k=nota["chave"]
        existente=k in self.state["notas"]
        if existente and not selecionar_existente: raise ValueError(f"NF {nota['nf']} já está no romaneio.")
        destino=destino_carga(destino if destino is not None else self.state["config"])
        if k in self.state["alocacoes"] and not all(destino.values()):
            raise ValueError("Esta NF já foi alocada. Preencha motorista, placa e carregamento para conferir o novo destino.")
        self.conflitos([k],destino,confirmacoes)
        if existente:
            return {"mensagem":f"NF {nota['nf']} já está na lista. Selecionada, sem duplicar.","chave":k}
        base=self.state["base"].get(k)
        self.state["notas"][k]=dict(base or nota)
        if (not base or not base.get("detalhes")) and self.state["config"]["online"]: self.enqueue(k)
        self.save()
        return {"mensagem":f"NF {nota['nf']} adicionada.","chave":k}

    def act(self,rota,d):
        with self.lock:
            self.drain()
            notas,base,cfg=self.state["notas"],self.state["base"],self.state["config"]
            if rota=="detail":
                fonte=base if d.get("base") else notas
                n=fonte.get(d["chave"])
                if not n: raise ValueError("Nota não encontrada.")
                return n
            if rota=="scan":
                return self.scan(d["chave"],d.get("confirmacoes"),d.get("destino"),bool(d.get("selecionar_existente")))
            if rota=="history":
                return {"alocacoes":self.state["alocacoes"],"historico":list(reversed(self.state["historico"]))}
            if rota=="release":
                k=d["chave"]
                anterior=self.state["alocacoes"].get(k)
                if not anterior or anterior["id"]!=d.get("id"):
                    raise ValueError("A alocação mudou ou não existe mais. Atualize o histórico.")
                motivo=texto(d.get("motivo"),300)
                if not motivo: raise ValueError("Informe o motivo da liberação.")
                self.state["alocacoes"].pop(k)
                self.state["historico"].append(dict(acao="Liberada",data=datetime.now().isoformat(timespec="seconds"),
                    chave=k,nf=anterior["nf"],anterior=anterior,atual=None,motivo=motivo))
                self.save();return {"mensagem":"Alocação liberada; a NF pode ser alocada novamente."}
            if rota=="pdf-key":
                raw=base64.b64decode(d["pdf"],validate=True)
                if len(raw)>5*1024*1024: raise ValueError("PDF acima de 5 MB.")
                return {"chave":chave_de_pdf(raw)}
            if rota=="import":
                raw=base64.b64decode(d["xml"],validate=True)
                lista=ler_xml_bytes(raw)
                nome=texto(Path(d.get("nome","nota.xml")).name,150)
                novos=0; incluidos=[]
                for n in lista:
                    n=json.loads(serializar(n)); k=n["chave"]; n["arquivo"]=nome
                    duplicada=k in base and base[k].get("fonte")=="XML local" and base[k].get("detalhes") and not d.get("substituir")
                    if not duplicada:
                        base[k]=n; novos+=1
                        if k in notas: notas[k].update(n,consulta="ok",erro="")
                    if d.get("adicionar") and k not in notas:
                        notas[k]=dict(base[k]); incluidos.append(k)
                self.save(); return {"mensagem":f"{novos} NF(s) indexada(s); {len(incluidos)} adicionada(s) à lista.", "incluidas":incluidos}
            if rota=="base/delete":
                for k in d["chaves"]: base.pop(k,None)
                self.save(); return {"mensagem":"Registros removidos da base. Romaneio e arquivos originais não foram alterados."}
            if rota=="notes/delete":
                for k in d["chaves"]: notas.pop(k,None)
                self.save(); return {"mensagem":"Notas retiradas do romaneio."}
            if rota=="clear":
                notas.clear(); self.save(); return {"mensagem":"Romaneio limpo. Base preservada."}
            if rota=="retry":
                if not cfg["online"]: raise ValueError("Ative a consulta online nas configurações.")
                count=0
                for k in d["chaves"]:
                    if k in notas and notas[k].get("consulta")!="fila":
                        if k in base and base[k].get("detalhes") and not incompleta(base[k]):
                            notas[k].update(base[k],consulta="ok",erro="")
                        else: self.enqueue(k)
                        count+=1
                self.save(); return {"mensagem":f"{count} NF(s) encaminhada(s)."}
            if rota=="edit":
                n=notas.get(d["chave"])
                if not n: raise ValueError("Nota não encontrada.")
                if n.get("consulta")=="fila": raise ValueError("Aguarde o resultado da consulta.")
                edit={c:texto(d.get(c),500) for c in CAMPOS}
                edit["cnpj"]=documento(edit["cnpj"]); v=valor_manual(edit["valor"]); edit["valor"]=str(v) if v is not None else None
                if "localizacao" in d:
                    antiga=n.get("localizacao") or {}
                    loc={k:texto(d["localizacao"].get(k),200) for k in ("logradouro","numero","complemento","bairro","municipio","uf","cep")}
                    if any(loc[k]!=(antiga.get(k) or "") for k in loc):
                        edit["localizacao"]=dict(loc,origem="Entrega (ajuste manual)") if any(loc.values()) else {}
                n.update(edit,fonte="Dados manuais",consulta="manual",erro="")
                self.save(); return {"mensagem":"Dados da NF atualizados."}
            if rota=="config":
                atualizado=dict(cfg)
                for k in ("empresa","motorista","placa","carregamento"):
                    if k in d: atualizado[k]=texto(d[k],140)
                if "online" in d: atualizado["online"]=bool(d["online"])
                if "cor" in d:
                    if not re.fullmatch(r"#[0-9a-fA-F]{6}",d["cor"]): raise ValueError("Cor inválida.")
                    atualizado["cor"]=d["cor"]
                for k in ("logo1","logo2"):
                    if k in d: atualizado[k]=validar_logo(d[k])
                cfg.update(atualizado)
                self.save(); return {"mensagem":"Configurações salvas."}
            if rota=="pdf":
                destino=destino_carga(d.get("destino",cfg))
                if not all(destino.values()): raise ValueError("Preencha motorista, placa e carregamento.")
                selecionadas=[notas[k] for k in dict.fromkeys(d["chaves"]) if k in notas] if "chaves" in d else list(notas.values())
                if not selecionadas: raise ValueError("Adicione ou selecione as notas do romaneio.")
                if any(n.get("consulta")=="fila" for n in selecionadas): raise ValueError("Aguarde as consultas antes de gerar.")
                if any(incompleta(n) for n in selecionadas) and not d.get("aceitar_pendencias"):
                    raise ValueError("Existem notas com campos não informados. Complete os dados ou confirme a geração.")
                self.conflitos([n["chave"] for n in selecionadas],destino,d.get("confirmacoes"))
                with tempfile.TemporaryDirectory() as tmp:
                    logos=[]
                    for k in ("logo1","logo2"):
                        if cfg[k]:
                            p=Path(tmp)/f"{k}.png";p.write_bytes(base64.b64decode(cfg[k].split(",",1)[1]));logos.append(str(p))
                        else: logos.append(None)
                    output=io.BytesIO()
                    RomaneioGenerator(dict(cfg,**destino),selecionadas,output,*logos).gerar()
                    pdf=output.getvalue()
                # Só a geração concluída efetiva a alocação. Remover do rascunho não a libera.
                self._pdf_emitido=pdf
                self.registrar(selecionadas,destino,secrets.token_hex(8))
                return pdf
            raise ValueError("Operação não reconhecida.")


# ── V3: armazenamento, rascunhos e documentos emitidos ─────────
def nova_carga(dados=None, notas=None, esperado=0):
    return {"dados":destino_carga(dados or {}),"notas":notas or {}, "esperado":esperado}

def xlsx_relatorio(tabelas):
    ns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg="http://schemas.openxmlformats.org/package/2006/relationships"
    def cel(v):
        if isinstance(v,(int,float,Decimal)) and not isinstance(v,bool):
            return "<c><v>"+str(v)+"</v></c>"
        return '<c t="inlineStr"><is><t xml:space="preserve">'+xml_escape(str(v if v is not None else ""))+"</t></is></c>"
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'+"".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1,len(tabelas)+1))+"</Types>")
        z.writestr("_rels/.rels",f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'+"".join(f'<sheet name="{xml_escape(nome)}" sheetId="{i}" r:id="rId{i}"/>' for i,nome in enumerate(tabelas,1))+"</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",f'<Relationships xmlns="{pkg}">'+"".join(f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(tabelas)+1))+"</Relationships>")
        for i,linhas in enumerate(tabelas.values(),1):
            rows="".join(f'<row r="{j}">'+ "".join(cel(v) for v in row)+"</row>" for j,row in enumerate(linhas,1))
            z.writestr(f"xl/worksheets/sheet{i}.xml",f'<worksheet xmlns="{ns}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetData>{rows}</sheetData></worksheet>')
    return out.getvalue()

class FlowV3(Flow):
    def __init__(self,diretorio,consultar=consulta_online):
        self.dir=Path(diretorio);self.dir.mkdir(parents=True,exist_ok=True)
        self.arquivo=self.dir/"dados_v3.sqlite3"
        self.lock=threading.RLock();self.fila=FilaConsulta(consultar);self.seq=0
        self.pending_pdf=None
        self.db=sqlite3.connect(self.arquivo,check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS pdfs (id TEXT PRIMARY KEY, data BLOB NOT NULL)")
        row=self.db.execute("SELECT data FROM state WHERE id=1").fetchone()
        if row:
            self.state=json.loads(row[0])
        else:
            antigo=self.dir/"dados.json"
            self.state=json.loads(antigo.read_text(encoding="utf-8")) if antigo.exists() else {
                "notas":{},"base":{},"config":{"empresa":"","motorista":"","placa":"","carregamento":"","logo1":"","logo2":"","online":False,"cor":"#176b61"}}
        self._preparar()
        self.save()
        self.backup_diario()

    def _preparar(self):
        st=self.state
        for k,v in (("alocacoes",{}),("historico",[]),("base",{}),("emissoes",{}),("motoristas",{})):
            st.setdefault(k,v)
        # Atualizações de V2/V3 antigas não presumem autorização para envio externo.
        if not st["config"].get("online_opt_in_v31"):
            st["config"]["online"]=False
            st["config"]["online_opt_in_v31"]=True
        st["config"].setdefault("online",False)
        st["config"].setdefault("som",True)
        if not st.get("rascunhos"):
            a=secrets.token_hex(8);st["rascunhos"]={a:nova_carga(st["config"],st.get("notas",{}))};st["ativo"]=a
        if st.get("ativo") not in st["rascunhos"]: st["ativo"]=next(iter(st["rascunhos"]))
        self._ativar(st["ativo"])
        for draft in st["rascunhos"].values():
            for n in draft["notas"].values():
                if n.get("consulta")=="fila": n.update(consulta="erro",erro="Consulta interrompida; reconsulte.")

    def _ativar(self,k):
        self.state["ativo"]=k
        draft=self.state["rascunhos"][k]
        self.state["notas"]=draft["notas"]
        self.state["config"].update(draft["dados"])

    def _sync(self):
        d=self.state["rascunhos"][self.state["ativo"]]
        d["notas"]=self.state["notas"];d["dados"]=destino_carga(self.state["config"])

    def save(self):
        self._sync()
        snapshot={k:v for k,v in self.state.items() if k!="notas"}
        with self.db:
            self.db.execute("INSERT INTO state(id,data) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",(serializar(snapshot),))
            if self.pending_pdf:
                k,b=self.pending_pdf
                self.db.execute("INSERT INTO pdfs(id,data) VALUES(?,?)",(k,b))
        self.pending_pdf=None

    def drain(self):
        while True:
            try:k,t,n,erro=self.fila.resultados.get_nowait()
            except queue.Empty:break
            atual=next((d["notas"][k] for d in self.state["rascunhos"].values() if k in d["notas"] and d["notas"][k].get("token")==t and d["notas"][k].get("consulta")=="fila"),None)
            if atual is None:continue
            if erro:atual.update(consulta="erro",erro=erro)
            else:
                n=json.loads(serializar(n));n.update(arquivo="Consulta online",fonte="Consulta DANFE")
                self.state["base"][k]=dict(n);atual.update(n,consulta="ok",erro="")
            self.save()

    def registrar(self,notas,destino,emissao_id):
        # PDF exato e metadados são gravados na mesma transação que o vínculo.
        estado = self.state
        alocacoes = estado["alocacoes"]
        historico = estado["historico"]
        emissoes = estado["emissoes"]
        motoristas = estado["motoristas"]
        anteriores = {nota["chave"]: alocacoes.get(nota["chave"]) for nota in notas}
        tamanho_historico = len(historico)
        nome = destino["motorista"]
        chave_motorista = nome.casefold()
        motorista_anterior = motoristas.get(chave_motorista)
        emissoes[emissao_id]=dict(destino,id=emissao_id,data=datetime.now().isoformat(timespec="seconds"),quantidade=len(notas),
            nf=[{"chave":n["chave"],"nf":n["nf"],"cliente":n.get("empresa","")} for n in notas],
            rascunho=estado["ativo"])
        self.pending_pdf=(emissao_id,self._pdf_emitido)
        motoristas[chave_motorista] = {"nome": nome, "placa": destino["placa"]}
        try:
            super().registrar(notas,destino,emissao_id)
        except Exception:
            self.pending_pdf = None
            emissoes.pop(emissao_id)
            del historico[tamanho_historico:]
            for chave, anterior in anteriores.items():
                if anterior is None:
                    alocacoes.pop(chave, None)
                else:
                    alocacoes[chave] = anterior
            if motorista_anterior is None:
                motoristas.pop(chave_motorista, None)
            else:
                motoristas[chave_motorista] = motorista_anterior
            raise

    def backup_bytes(self):
        self.save()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"backup.sqlite3";dst=sqlite3.connect(path)
            try:self.db.backup(dst)
            finally:dst.close()
            return path.read_bytes()

    def backup_diario(self):
        folder=self.dir/"backups";folder.mkdir(exist_ok=True)
        path=folder/(datetime.now().strftime("%Y-%m-%d")+".sqlite3")
        if not path.exists():
            tmp=path.with_suffix(".tmp");tmp.write_bytes(self.backup_bytes());os.replace(tmp,path)

    def backup_antes_restaurar(self):
        folder=self.dir/"backups";folder.mkdir(exist_ok=True)
        p=folder/("antes_restaurar_"+datetime.now().strftime("%Y%m%d_%H%M%S")+"_"+secrets.token_hex(3)+".sqlite3")
        p.write_bytes(self.backup_bytes())

    def restore(self,raw):
        if not raw.startswith(b"SQLite format 3\x00"):raise ValueError("Selecione um backup SQLite do RomaneioFlow V3.")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"restore.sqlite3";path.write_bytes(raw)
            src=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
            try:
                src.execute("PRAGMA trusted_schema=OFF")
                if src.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise ValueError("Backup danificado.")
                row=src.execute("SELECT data FROM state WHERE id=1").fetchone()
                if not row:raise ValueError("Backup sem dados do RomaneioFlow.")
                novo=json.loads(row[0]);pdfs=src.execute("SELECT id,data FROM pdfs").fetchall()
                if not isinstance(novo,dict) or not isinstance(novo.get("rascunhos"),dict) or not novo["rascunhos"] or not isinstance(novo.get("config"),dict) or not isinstance(novo.get("base"),dict):
                    raise ValueError("Backup não compatível.")
                if any(not isinstance(d,dict) or not isinstance(d.get("notas"),dict) or not isinstance(d.get("dados"),dict) for d in novo["rascunhos"].values()):raise ValueError("Rascunhos inválidos no backup.")
                if any(not isinstance(b,bytes) or not b.startswith(b"%PDF-") for _,b in pdfs):raise ValueError("Documentos do backup inválidos.")
                if set(novo.get("emissoes",{})) != {k for k,_ in pdfs}:raise ValueError("Backup com histórico de PDFs inconsistente.")
            finally:src.close()
        self.backup_antes_restaurar()
        # Reinicializa consultas interrompidas e nunca aceita resultados antigos no novo estado.
        antigo=self.state
        try:
            self.state=novo
            # Um backup não equivale a uma autorização atual para consultas externas.
            self.state["config"]["online"]=False
            self._preparar();self._sync()
            with self.db:
                self.db.execute("DELETE FROM pdfs")
                self.db.executemany("INSERT INTO pdfs(id,data) VALUES(?,?)",pdfs)
                snapshot={k:v for k,v in self.state.items() if k!="notas"}
                self.db.execute("UPDATE state SET data=? WHERE id=1",(serializar(snapshot),))
        except Exception:
            self.state=antigo;raise
        self.fila=FilaConsulta(self.fila.consultar) if hasattr(self.fila,"consultar") else FilaConsulta()
        return {"mensagem":"Backup restaurado. Cópia anterior preservada."}

    def reserva(self,chave):
        for k,d in self.state["rascunhos"].items():
            if k!=self.state["ativo"] and chave in d["notas"] and chave not in self.state["alocacoes"]:
                return d["dados"].get("carregamento") or "Rascunho sem número"
        return None

    def scan(self,chave,confirmacoes=None,destino=None,selecionar_existente=False):
        k=ler_chave(chave)["chave"];r=self.reserva(k)
        if r and k not in self.state["notas"]:
            raise ValueError("Esta NF já está em outro rascunho ("+r+"). Remova-a daquele rascunho para transferir.")
        return super().scan(chave,confirmacoes,destino,selecionar_existente)

    def resumo(self):
        self.drain();self._sync()
        st={k:v for k,v in self.state.items() if k not in ("historico","rascunhos","emissoes")}
        st["rascunhos"]=[]
        for k,d in self.state["rascunhos"].items():
            notas=d["notas"];dados=d["dados"]
            alocadas=sum(identidade_carga(self.state["alocacoes"].get(ch,{}))==identidade_carga(dados) and ch in self.state["alocacoes"] for ch in notas)
            st["rascunhos"].append(dict(dados,id=k,esperado=d.get("esperado",0),quantidade=len(notas),alocadas=alocadas))
        st["emissoes_total"]=len(self.state["emissoes"])
        for tipo in ("notas","base"):
            st[tipo]={k:{a:b for a,b in n.items() if a!="detalhes"} for k,n in self.state[tipo].items()}
        return st

    def act(self,rota,d):
        with self.lock:
            self.drain();self._sync()
            if d.get("rascunho") and d["rascunho"]!=self.state["ativo"] and rota in ("scan","import","pdf","config","edit","notes/delete","clear","retry"):
                raise ValueError("O carregamento ativo mudou. Atualize a página antes de continuar.")
            st=self.state
            if rota=="draft/new":
                k=secrets.token_hex(8);st["rascunhos"][k]=nova_carga(d.get("dados"));self._ativar(k);self.save();return {"mensagem":"Novo carregamento iniciado."}
            if rota=="draft/open":
                if d["id"] not in st["rascunhos"]:raise ValueError("Rascunho não encontrado.")
                self._ativar(d["id"]);self.save();return {"mensagem":"Carregamento aberto."}
            if rota=="draft/delete":
                k=d["id"]
                if k not in st["rascunhos"]:raise ValueError("Rascunho não encontrado.")
                st["rascunhos"].pop(k)
                if not st["rascunhos"]:
                    a=secrets.token_hex(8);st["rascunhos"][a]=nova_carga()
                if k==st["ativo"]:self._ativar(next(iter(st["rascunhos"])))
                self.save();return {"mensagem":"Rascunho excluído. Alocações e PDFs emitidos preservados."}
            if rota=="draft/expected":
                n=int(d.get("esperado",0))
                if not 0<=n<=100000:raise ValueError("Quantidade esperada inválida.")
                st["rascunhos"][st["ativo"]]["esperado"]=n;self.save();return {"mensagem":"Quantidade esperada atualizada."}
            if rota=="driver/save":
                nome=texto(d.get("nome"),140);placa=texto(d.get("placa"),14).upper()
                if not nome:raise ValueError("Informe o motorista.")
                st["motoristas"][nome.casefold()]={"nome":nome,"placa":placa};self.save();return {"mensagem":"Motorista salvo."}
            if rota=="driver/delete":
                st["motoristas"].pop(str(d["id"]),None);self.save();return {"mensagem":"Cadastro removido."}
            if rota=="history":
                r=super().act(rota,d);r["emissoes"]=list(reversed(list(st["emissoes"].values())));return r
            if rota=="pdf-history":
                row=self.db.execute("SELECT data FROM pdfs WHERE id=?",(d["id"],)).fetchone()
                if not row:raise ValueError("PDF não encontrado. Emissões anteriores à V3 não possuem cópia salva.")
                return row[0]
            if rota=="backup":
                return self.backup_bytes()
            if rota=="restore":
                return self.restore(base64.b64decode(d["backup"],validate=True))
            if rota=="export":
                notas=st["notas"];dados=destino_carga(st["config"])
                sheets={"Romaneio":[["NF","Chave","Cliente","Município","Bairro","Volumes","Valor","Carregamento","Motorista","Placa","Situação"]],
                        "Alocacoes":[["NF","Chave","Cliente","Carregamento","Motorista","Placa","Data"]],
                        "Historico":[["Data","Evento","NF","Chave","Carga anterior","Motorista anterior","Placa anterior","Carga atual","Motorista atual","Placa atual","Motivo"]],
                        "Emissoes":[["ID","Data","Carregamento","Motorista","Placa","Notas"]]}
                for n in notas.values():
                    loc=n.get("localizacao") or {};a=st["alocacoes"].get(n["chave"])
                    sheets["Romaneio"].append([n["nf"],n["chave"],n.get("empresa"),loc.get("municipio"),loc.get("bairro"),n.get("volumes"),Decimal(n["valor"]) if n.get("valor") is not None else None,dados["carregamento"],dados["motorista"],dados["placa"],"Alocada: "+a["carregamento"] if a else "Pendente"])
                for a in st["alocacoes"].values():sheets["Alocacoes"].append([a.get(k) for k in ("nf","chave","cliente","carregamento","motorista","placa","data")])
                for h in st["historico"]:
                    an=h.get("anterior") or {};at=h.get("atual") or {};sheets["Historico"].append([h.get(k) for k in ("data","acao","nf","chave")]+[an.get(k) for k in ("carregamento","motorista","placa")]+[at.get(k) for k in ("carregamento","motorista","placa")]+[h.get("motivo")])
                for e in st["emissoes"].values():sheets["Emissoes"].append([e.get(k) for k in ("id","data","carregamento","motorista","placa","quantidade")])
                return xlsx_relatorio(sheets)
            if rota=="pdf":
                # Verifica exatamente as notas que o gerador receberá, antes de
                # emitir PDF, alterar vínculos ou gravar qualquer emissão.
                notas=st["notas"]
                chaves=list(dict.fromkeys(d["chaves"])) if "chaves" in d else list(notas)
                if any(k not in notas for k in chaves):
                    raise ValueError("A seleção mudou. Atualize a lista antes de gerar o PDF.")
                esperado=st["rascunhos"][st["ativo"]].get("esperado",0)
                if esperado and chaves and len(chaves)!=esperado:
                    confirmacao=d.get("confirmacao_meta")
                    if not isinstance(confirmacao,dict) or confirmacao.get("esperado")!=esperado or confirmacao.get("chaves")!=sorted(chaves):
                        raise ValueError(f"Meta: {esperado} NF(s). Selecionadas: {len(chaves)}. Confira a seleção antes de emitir.")
            if rota=="config" and "som" in d:st["config"]["som"]=bool(d["som"])
            if rota=="import" and d.get("adicionar"):
                # Indexa todos os XMLs, mas não reserva automaticamente NF pendente de outro rascunho.
                res=super().act(rota,dict(d,adicionar=False))
                lista=ler_xml_bytes(base64.b64decode(d["xml"],validate=True));incluidas=[];bloqueadas=[]
                for n in lista:
                    k=n["chave"]
                    if self.reserva(k) and k not in st["notas"]:bloqueadas.append(n["nf"]);continue
                    if k not in st["notas"]:st["notas"][k]=dict(st["base"][k]);incluidas.append(k)
                self.save();return {"mensagem":f"{len(incluidas)} NF(s) adicionada(s); {len(bloqueadas)} reservada(s) em outro rascunho.","incluidas":incluidas,"bloqueadas":bloqueadas}
            return super().act(rota,d)

def trava_instancia(pasta):
    path=Path(pasta);path.mkdir(parents=True,exist_ok=True)
    handle=open(path/"v3.lock","a+b")
    try:
        if os.name=="nt":
            import msvcrt
            handle.seek(0);handle.write(b"0");handle.flush();handle.seek(0)
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        handle.close();raise SystemExit("O RomaneioFlow V3 já está aberto nesta pasta de dados.")
    return handle

HTML = r"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RomaneioFlow</title>
<style>
:root{--accent:#176b61;--ink:#142823;--muted:#60736b;--bg:#f4f7f5;--line:#e2e9e5;--white:#fff;--side:#132d28;--radius:13px}*{box-sizing:border-box}body{margin:0;font:14px/1.45 'Segoe UI',system-ui,sans-serif;color:var(--ink);background:var(--bg)}button,input,textarea,select{font:inherit}button{cursor:pointer}button:disabled{opacity:.45;cursor:not-allowed}button,input,textarea{border-radius:8px}button:focus-visible,input:focus-visible,textarea:focus-visible{outline:3px solid #8ac3b5;outline-offset:2px}
.shell{display:grid;grid-template-columns:236px minmax(0,1fr);min-height:100vh}aside{position:sticky;top:0;height:100vh;background:var(--side);color:#e4f1ea;padding:26px 17px;display:flex;flex-direction:column}.brand{display:flex;align-items:center;gap:10px;font-size:20px;font-weight:800;letter-spacing:-.7px;padding:0 5px 26px}.mark{width:34px;height:34px;background:#d6f3a1;color:#173d32;border-radius:9px;display:grid;place-items:center;font-size:19px;font-weight:800}.nav{display:grid;gap:7px}.nav button{border:0;text-align:left;background:transparent;color:#c8ddd4;padding:11px 12px;display:flex;gap:9px;align-items:center}.nav button.active{background:#294b43;color:white;font-weight:650}.sidefoot{margin-top:auto;border-top:1px solid #39534c;padding-top:16px;color:#adc3b9;font-size:12px}.sidefoot strong{color:white}.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#a5da70;margin-right:7px}.main{min-width:0}.top{background:white;border-bottom:1px solid var(--line);height:66px;padding:0 28px;display:flex;align-items:center;justify-content:space-between;gap:15px}.top .path{font-weight:650}.topright{display:flex;align-items:center;gap:12px;color:var(--muted);font-size:12px}.topright img{max-width:105px;max-height:36px;object-fit:contain}.content{padding:26px 28px 38px;max-width:1600px;margin:auto}.heading{display:flex;justify-content:space-between;gap:15px;align-items:center;margin-bottom:20px}.heading h1{font-size:27px;letter-spacing:-.9px;margin:0 0 4px}.heading p{margin:0;color:var(--muted)}.btn{border:1px solid var(--line);background:white;color:var(--ink);font-weight:650;padding:9px 13px;white-space:nowrap}.btn:hover{background:#f1f5f3}.primary{background:var(--accent);border-color:var(--accent);color:white}.primary:hover{filter:brightness(.93);background:var(--accent)}.danger{color:#a73c39}.small{font-size:12px;padding:6px 9px}.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-bottom:16px}.stat,.card{background:white;border:1px solid var(--line);border-radius:var(--radius)}.stat{padding:16px 17px}.stat label{font-size:12px;color:var(--muted);font-weight:600}.stat b{display:block;font-size:26px;letter-spacing:-.9px;font-variant-numeric:tabular-nums;margin-top:5px}.stat small{color:var(--muted)}.card{padding:18px;margin-bottom:16px;box-shadow:0 1px 3px #183a2510}.card h2{font-size:16px;margin:0 0 14px}.fields{display:grid;grid-template-columns:2fr 1fr 1fr;gap:12px}.field label{font-size:12px;font-weight:650;display:block;margin:0 0 6px;color:#486056}.field input,.field textarea,.search{width:100%;padding:10px 11px;border:1px solid #d6e0da;background:white;color:var(--ink);min-width:0}.scan{border-left:4px solid var(--accent)}.scanrow{display:flex;gap:9px}.scanrow input{flex:1;min-width:0;padding:13px;border:1px solid #a5bdb3;font:16px Consolas,monospace}.sub{color:var(--muted);font-size:12px;margin:9px 0 0}.toolrow{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px}.toolrow .search{max-width:280px}.grow{flex:1}.scroll{overflow:auto;max-height:470px}.table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:13px}.table th{position:sticky;top:0;background:#f3f6f4;font-size:11px;text-transform:uppercase;letter-spacing:.4px;color:#597269;text-align:left;padding:11px 10px;border-bottom:1px solid var(--line)}.table td{padding:11px 10px;border-bottom:1px solid #edf1ee;vertical-align:middle}.table tr:hover td{background:#fafcfb}.table td:first-child,.table th:first-child{width:37px}.num{font-family:Consolas,monospace;font-weight:650}.truncate{max-width:245px;overflow:hidden;text-overflow:ellipsis}.keytext{font:11px Consolas,monospace;color:var(--muted)}.tag{display:inline-flex;padding:4px 8px;gap:4px;border-radius:20px;font-size:11px;font-weight:650;background:#eaf1ee;color:#526a60}.tag.ok{background:#dcf2e6;color:#236844}.tag.wait{background:#e8f0ff;color:#28538c}.tag.warn{background:#fff1d8;color:#875b13}.tag.err{background:#fbe5e5;color:#a23a3a}.empty{text-align:center;padding:45px 20px;color:var(--muted)}.empty strong{display:block;color:var(--ink);font-size:16px;margin-bottom:5px}.notice{margin-top:12px;color:var(--muted);font-size:12px}.notice.err{color:#a23a3a}.notice.ok{color:#236844}.split{display:grid;grid-template-columns:1fr 1fr;gap:16px}.uploadbox{padding:28px;border:2px dashed #c4d6cd;border-radius:12px;text-align:center;background:#f8fbf9}.uploadbox.drag{border-color:var(--accent);background:#e6f3ed}.uploadbox p{margin:6px;color:var(--muted)}.logo{min-height:124px;display:grid;place-items:center;border:1px dashed #bacac1;border-radius:9px;background:#f9fbf9;margin-bottom:10px}.logo img{max-width:95%;max-height:100px;object-fit:contain}.logo span{color:var(--muted);font-size:12px}.logoactions{display:flex;gap:7px}.settingrow{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.settingrow input[type=color]{width:58px;height:38px;border:1px solid var(--line);background:white}.settingrow label{font-weight:650}dialog{border:1px solid var(--line);border-radius:15px;padding:23px;width:min(540px,calc(100% - 30px));box-shadow:0 20px 80px #173f3644}dialog::backdrop{background:#10282180}dialog h2{margin:0 0 16px}dialog{max-height:90vh;overflow:auto}dialog .field{margin-bottom:12px}.modalfoot{display:flex;justify-content:flex-end;gap:8px;margin-top:18px}textarea{resize:vertical;min-height:118px}.toast{position:fixed;bottom:22px;right:22px;max-width:min(460px,90vw);background:#193b32;color:white;padding:13px 17px;border-radius:10px;box-shadow:0 10px 25px #0002;z-index:5}.toast.error{background:#9a3737}.hidden,[hidden]{display:none!important}.check{accent-color:var(--accent);width:15px;height:15px}.keylink{border:0;background:none;padding:0;color:var(--accent);font-weight:650;text-align:left}.muted{color:var(--muted)}.tabhead{display:flex;align-items:center;gap:8px}.right{display:flex;gap:8px;align-items:center}
@media(max-width:900px){.shell{grid-template-columns:1fr}aside{height:auto;position:static;padding:12px 16px;flex-direction:row;align-items:center;gap:10px}.brand{padding:0;font-size:17px}.nav{display:flex;flex-wrap:wrap}.nav button{padding:7px;font-size:12px}.sidefoot{display:none}.content{padding:16px}.top{height:52px;padding:0 16px}.stats{grid-template-columns:repeat(2,1fr)}.heading{align-items:start;flex-direction:column}.fields,.split{grid-template-columns:1fr}.scanrow{flex-wrap:wrap}.scanrow input{flex-basis:100%}.toolrow{align-items:stretch}.toolrow .search{max-width:100%}}
.detailDialog{width:min(1000px,calc(100% - 30px));max-height:89vh;overflow:auto}.detailtop{display:flex;align-items:center;justify-content:space-between;gap:10px}.detailgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:12px 0}.detailsection{border:1px solid var(--line);border-radius:9px;padding:12px;min-width:0}.detailsection h3{margin:0 0 8px;font-size:14px}.detailsection p{margin:4px 0;overflow-wrap:anywhere}.detailsection dt{color:var(--muted);font-size:11px}.detailsection dd{margin:0 0 8px;overflow-wrap:anywhere}.detailsection summary{cursor:pointer;font-weight:650}.detailsection table{width:100%;border-collapse:collapse;font-size:12px}.detailsection td{padding:6px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.detailsection td:first-child{width:42%;color:var(--muted)}.detailsection .table td:first-child{width:auto}.detailDialog .keytext{overflow-wrap:anywhere;white-space:normal}.location{min-width:180px}.location .subline{font-size:11px;color:var(--muted)}@media(max-width:700px){.detailgrid{grid-template-columns:1fr}}/* Workspace simplificado: uma tela principal, controles avançados em abas. */
.shell{display:block}.shell aside{position:static;height:auto;padding:13px 24px;display:flex;flex-direction:row;align-items:center;justify-content:space-between;gap:20px}.brand{padding:0;white-space:nowrap}.nav{display:flex;flex-wrap:wrap;gap:4px}.nav button{padding:8px 11px}.sidefoot{display:none}.top{height:39px;padding:0 26px}.topright img{max-height:28px}.content{padding:17px 26px;max-width:1550px}.heading{margin-bottom:12px}.heading h1{font-size:24px}.card{margin-bottom:12px;padding:14px}.card h2{margin-bottom:10px}.scanrow input{font-size:15px;padding:9px 11px}.summaryline{display:flex;gap:15px;flex-wrap:wrap;align-items:center;color:var(--muted);font-size:12px;margin:8px 0}.summaryline b{color:var(--ink);font-size:14px}.workspace-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:8px 0}.workspace-actions .primary{margin-left:auto}.simple-table .table td{padding:9px 10px}.simple-table .table td:nth-child(3){white-space:normal;min-width:155px;max-width:310px}.simple-table .table tr.row-selected td{background:#e9f4ee}.simple-table .table tr.row-allocated td{color:#426950}.simple-table .table tr.row-allocated.row-selected td{background:#e8f2e9}.simple-table .scroll{max-height:calc(100vh - 365px);min-height:170px}.note-status{font-size:11px;line-height:1.3}.minor{margin:6px 0 0}.minor summary{font-size:12px;color:var(--muted);cursor:pointer}.minor[open] .workspace-actions{margin-top:8px}.fixedkeys{font-family:Consolas,monospace;overflow-wrap:anywhere}.simple-table .table td:last-child{width:1%;white-space:nowrap}.simple-table .table th:last-child{width:1%}@media(max-width:900px){.shell aside{padding:12px;flex-wrap:wrap;gap:6px}.content{padding:12px}.nav button{font-size:12px;padding:6px}.workspace-actions .primary{margin-left:0}.simple-table .scroll{max-height:500px}.top{padding:0 12px}}</style></head><body>
<div class="shell"><aside><div class="brand"><span class="mark">↗</span>RomaneioFlow</div><nav class="nav"><button data-page="rom" class="active">▤ &nbsp; Romaneio</button><button data-page="base">▧ &nbsp; Base de XMLs</button><button data-page="history">↔ &nbsp; Carregamentos</button><button data-page="config">⚙ &nbsp; Personalização</button></nav><div class="sidefoot"><div><span class="dot"></span><strong>Servidor local</strong></div><div style="margin-top:7px">V3 · Dados armazenados neste computador.</div></div></aside>
<main class="main"><header class="top"><div class="path" id="breadcrumb">Operação / Romaneio</div><div class="topright"><img id="brand-logo" hidden alt="Logo principal"><span id="brandname"></span><span class="tag ok">● Local</span></div></header>
<div class="content">
<section id="rom"><div class="heading"><div><h1>Romaneio de entrega</h1><p>Informe os dados, importe ou bipe as notas e gere as selecionadas.</p></div></div><div class="card"><div class="toolrow"><label for="draftSelect"><b>Carregamento atual</b></label><select id="draftSelect" class="btn" style="max-width:100%;flex:1"></select><button class="btn" id="newDraft">+ Novo</button><button class="btn small" id="expected">Meta de NFs</button></div><p class="notice" id="draftProgress"></p></div>
<div class="card"><h2>1. Dados do carregamento</h2><div class="fields"><div class="field"><label for="motorista">Motorista</label><input id="motorista" list="drivers" placeholder="Nome do motorista" autocomplete="off"><datalist id="drivers"></datalist></div><div class="field"><label for="placa">Placa</label><input id="placa" placeholder="ABC1D23" autocomplete="off"></div><div class="field"><label for="carregamento">Carregamento</label><input id="carregamento" placeholder="Nº da carga" autocomplete="off"></div></div></div>
<div class="card"><h2>2. Notas fiscais</h2><div class="workspace-actions"><input id="directFiles" type="file" multiple accept=".xml,.pdf,text/xml,application/xml,application/pdf" hidden><button class="btn primary" style="margin-left:0" id="directImport">Importar notas (PDF / XML)</button><button class="btn" id="batch">Colar chaves</button><button class="btn" id="gotoBase">Consultar base</button></div><form id="scanform" class="scanrow"><input id="scan" autocomplete="off" spellcheck="false" placeholder="Bipe ou digite a chave de acesso e pressione Enter" aria-label="Chave de acesso"><button class="btn">Adicionar NF</button></form><p id="scanmsg" class="notice" role="status"></p><span class="sub" id="scaninfo">Consulta online desativada.</span></div>
<div class="card simple-table"><div class="toolrow"><h2 style="margin:0">3. Selecionar notas</h2><span class="grow"></span><input class="search" id="searchN" placeholder="Pesquisar NF, cliente ou cidade" aria-label="Pesquisar notas"><select class="btn" id="groupBy" aria-label="Agrupar notas"><option value="">Sem agrupamento</option><option value="cidade">Por cidade</option><option value="cliente">Por cliente</option></select><select class="btn" id="filter"><option value="all">Todas</option><option value="unassigned">Não geradas</option><option value="assigned">Já alocadas</option><option value="erro">Com erro</option></select></div>
<div class="summaryline"><span><b id="statN">0</b> na lista</span><span><b id="statC">0</b> alocadas</span><span><b id="statP">0</b> não geradas</span><span><b id="statV">R$ 0,00</b> valor conhecido</span><span><b id="statVolumes">0</b> volumes conhecidos</span><span><b id="selectedN">0 selecionadas</b></span></div><div id="ntable"></div>
<div class="workspace-actions"><button class="btn" id="selectPending">Selecionar pendentes</button><button class="btn" id="deselectAll">Desmarcar</button><button class="btn danger" id="removeN">Remover selecionadas</button><button class="btn danger" id="clear">Limpar lista</button><button class="btn primary" id="pdfSel">Gerar selecionadas (PDF)</button><button id="pdfAll" hidden>Gerar todas</button></div><details class="minor"><summary>Mais opções</summary><div class="workspace-actions"><button class="btn small" id="retry">Reconsultar selecionadas</button><button class="btn small" id="gotoHistory">Histórico de alocações</button><button class="btn small" id="gotoConfig">Configurar logos</button></div></details>
</div></section>
<section id="base" hidden><div class="heading"><div><h1>Base de XMLs</h1><p>Importe notas ou limpe registros incorretos. A consulta online também alimenta a base.</p></div></div><div class="card"><div class="uploadbox" id="drop"><h2 style="margin:0">Importar XMLs</h2><p>Arraste arquivos aqui ou selecione vários XMLs de uma vez.</p><input id="files" type="file" multiple accept=".xml,text/xml,application/xml" hidden><button class="btn primary" id="pick">Selecionar XMLs</button><p><label><input type="checkbox" id="replaceXML" class="check"> Substituir dados de chaves já importadas</label></p></div><p class="notice" id="importmsg" role="status"></p></div><div class="card"><div class="toolrow"><h2 style="margin:0">Registros disponíveis <span class="muted" id="baseCount"></span></h2><span class="grow"></span><input class="search" id="searchB" placeholder="Buscar NF, cidade, CEP ou arquivo"></div><div class="toolrow"><button class="btn small" id="addB">Adicionar ao romaneio</button><button class="btn small danger" id="removeB">Excluir selecionados da base</button><span class="grow"></span><span class="muted" id="selectedB">0 selecionadas</span></div><div id="btable"></div><p class="notice">Excluir da base apaga o registro importado no RomaneioFlow, não o arquivo XML original do seu computador nem as notas já adicionadas ao romaneio.</p></div></section>
<section id="history" hidden><div class="heading"><div><h1>Carregamentos e histórico</h1><p>Retome rascunhos, consulte PDFs emitidos e controle alocações.</p></div><button class="btn" id="reloadHistory">Atualizar</button></div>
<div class="card"><div class="toolrow"><h2 style="margin:0">Carregamentos salvos</h2><span class="grow"></span><button class="btn" id="newDraftH">+ Novo</button></div><div id="draftTable"></div></div><div class="card"><div class="toolrow"><h2 style="margin:0">PDFs emitidos</h2><span class="grow"></span><input id="searchE" class="search" placeholder="NF, chave, carga ou motorista"><button id="exportX" class="btn">Exportar Excel</button></div><div id="emissionTable"></div><p class="notice">Disponível para documentos gerados na V3. O download recupera o PDF original, sem alterar alocações.</p></div><div class="card"><div class="toolrow"><h2 style="margin:0">Alocações ativas <span class="muted" id="historyCount"></span></h2><span class="grow"></span><input class="search" id="searchH" placeholder="NF, chave, motorista, placa ou carga"></div><div id="activeTable"></div><p class="notice">Uma NF só pode possuir um vínculo ativo. Para uma realocação, confirme a mudança ao gerar um novo romaneio; para desfazer, use Liberar NF.</p></div>
<div class="card"><div class="toolrow"><h2 style="margin:0">Histórico de movimentações</h2><span class="grow"></span><select id="histFilter" class="btn"><option value="">Todos os eventos</option><option>Alocada</option><option>Realocada</option><option>Liberada</option><option>Reimpressão</option></select></div><div id="eventTable"></div><p class="notice">O histórico registra a geração do documento. PDFs anteriormente baixados não são alterados por uma correção.</p></div></section>
<section id="config" hidden><div class="heading"><div><h1>Personalização</h1><p>Defina a identidade visual e as preferências do seu romaneio.</p></div><button class="btn primary" id="savecfg">Salvar alterações</button></div><div class="card"><h2>Identidade da empresa</h2><div class="fields"><div class="field"><label for="empresa">Nome da empresa</label><input id="empresa" placeholder="Nome usado no cabeçalho"></div><div class="field"><label for="cor">Cor de destaque</label><div class="settingrow"><input type="color" id="cor" value="#176b61"></div></div></div><p class="notice">A cor personaliza a aplicação; o PDF mantém o comprovante em preto e branco para facilitar a impressão.</p></div><div class="split"><div class="card"><h2>Logo principal</h2><div class="logo" id="logo1prev"><span>Nenhuma imagem selecionada</span></div><div class="logoactions"><input type="file" id="logo1file" accept="image/png,image/jpeg,image/webp" hidden><button class="btn" data-picklogo="logo1">Escolher imagem</button><button class="btn danger" data-removelogo="logo1">Remover</button></div><p class="notice">Exibida no cabeçalho do PDF e na aplicação.</p></div><div class="card"><h2>Logo secundária</h2><div class="logo" id="logo2prev"><span>Nenhuma imagem selecionada</span></div><div class="logoactions"><input type="file" id="logo2file" accept="image/png,image/jpeg,image/webp" hidden><button class="btn" data-picklogo="logo2">Escolher imagem</button><button class="btn danger" data-removelogo="logo2">Remover</button></div><p class="notice">Exibida em cada comprovante individual.</p></div></div><div class="card"><h2>Consulta de NF-e</h2><label><input type="checkbox" class="check" id="online"> Consultar automaticamente pelo Consulta DANFE</label><p class="notice">Quando ativada, apenas a chave é enviada ao serviço externo. Use chaves autorizadas. A base local tem prioridade. O serviço pode ter limites e indisponibilidade.</p><label><input type="checkbox" class="check" id="som"> Som de confirmação e alerta ao bipar</label></div><div class="card"><h2>Motoristas e placas</h2><div class="fields"><div class="field"><label>Motorista</label><input id="driverName"></div><div class="field"><label>Última placa</label><input id="driverPlate"></div></div><div class="workspace-actions"><button class="btn primary" id="saveDriver">Salvar motorista</button></div><div id="driverTable"></div></div><div class="card"><h2>Backup e recuperação</h2><p class="notice">O backup inclui carregamentos, notas, configurações, logos e PDFs arquivados. Guarde uma cópia em local seguro. Uma cópia diária é criada na abertura do programa.</p><div class="workspace-actions"><button class="btn primary" id="backup">Baixar backup</button><button class="btn danger" id="restore">Restaurar backup</button><input id="restoreFile" type="file" accept=".sqlite3,.db" hidden></div></div></section>
</div></main></div>
<dialog id="editDialog"><form id="editForm"><h2>Editar NF <span id="editNumber"></span></h2><div class="field"><label>Razão social / cliente</label><input id="eempresa"></div><div class="field"><label>Valor total (R$)</label><input id="evalor" placeholder="1.234,56"></div><details class="detailsection"><summary>Dados complementares</summary><div class="field"><label>CNPJ/CPF destinatário</label><input id="ecnpj"></div><div class="field"><label>Código do cliente</label><input id="ecod_cli"></div><div class="field"><label>Pedido</label><input id="epedido"></div></details><details class="detailsection"><summary>Corrigir localização operacional</summary><div class="field"><label>Logradouro</label><input id="elogradouro"></div><div class="field"><label>Número</label><input id="enumero"></div><div class="field"><label>Complemento</label><input id="ecomplemento"></div><div class="field"><label>Bairro</label><input id="ebairro"></div><div class="field"><label>Município</label><input id="emunicipio"></div><div class="field"><label>UF</label><input id="euf" maxlength="2"></div><div class="field"><label>CEP</label><input id="ecep"></div></details><div class="modalfoot"><button type="button" class="btn" data-close="editDialog">Cancelar</button><button class="btn primary">Salvar dados</button></div></form></dialog>
<dialog id="batchDialog"><form id="batchForm"><h2>Adicionar chaves em lote</h2><div class="field"><label for="batchText">Uma chave por linha</label><textarea id="batchText" placeholder="Cole a coluna de chaves de acesso"></textarea></div><p class="notice">Chaves inválidas ou duplicadas serão ignoradas e informadas.</p><div class="modalfoot"><button type="button" class="btn" data-close="batchDialog">Cancelar</button><button class="btn primary">Adicionar lista</button></div></form></dialog>
<dialog id="detailDialog" class="detailDialog"><div class="detailtop"><h2 id="detailTitle">Detalhes da NF</h2><button class="btn" data-close="detailDialog">Fechar</button></div><div id="detailBody"></div></dialog>
<dialog id="conflictDialog" class="detailDialog"><div class="detailtop"><h2 style="color:#a73c39">⚠ NF já alocada</h2></div><p id="conflictIntro">Confira a alocação anterior antes de continuar.</p><div id="conflictBody"></div><p class="notice">O vínculo anterior permanece ativo até a geração do novo PDF. Ao confirmar a emissão do novo romaneio, a NF ficará vinculada apenas ao novo destino e o histórico será preservado.</p><div class="modalfoot"><button class="btn" id="cancelConflict">Cancelar</button><button class="btn primary" id="acceptConflict">Confirmar realocação</button></div></dialog>
<div id="toast" class="toast" role="status" hidden></div>
<script>
const TOKEN="__TOKEN__", $=id=>document.getElementById(id), keys=o=>Object.keys(o||{}), values=o=>Object.values(o||{}), esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let state={notas:{},base:{},config:{},alocacoes:{}},hist={alocacoes:{},historico:[]},page="rom", selN=new Set(),selB=new Set(),editing="",busy=false,toastTimer,renderSig="",pendingCfg=Promise.resolve();
const fmt=v=>v==null||v===""?"—":Number(v).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const complete=n=>!!(n.empresa&&n.cnpj&&n.valor!==null&&n.valor!==undefined&&n.consulta!=="fila");
function toast(s,error=false){$("toast").textContent=s;$("toast").className="toast"+(error?" error":"");$("toast").hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").hidden=true,4500)}
async function api(path,data){if(data!==undefined&&state.ativo&&!data.rascunho)data={...data,rascunho:state.ativo};const r=await fetch("/api/"+path,{method:data===undefined?"GET":"POST",headers:{"X-Flow-Token":TOKEN,"Content-Type":"application/json"},body:data===undefined?undefined:JSON.stringify(data)}); if(!r.ok){let er=await r.json();let err=Error(er.erro||"Falha na operação.");err.status=r.status;err.payload=er;throw err}if(["pdf","pdf-history","backup","export"].includes(path))return r.blob();return r.json()}
async function action(path,data,quiet=false){try{let r=await api(path,data);if(!quiet)toast(r.mensagem||"Concluído.");await refresh(true);return r}catch(e){toast(e.message,true);return null}}
function switchPage(p){page=p;["rom","base","history","config"].forEach(k=>$(k).hidden=k!==p);document.querySelectorAll("[data-page]").forEach(b=>b.classList.toggle("active",b.dataset.page===p));$("breadcrumb").textContent="Operação / "+({rom:"Romaneio",base:"Base de XMLs",history:"Carregamentos",config:"Personalização"}[p]);if(p==="rom")$("scan").focus();if(p==="history")loadHistory()}
document.querySelectorAll("[data-page]").forEach(b=>b.onclick=()=>switchPage(b.dataset.page));
function status(n){if(n.consulta==="fila")return ["Consultando","wait"];if(n.consulta==="erro")return ["Falha na consulta","err"];if(!complete(n))return ["Dados pendentes","warn"];return [n.fonte||"Completa","ok"]}
function filtered(which){let arr=values(which==="N"?state.notas:state.base), term=$(which==="N"?"searchN":"searchB").value.toLowerCase().trim();if(term)arr=arr.filter(n=>[n.nf,n.chave,n.empresa,n.cnpj,n.arquivo,n.emitente,...Object.values(n.localizacao||{}),state.alocacoes?.[n.chave]?.carregamento,state.alocacoes?.[n.chave]?.motorista,state.alocacoes?.[n.chave]?.placa].some(v=>String(v||"").toLowerCase().includes(term)));if(which==="N"){let f=$("filter").value;if(f==="unassigned")arr=arr.filter(n=>!state.alocacoes?.[n.chave]);if(f==="assigned")arr=arr.filter(n=>state.alocacoes?.[n.chave]);if(f==="erro")arr=arr.filter(n=>n.consulta==="erro");if($("groupBy").value)arr.sort((a,b)=>groupKey(a).localeCompare(groupKey(b),"pt-BR"))}return arr}
function renderMain(){let arr=filtered("N"),container=$("ntable"),scroll=container.querySelector(".scroll"),sx=scroll?.scrollLeft||0,sy=scroll?.scrollTop||0;
 let html='<div class="scroll"><table class="table"><thead><tr><th><input type="checkbox" aria-label="Selecionar visíveis" class="check" data-all="N" '+(arr.length&&arr.every(n=>selN.has(n.chave))?"checked":"")+'></th><th>NF</th><th>Cliente</th><th>Cidade / bairro</th><th>Volumes</th><th>Valor</th><th>Situação / carregamento</th><th></th></tr></thead><tbody>';
 let last=null;for(let n of arr){let g=groupKey(n);if($("groupBy").value&&g!==last){last=g;html+='<tr><td colspan="8" style="background:var(--surface,#f2f5f4);font-weight:600">'+esc(g)+' · '+arr.filter(x=>groupKey(x)===g).length+' NF(s)</td></tr>'}let a=state.alocacoes?.[n.chave],selected=selN.has(n.chave), k=esc(n.chave), st=n.consulta==="fila"?"Consultando":n.consulta==="erro"?"Falha na consulta":a?"Alocada":complete(n)?"Pendente":"Dados pendentes", cls=n.consulta==="fila"?"wait":n.consulta==="erro"?"err":a?"ok":complete(n)?"warn":"warn";
 html+='<tr class="'+(a?"row-allocated ":"")+(selected?"row-selected":"")+'" data-rowkey="'+k+'"><td><input type="checkbox" class="check" aria-label="Selecionar NF '+esc(n.nf)+'" data-select="N" data-key="'+k+'" '+(selected?"checked":"")+'></td><td><b class="num">'+esc(n.nf)+'</b></td><td title="'+esc(n.empresa)+'">'+esc(n.empresa||"Não informado")+'</td><td>'+esc(n.localizacao?.municipio||"—")+'<div class="muted note-status">'+esc(n.localizacao?.bairro||"")+'</div></td><td>'+esc(n.volumes==null?"—":n.volumes+(n.volumes_parcial?"*":""))+'</td><td>'+esc(fmt(n.valor))+'</td><td><span class="tag '+cls+'" title="'+esc(n.erro||st)+'">'+esc(st)+'</span>'+(a?'<div class="note-status">'+esc(a.carregamento+" · "+a.motorista+" · "+a.placa)+'</div>':'')+'</td><td><button class="btn small" data-detail="'+k+'" data-source="N">Detalhes</button></td></tr>'}
 html+='</tbody></table></div>';if(!arr.length)html+='<div class="empty"><strong>Nenhuma nota encontrada</strong>Importe XMLs, bipe uma chave ou altere a pesquisa.</div>';container.innerHTML=html;let ns=container.querySelector(".scroll");if(ns){ns.scrollLeft=sx;ns.scrollTop=sy}$("selectedN").textContent=selN.size+" selecionadas";$("pdfSel").disabled=!selN.size;renderDraftProgress();
}
function renderTable(which){if(which==="N") return renderMain();let arr=filtered(which),base=which==="B",set=base?selB:selN,id=base?"btable":"ntable",container=$(id),scroll=container.querySelector(".scroll"),sx=scroll?.scrollLeft||0,sy=scroll?.scrollTop||0;let html='<div class="scroll"><table class="table"><thead><tr><th><input type="checkbox" aria-label="Selecionar visíveis" class="check" data-all="'+which+'" '+(arr.length&&arr.every(n=>set.has(n.chave))?"checked":"")+'></th><th>NF / Série</th><th>'+(base?"Origem / arquivo":"Situação")+'</th><th>Cliente</th><th>Localização de entrega</th><th>Volumes</th><th>Valor</th><th>Chave de acesso</th><th>Ações</th></tr></thead><tbody>';
for(let n of arr){let [st,cls]=status(n),k=esc(n.chave);html+='<tr><td><input type="checkbox" class="check" aria-label="Selecionar NF '+esc(n.nf)+'" data-select="'+which+'" data-key="'+k+'" '+(set.has(n.chave)?"checked":"")+'></td><td><span class="num">'+esc(n.nf)+'</span><div class="muted" style="font-size:11px">Série '+esc(n.serie)+'</div></td><td>'+(base?'<div class="truncate" title="'+esc(n.arquivo)+'">'+esc(n.arquivo||n.fonte)+'</div>':'<span class="tag '+cls+'" title="'+esc(n.erro||st)+'">'+esc(st)+'</span>')+(state.alocacoes?.[n.chave]?'<div class="subline muted" title="'+esc(state.alocacoes[n.chave].motorista+" / "+state.alocacoes[n.chave].placa)+'">Vínculo ativo: '+esc(state.alocacoes[n.chave].carregamento)+'</div>':'')+'</td><td><div class="truncate" title="'+esc(n.empresa)+'">'+esc(n.empresa||"Não informado")+'</div></td><td class="location"><div class="truncate" title="'+esc([n.localizacao?.logradouro,n.localizacao?.numero,n.localizacao?.bairro,n.localizacao?.municipio,n.localizacao?.uf,n.localizacao?.cep].filter(Boolean).join(", "))+'">'+esc([n.localizacao?.municipio,n.localizacao?.uf].filter(Boolean).join(" / ")||"Não informado")+'</div><div class="subline">'+esc([n.localizacao?.bairro,n.localizacao?.cep].filter(Boolean).join(" · ")||"—")+'</div></td><td>'+esc(n.volumes==null?"—":n.volumes+(n.volumes_parcial?" (parcial)":""))+'</td><td>'+esc(fmt(n.valor))+'</td><td class="keytext" title="'+k+'">'+esc(n.chave.slice(0,10)+"…"+n.chave.slice(-8))+'</td><td><button class="btn small" data-detail="'+k+'" data-source="'+which+'">Detalhes</button> <button class="btn small" data-copy="'+k+'">Copiar</button> '+(base?'<button class="btn small danger" data-delbase="'+k+'">Excluir</button>':'<button class="btn small" data-edit="'+k+'">Editar</button> <button class="btn small danger" data-del="'+k+'">Remover</button>')+'</td></tr>'}
html+="</tbody></table></div>";if(!arr.length)html+='<div class="empty"><strong>'+(base?"Nenhum registro encontrado":"Nenhuma NF encontrada")+'</strong>'+(base?"Importe XMLs ou consulte uma chave.":"Bipe uma chave para iniciar ou altere os filtros.")+'</div>';container.innerHTML=html;let ns=container.querySelector(".scroll");if(ns){ns.scrollLeft=sx;ns.scrollTop=sy}$(base?"selectedB":"selectedN").textContent=set.size+" selecionadas"}
function render(){let ns=values(state.notas),bs=values(state.base);selN=new Set([...selN].filter(k=>state.notas[k]));selB=new Set([...selB].filter(k=>state.base[k]));$("statN").textContent=ns.length;$("statC").textContent=ns.filter(n=>state.alocacoes?.[n.chave]).length;$("statP").textContent=ns.filter(n=>!state.alocacoes?.[n.chave]).length;$("statV").textContent=fmt(ns.reduce((s,n)=>s+(n.valor==null?0:Number(n.valor)),0));$("baseCount").textContent="("+bs.length+")";renderTable("N");renderTable("B");renderV3();$("scaninfo").textContent=(state.config.online?"Consulta online ativa":"Consulta online desativada")+" · leitura por Enter · duplicidades bloqueadas."}
function cfgVisual(){let c=state.config;$("brandname").textContent=c.empresa||"";document.documentElement.style.setProperty("--accent",c.cor||"#176b61");$("brand-logo").hidden=!c.logo1;if(c.logo1)$("brand-logo").src=c.logo1;for(let k of ["logo1","logo2"]){let el=$(k+"prev");el.replaceChildren();if(c[k]){let img=document.createElement("img");img.src=c[k];img.alt=k;el.append(img)}else{let span=document.createElement("span");span.textContent="Nenhuma imagem selecionada";el.append(span)}}}
async function refresh(force=false){if(busy&&!force)return;try{let next=await api("state");let sig=JSON.stringify(next);let changed=state.ativo&&state.ativo!==next.ativo;state=next;if(changed){selN.clear();for(let k of keys(autorizacoesRascunho))delete autorizacoesRascunho[k];syncFields();}if(force||sig!==renderSig){renderSig=sig;render();cfgVisual()}}catch(e){$("scanmsg").textContent="Servidor local indisponível. Mantenha o programa aberto.";}}
async function init(){try{state=await api("state");for(let k of ["motorista","placa","carregamento","empresa","cor"])$(k).value=state.config[k]||"";$("online").checked=!!state.config.online;$("som").checked=state.config.som!==false;render();cfgVisual();$("scan").focus();setInterval(()=>refresh(),1000)}catch(e){toast(e.message,true)}}
function cargaLabel(v){return v?["Carga "+(v.carregamento||"—"),v.motorista||"—",v.placa||"—"].join(" | "):"—"}
function confirmarConflitos(payload,emissao){
 return new Promise(resolve=>{
  const dlg=$("conflictDialog"),dest=payload.destino||{},lista=payload.conflitos||[];
  $("conflictIntro").textContent=emissao?"A emissão vai transferir os vínculos das notas abaixo.":"A NF será adicionada ao rascunho. Confira a mudança de carregamento.";
  $("conflictBody").innerHTML='<div class="detailsection"><h3>Novo destino</h3><p>'+esc(cargaLabel(dest))+'</p></div><div class="detailsection" style="margin-top:10px"><h3>Alocação anterior</h3><table><tbody>'+lista.map(a=>'<tr><td>NF '+esc(a.nf)+'</td><td>'+esc(cargaLabel(a))+'<div class="muted">'+esc(a.data||"")+'</div></td></tr>').join("")+'</tbody></table></div>';
  $("acceptConflict").textContent=emissao?"Confirmar e gerar PDF":"Confirmar inclusão";
  const close=ok=>{dlg.close();resolve(ok?Object.fromEntries(lista.map(a=>[a.chave,{id:a.id,destino:dest}])):null)};
  $("cancelConflict").onclick=()=>close(false);$("acceptConflict").onclick=()=>close(true);
  dlg.oncancel=e=>{e.preventDefault();close(false)};dlg.showModal();
 })
}
const autorizacoesRascunho={};
async function comConflitos(path,d){
 let confirmacoes=path==="pdf"?{...autorizacoesRascunho}:{};for(;;){try{return await api(path,{...d,confirmacoes})}
 catch(e){if(e.status!==409||!e.payload?.conflitos?.length)throw e;
 beep(false);let ok=await confirmarConflitos(e.payload,path==="pdf");if(!ok)throw Error("Operação cancelada. A alocação anterior foi preservada.");confirmacoes={...confirmacoes,...ok};if(path==="scan")Object.assign(autorizacoesRascunho,ok)}}
}
let scanQueue=Promise.resolve();
function enviarScan(chave,destino=carregarDados()){
 let draft=state.ativo;let result=scanQueue.then(()=>comConflitos("scan",{chave,destino,selecionar_existente:true,rascunho:draft}));
 scanQueue=result.catch(()=>{});return result;
}
function matchesHistory(a,t){let v=[a.nf,a.chave,a.cliente,a.motorista,a.placa,a.carregamento,a.acao,a.motivo,a.anterior?.motorista,a.anterior?.placa,a.anterior?.carregamento,a.atual?.motorista,a.atual?.placa,a.atual?.carregamento];return v.some(x=>String(x||"").toLowerCase().includes(t))}
function renderHistory(){renderEmissions();renderDrafts();let t=$("searchH").value.trim().toLowerCase(),active=values(hist.alocacoes).filter(a=>!t||matchesHistory(a,t)),events=(hist.historico||[]).filter(a=>(!t||matchesHistory(a,t))&&(!$("histFilter").value||a.acao===$("histFilter").value));
 $("historyCount").textContent="("+keys(hist.alocacoes).length+")";
 $("activeTable").innerHTML='<div class="scroll"><table class="table"><thead><tr><th>NF / chave</th><th>Carregamento</th><th>Motorista</th><th>Placa</th><th>Último vínculo</th><th>Ação</th></tr></thead><tbody>'+active.map(a=>'<tr><td><b>'+esc(a.nf)+'</b><div class="keytext">'+esc(a.chave)+'</div></td><td>'+esc(a.carregamento)+'</td><td>'+esc(a.motorista)+'</td><td>'+esc(a.placa)+'</td><td>'+esc(a.data.replace("T"," "))+'</td><td><button class="btn small danger" data-release="'+esc(a.chave)+'" data-id="'+esc(a.id)+'">Liberar NF</button></td></tr>').join("")+'</tbody></table></div>'+(active.length?"":'<div class="empty">Nenhuma alocação ativa encontrada.</div>');
 $("eventTable").innerHTML='<div class="scroll"><table class="table"><thead><tr><th>Data</th><th>NF</th><th>Evento</th><th>Destino anterior</th><th>Novo destino</th><th>Motivo</th></tr></thead><tbody>'+events.map(a=>'<tr><td>'+esc(a.data.replace("T"," "))+'</td><td>'+esc(a.nf)+'</td><td><span class="tag '+(a.acao==="Realocada"?"warn":a.acao==="Liberada"?"err":"ok")+'">'+esc(a.acao)+'</span></td><td>'+esc(cargaLabel(a.anterior))+'</td><td>'+esc(cargaLabel(a.atual))+'</td><td>'+esc(a.motivo||"—")+'</td></tr>').join("")+'</tbody></table></div>'+(events.length?"":'<div class="empty">Nenhuma movimentação encontrada.</div>');
}
async function loadHistory(){try{hist=await api("history",{});renderHistory()}catch(e){toast(e.message,true)}}
$("searchH").oninput=renderHistory;$("histFilter").onchange=renderHistory;$("reloadHistory").onclick=loadHistory;
function carregarDados(){return {motorista:$("motorista").value,placa:$("placa").value,carregamento:$("carregamento").value}}
for(let k of ["motorista","placa","carregamento"])$(k).addEventListener("change",()=>{let dados={...carregarDados(),rascunho:state.ativo};pendingCfg=pendingCfg.then(()=>action("config",dados,true))});
$("savecfg").onclick=async()=>{if($("online").checked&&!state.config.online&&!confirm("Ao ativar a consulta online, chaves de NF-e sem dados locais podem ser enviadas ao serviço externo Consulta DANFE. Confirma que tem autorização para isso?")){$("online").checked=false;return}await action("config",{empresa:$("empresa").value,cor:$("cor").value,online:$("online").checked,som:$("som").checked});};
$("scanform").onsubmit=async e=>{e.preventDefault();let input=$("scan"),v=input.value.trim();if(!v)return;armAudio();input.value="";input.focus();try{let r=await enviarScan(v);selN.add(r.chave);beep(!r.mensagem.includes("já está"));$("scanmsg").textContent=r.mensagem;$("scanmsg").className="notice ok";await refresh(true)}catch(er){beep(false);$("scanmsg").textContent=er.message;$("scanmsg").className="notice err";toast(er.message,true);if(!input.value){input.value=v;input.select()}}};
$("batch").onclick=()=>{$("batchDialog").showModal();$("batchText").focus()};
$("batchForm").onsubmit=async e=>{e.preventDefault();let list=$("batchText").value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);$("batchDialog").close();$("batchText").value="";let added=0,errors=[];for(let k of list){try{let r=await enviarScan(k);selN.add(r.chave);added++}catch(er){errors.push(er.message)}}await refresh(true);toast(added+" adicionadas; "+errors.length+" ignoradas."+ (errors.length?" "+errors.slice(0,3).join(" | "):""),!!errors.length)};
["searchN","searchB"].forEach(id=>$(id).oninput=()=>renderTable(id.endsWith("N")?"N":"B"));$("filter").onchange=()=>renderTable("N");
document.addEventListener("change",e=>{let t=e.target;if(t.dataset.select){let set=t.dataset.select==="N"?selN:selB;t.checked?set.add(t.dataset.key):set.delete(t.dataset.key);renderTable(t.dataset.select)}if(t.dataset.all){let w=t.dataset.all,set=w==="N"?selN:selB;filtered(w).forEach(n=>t.checked?set.add(n.chave):set.delete(n.chave));renderTable(w)}});
function fieldTable(rows){return '<table><tbody>'+rows.map(r=>'<tr><td>'+esc(r.campo)+'</td><td>'+esc(r.valor)+'</td></tr>').join("")+'</tbody></table>'}
const labelLoc={logradouro:"Logradouro",numero:"Número",complemento:"Complemento",bairro:"Bairro",municipio:"Município",codigo_municipio:"Código IBGE",uf:"UF",cep:"CEP",pais:"País",codigo_pais:"Código país",telefone:"Telefone",origem:"Origem do endereço"};
function addrCard(nome,v){return '<div class="detailsection"><h3>'+esc(nome)+'</h3>'+Object.entries(v).filter(([k])=>["logradouro","numero","complemento","bairro","municipio","uf","cep","origem"].includes(k)).map(([k,x])=>'<dl><dt>'+esc(labelLoc[k]||k)+'</dt><dd>'+esc(x)+'</dd></dl>').join("")+'</div>'}
async function detail(k,base){try{
 let n=await api("detail",{chave:k,base}),d=n.detalhes||{},loc=n.localizacao||{};
 $("detailTitle").textContent="Detalhes da NF "+n.nf;
 let h='<div class="keytext">'+esc(n.chave)+'</div><div class="detailgrid"><div class="detailsection"><h3>Dados principais</h3><p>Cliente: '+esc(n.empresa||"Não informado")+'</p><p>Valor: '+esc(fmt(n.valor))+'</p><p>Pedido: '+esc(n.pedido||"—")+'</p></div><div class="detailsection"><h3>Dados logísticos</h3><p>Volumes: '+esc(n.volumes??"—")+(n.volumes_parcial?" (parcial)":"")+'</p><p>Peso bruto: '+esc(n.peso_bruto??"—")+(n.peso_bruto_parcial?" (parcial)":"")+' kg</p><p>Peso líquido: '+esc(n.peso_liquido??"—")+(n.peso_liquido_parcial?" (parcial)":"")+' kg</p><p>Origem: '+esc(n.fonte||"—")+'</p></div></div>';
 if(!n.detalhes)h+='<p class="notice err">Registro anterior sem dados detalhados: reimporte o XML ou reconsulte a nota online.</p>';
 if(Object.keys(loc).length)h+='<div class="detailgrid">'+addrCard("Endereço usado no romaneio",loc)+'</div>';
 if(Object.keys(d.enderecos||{}).length)h+='<details class="detailsection"><summary>Outros endereços do XML</summary><div class="detailgrid">'+Object.entries(d.enderecos).map(([nome,v])=>addrCard(nome,v)).join("")+'</div></details>';
 if(d.produtos?.length){h+='<details class="detailsection"><summary>Produtos ('+d.produtos.length+')</summary><div class="scroll"><table class="table"><thead><tr><th>Item</th><th>Código</th><th>Descrição</th><th>Qtd.</th><th>Un.</th><th>Valor unit.</th><th>Total</th></tr></thead><tbody>'+d.produtos.map(p=>'<tr>'+[p.item,p.cProd,p.xProd,p.qCom,p.uCom,p.vUnCom,p.vProd].map(v=>'<td>'+esc(v)+'</td>').join("")+'</tr>').join("")+'</tbody></table></div></details>'}
 const extras=Object.entries(d.grupos||{}).filter(([nome])=>!["Emitente","Destinatário","Local de entrega","Local de retirada"].includes(nome));
 if(extras.length)h+='<details class="detailsection"><summary>Dados técnicos e fiscais (opcional)</summary>'+extras.map(([nome,rows])=>'<details class="detailsection"><summary>'+esc(nome)+'</summary>'+fieldTable(rows)+'</details>').join("")+'</details>';
 h='<div class="workspace-actions"><button class="btn small" data-copy="'+esc(k)+'">Copiar chave</button>'+(base?'':'<button class="btn small" data-edit="'+esc(k)+'">Editar dados</button>')+'</div>'+h;
 $("detailBody").innerHTML=h;$("detailDialog").showModal();
}catch(e){toast(e.message,true)}}
function edit(k){let n=state.notas[k];if(n.consulta==="fila"){toast("Aguarde a consulta.",true);return}editing=k;$("editNumber").textContent=n.nf;for(let c of ["empresa","cnpj","cod_cli","pedido"])$("e"+c).value=n[c]||"";$("evalor").value=n.valor==null?"":Number(n.valor).toLocaleString("pt-BR",{minimumFractionDigits:2,maximumFractionDigits:2});for(let c of ["logradouro","numero","complemento","bairro","municipio","uf","cep"])$("e"+c).value=n.localizacao?.[c]||"";$("editDialog").showModal()}
$("editForm").onsubmit=async e=>{e.preventDefault();let d={chave:editing};for(let c of ["empresa","cnpj","cod_cli","pedido","valor"])d[c]=$("e"+c).value;d.localizacao={};for(let c of ["logradouro","numero","complemento","bairro","municipio","uf","cep"])d.localizacao[c]=$("e"+c).value;if(await action("edit",d))$("editDialog").close()};
document.addEventListener("click",async e=>{let b=e.target.closest("button");if(!b)return;if(b.dataset.close)$(b.dataset.close).close();if(b.dataset.edit){if($("detailDialog").open)$("detailDialog").close();edit(b.dataset.edit)}if(b.dataset.detail)detail(b.dataset.detail,b.dataset.source==="B");if(b.dataset.copy){try{await navigator.clipboard.writeText(b.dataset.copy);toast("Chave copiada.")}catch{prompt("Copie a chave:",b.dataset.copy)}}if(b.dataset.release){let a=hist.alocacoes[b.dataset.release];if(a&&confirm("Liberar NF "+a.nf+" de "+cargaLabel(a)+"? O PDF anterior não será alterado.")){let motivo=prompt("Informe o motivo da liberação:");if(motivo?.trim()){if(await action("release",{chave:a.chave,id:a.id,motivo})){await loadHistory()}}}}if(b.dataset.del&&confirm("Remover esta NF do romaneio? O vínculo de PDFs anteriores será mantido."))action("notes/delete",{chaves:[b.dataset.del]});if(b.dataset.delbase&&confirm("Excluir esta NF da base? O arquivo original será preservado."))action("base/delete",{chaves:[b.dataset.delbase]});if(b.dataset.picklogo)$(b.dataset.picklogo+"file").click();if(b.dataset.removelogo)action("config",{[b.dataset.removelogo]:""})});
$("removeN").onclick=()=>selN.size?confirm("Remover as notas selecionadas?")&&action("notes/delete",{chaves:[...selN]}):toast("Selecione as notas.",true);
$("removeB").onclick=()=>selB.size?confirm("Excluir da base os registros selecionados?")&&action("base/delete",{chaves:[...selB]}):toast("Selecione os registros.",true);
$("clear").onclick=()=>confirm("Limpar todas as NFs do rascunho? A base e os vínculos ativos serão preservados.")&&action("clear",{});
$("retry").onclick=()=>selN.size?action("retry",{chaves:[...selN]}):toast("Selecione as notas a reconsultar.",true);
$("addB").onclick=async()=>{if(!selB.size)return toast("Selecione registros da base.",true);let n=0,erros=[];for(let k of selB){try{let r=await enviarScan(k);selN.add(r.chave);n++}catch(e){erros.push(e.message)}}await refresh(true);toast(n+" nota(s) adicionada(s); "+erros.length+" ignorada(s)."+(erros.length?" "+erros[0]:""),!!erros.length);switchPage("rom")};
function readData(file){return new Promise((ok,fail)=>{let f=new FileReader();f.onload=()=>ok(f.result);f.onerror=fail;f.readAsDataURL(file)})}
async function importFiles(files){if(!files.length)return;let errors=[],sum=0;$("importmsg").textContent="Importando "+files.length+" arquivo(s)...";for(let f of files){try{if(f.size>5*1024*1024)throw Error("XML acima de 5 MB");let data=await readData(f);let r=await api("import",{nome:f.name,xml:data.split(",")[1],substituir:$("replaceXML").checked});sum++;}catch(e){errors.push(f.name+": "+e.message)}}$("importmsg").textContent=sum+" arquivo(s) processado(s). "+(errors.length?errors.join(" | "):"Importação concluída.");await refresh(true);toast(sum+" arquivo(s) processado(s).",!!errors.length)}
$("pick").onclick=()=>$("files").click();$("files").onchange=e=>{importFiles([...e.target.files]);e.target.value=""};let drop=$("drop");drop.ondragover=e=>{e.preventDefault();drop.classList.add("drag")};drop.ondragleave=()=>drop.classList.remove("drag");drop.ondrop=e=>{e.preventDefault();drop.classList.remove("drag");importFiles([...e.dataTransfer.files])};
for(let k of ["logo1","logo2"])$(k+"file").onchange=async e=>{let f=e.target.files[0];if(f)try{if(f.size>4*1024*1024)throw Error("Logo acima de 4 MB.");await action("config",{[k]:await readData(f)})}catch(er){toast(er.message,true)}e.target.value=""};
async function gerar(selected=false){let draft=state.ativo;let ns=selected?[...selN].map(k=>state.notas[k]).filter(Boolean):values(state.notas);if(!ns.length)return toast("Adicione ou selecione as notas.",true);if(ns.some(n=>n.consulta==="fila"))return toast("Aguarde as consultas pendentes.",true);let pend=ns.some(n=>!complete(n));if(pend&&!confirm("Há notas incompletas. Gerar com campos não informados?"))return;try{await pendingCfg;await api("config",{...carregarDados(),rascunho:draft});let destino=carregarDados(),d={rascunho:draft,aceitar_pendencias:pend,destino,chaves:ns.map(n=>n.chave)};let meta=(state.rascunhos||[]).find(x=>x.id===draft)?.esperado||0;if(meta&&ns.length!==meta){let diferenca=ns.length<meta?'Faltam '+(meta-ns.length)+' NF(s)':'Excedem '+(ns.length-meta)+' NF(s)';if(!confirm('Meta: '+meta+' NF(s). Este PDF terá '+ns.length+' NF(s). '+diferenca+' na seleção. Deseja emitir mesmo assim?'))return;d.confirmacao_meta={esperado:meta,chaves:[...d.chaves].sort()}}let blob=await comConflitos("pdf",d);let url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="ROMANEIO_"+($("carregamento").value||"CARGA").replace(/[^a-zA-Z0-9_-]/g,"_")+".pdf";a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);ns.forEach(n=>selN.delete(n.chave));await refresh(true);toast("Romaneio gerado. Notas alocadas e mantidas na lista.")}catch(er){toast(er.message,true)}}
$("pdfAll").onclick=()=>gerar();$("pdfSel").onclick=()=>gerar(true);
$("selectPending").onclick=()=>{selN=new Set(values(state.notas).filter(n=>!state.alocacoes?.[n.chave]&&n.consulta!=="fila").map(n=>n.chave));renderMain();};
$("deselectAll").onclick=()=>{selN.clear();renderMain()};
$("gotoBase").onclick=()=>switchPage("base");$("gotoHistory").onclick=()=>switchPage("history");$("gotoConfig").onclick=()=>switchPage("config");
$("ntable").addEventListener("click",e=>{if(e.target.closest("button,input"))return;let tr=e.target.closest("[data-rowkey]");if(tr){let k=tr.dataset.rowkey;if(selN.has(k))selN.delete(k);else selN.add(k);renderMain()}});
$("directImport").onclick=()=>$("directFiles").click();
$("directFiles").onchange=async e=>{let files=[...e.target.files];e.target.value="";if(!files.length)return;let count=0,erros=[];$("scanmsg").textContent="Importando "+files.length+" arquivo(s)...";
 for(let f of files){try{if(f.size>5*1024*1024)throw Error("Arquivo acima de 5 MB.");let data=(await readData(f)).split(",")[1];if(f.name.toLowerCase().endsWith(".pdf")){let resp=await api("pdf-key",{pdf:data});let r=await enviarScan(resp.chave);selN.add(r.chave)}else{let r=await api("import",{nome:f.name,xml:data,adicionar:true});for(let k of r.incluidas||[]) if(!state.alocacoes?.[k])selN.add(k);for(let k of r.bloqueadas||[])erros.push("NF "+k+" reservada em outro rascunho")}count++}catch(err){erros.push(f.name+": "+err.message)}}
 await refresh(true);$("scanmsg").textContent=count+" arquivo(s) processado(s). "+(erros.length?erros.join(" | "):"Selecione as notas a gerar.");$("scanmsg").className=erros.length?"notice err":"notice ok";$("scan").focus();
};
function groupKey(n){return ($("groupBy").value==="cidade"?n.localizacao?.municipio:n.empresa)||"Não informado"}
$("groupBy").onchange=renderMain;
function draftLabel(d){return [d.carregamento?"Carga "+d.carregamento:"Sem número",d.motorista,d.placa].filter(Boolean).join(" · ")}
function renderDraftProgress(){
 let active=(state.rascunhos||[]).find(d=>d.id===state.ativo),n=[...selN].filter(k=>state.notas[k]).length,el=$("draftProgress");
 if(!active){el.textContent="";return}
 let meta=active.esperado||0;
 el.textContent=active.quantidade+" NF(s) na lista · "+active.alocadas+" vinculada(s) a este destino · "+n+" selecionada(s) para o PDF"+(meta?" · Meta: "+meta+" · "+(n===meta?"Quantidade selecionada conferida":n<meta?"Faltam "+(meta-n)+" na seleção":"Excedem "+(n-meta)+" na seleção"):"");
 el.className="notice"+(meta?(n===meta?" ok":" err"):"");
}
function renderV3(){
 let ds=state.rascunhos||[], active=ds.find(d=>d.id===state.ativo);
 $("draftSelect").innerHTML=ds.map(d=>'<option value="'+esc(d.id)+'">'+esc(draftLabel(d))+' ('+d.quantidade+' NF)</option>').join("");
 $("draftSelect").value=state.ativo;
 renderDraftProgress();
 $("statVolumes").textContent=values(state.notas).reduce((s,n)=>s+Number(n.volumes||0),0).toLocaleString("pt-BR");
 $("drivers").innerHTML=values(state.motoristas).map(d=>'<option value="'+esc(d.nome)+'"></option>').join("");
 $("driverTable").innerHTML='<div class="scroll"><table class="table"><thead><tr><th>Motorista</th><th>Placa</th><th></th></tr></thead><tbody>'+Object.entries(state.motoristas||{}).map(([k,d])=>'<tr><td>'+esc(d.nome)+'</td><td>'+esc(d.placa)+'</td><td><button class="btn small danger" data-driverdel="'+esc(k)+'">Remover</button></td></tr>').join("")+'</tbody></table></div>';
 renderDrafts();
}
function renderDrafts(){let ds=state.rascunhos||[];$("draftTable").innerHTML='<div class="scroll"><table class="table"><thead><tr><th>Carregamento</th><th>Notas</th><th>Vinculadas</th><th>Meta</th><th>Ações</th></tr></thead><tbody>'+ds.map(d=>'<tr><td>'+esc(draftLabel(d))+(d.id===state.ativo?' <span class="tag ok">Atual</span>':'')+'</td><td>'+d.quantidade+'</td><td>'+d.alocadas+'</td><td>'+(d.esperado||"—")+'</td><td><button class="btn small" data-draftopen="'+esc(d.id)+'">Abrir</button> <button class="btn small danger" data-draftdel="'+esc(d.id)+'">Excluir</button></td></tr>').join("")+'</tbody></table></div>'}
function renderEmissions(){let t=$("searchE").value.toLowerCase().trim(),es=(hist.emissoes||[]).filter(x=>!t||[x.carregamento,x.motorista,x.placa,x.data,...(x.nf||[]).flatMap(n=>[n.nf,n.chave,n.cliente])].some(v=>String(v||"").toLowerCase().includes(t)));$("emissionTable").innerHTML='<div class="scroll"><table class="table"><thead><tr><th>Data</th><th>Carga / motorista</th><th>Placa</th><th>NFs</th><th>Documento</th></tr></thead><tbody>'+es.map(e=>'<tr><td>'+esc(e.data.replace("T"," "))+'</td><td>'+esc(e.carregamento)+' · '+esc(e.motorista)+'</td><td>'+esc(e.placa)+'</td><td>'+e.quantidade+'</td><td><button class="btn small" data-emission="'+esc(e.id)+'">Baixar PDF</button></td></tr>').join("")+'</tbody></table></div>'+(es.length?"":'<div class="empty">Nenhum PDF encontrado.</div>')}
$("searchE").oninput=renderEmissions;
function syncFields(){for(let k of ["motorista","placa","carregamento"])$(k).value=state.config[k]||""}
async function changeDraft(path,data={}){
 if(busy||working){toast("Aguarde a operação atual antes de trocar de carregamento.",true);$("draftSelect").value=state.ativo;return}busy=true;$("draftSelect").disabled=true;
 try{await scanQueue;await pendingCfg;await api("config",carregarDados());await api(path,data);selN.clear();for(let k of keys(autorizacoesRascunho))delete autorizacoesRascunho[k];await refresh(true);syncFields();switchPage("rom");toast("Carregamento atualizado.")}
 catch(e){toast(e.message,true);await refresh(true)}finally{busy=false;$("draftSelect").disabled=false}
}
$("draftSelect").onchange=()=>changeDraft("draft/open",{id:$("draftSelect").value});
$("newDraft").onclick=$("newDraftH").onclick=()=>changeDraft("draft/new",{});
$("expected").onclick=async()=>{let d=(state.rascunhos||[]).find(d=>d.id===state.ativo),v=prompt("Quantidade esperada de NFs (0 para desativar):",d?.esperado||0);if(v!==null&&/^\d+$/.test(v))await action("draft/expected",{esperado:Number(v)});else if(v!==null)toast("Informe uma quantidade inteira.",true)};
$("motorista").addEventListener("change",()=>{let d=values(state.motoristas).find(d=>d.nome.toLowerCase()===$("motorista").value.trim().toLowerCase());if(d&&!$("placa").value.trim()){$("placa").value=d.placa;let dados={...carregarDados(),rascunho:state.ativo};pendingCfg=pendingCfg.then(()=>action("config",dados,true))}});
$("saveDriver").onclick=async()=>{if(await action("driver/save",{nome:$("driverName").value,placa:$("driverPlate").value})){$("driverName").value="";$("driverPlate").value=""}};
function downloadFile(blob,name){let url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}
const stamp=()=>new Date().toISOString().slice(0,10);
$("backup").onclick=async()=>{try{await pendingCfg;downloadFile(await api("backup",{}),"RomaneioFlow_Backup_"+stamp()+".sqlite3")}catch(e){toast(e.message,true)}};
$("restore").onclick=()=>$("restoreFile").click();
$("restoreFile").onchange=async e=>{let f=e.target.files[0];e.target.value="";if(!f||!confirm("Restaurar este backup substituirá os dados atuais. Uma cópia anterior será preservada. Continuar?"))return;try{await pendingCfg;await scanQueue;await api("restore",{backup:(await readData(f)).split(",")[1]});location.reload()}catch(e){toast(e.message,true)}};
$("exportX").onclick=async()=>{try{await pendingCfg;downloadFile(await api("export",{}),"RomaneioFlow_"+stamp()+".xlsx")}catch(e){toast(e.message,true)}};
document.addEventListener("click",async e=>{let b=e.target.closest("button");if(!b)return;let d=b.dataset;if(d.draftopen)changeDraft("draft/open",{id:d.draftopen});if(d.draftdel&&confirm("Excluir este rascunho? PDFs, base e vínculos ativos serão preservados."))changeDraft("draft/delete",{id:d.draftdel});if(d.driverdel&&confirm("Excluir este motorista do cadastro?"))action("driver/delete",{id:d.driverdel});if(d.emission){try{let em=(hist.emissoes||[]).find(x=>x.id===d.emission);downloadFile(await api("pdf-history",{id:d.emission}),"ROMANEIO_"+String(em?.carregamento||"CARGA").replace(/[^a-zA-Z0-9_-]/g,"_")+"_"+d.emission.slice(0,8)+".pdf")}catch(er){toast(er.message,true)}}});
let audioCtx;
function armAudio(){if(state.config.som===false)return;try{audioCtx=audioCtx||new (window.AudioContext||window.webkitAudioContext)();audioCtx.resume()}catch{}}
function beep(ok){if(state.config.som===false||!audioCtx)return;try{let o=audioCtx.createOscillator(),g=audioCtx.createGain(),t=audioCtx.currentTime;o.frequency.value=ok?740:220;g.gain.setValueAtTime(.09,t);g.gain.exponentialRampToValueAtTime(.001,t+.18);o.connect(g).connect(audioCtx.destination);o.start(t);o.stop(t+.19)}catch{}}
document.addEventListener("keydown",e=>{if(document.querySelector("dialog[open]"))return;if(e.key==="F2"){e.preventDefault();switchPage("rom")}if(e.ctrlKey&&e.key==="Enter"&&page==="rom"){e.preventDefault();if(!busy&&!working)$("pdfSel").click()}});

let working=0;
function guarded(el,event){let fn=el[event];el[event]=async e=>{if(busy||(working&&["pdfSel","pdfAll","restoreFile"].includes(el.id))){e?.preventDefault();return toast("Aguarde a operação atual.",true)}working++;try{return await fn(e)}finally{working--}}}
for(let [id,evt] of [["scanform","onsubmit"],["batchForm","onsubmit"],["directFiles","onchange"],["addB","onclick"],["pdfSel","onclick"],["pdfAll","onclick"],["restoreFile","onchange"]])guarded($(id),evt);
init();
</script></body></html>"""

def serve(flow,port=0,abrir=True):
    token=secrets.token_urlsafe(24)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def headers_common(self):
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        def send_data(self,data,ctype,status=200):
            self.send_response(status);self.headers_common(); self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
        def reply(self,o,status=200):
            self.send_data(serializar(o).encode("utf-8"),"application/json; charset=utf-8",status)
        def host_ok(self):
            return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def authorized(self):
            return self.host_ok() and secrets.compare_digest(self.headers.get("X-Flow-Token",""),token)
        def do_GET(self):
            path=urlsplit(self.path).path
            if not self.host_ok(): return self.reply({"erro":"Host não permitido."},403)
            if path=="/": return self.send_data(HTML.replace("__TOKEN__",token).encode("utf-8"),"text/html; charset=utf-8")
            if path=="/api/state" and self.authorized():
                with flow.lock:
                    return self.reply(flow.resumo())
            return self.reply({"erro":"Recurso não encontrado."},404)
        def do_POST(self):
            if not self.authorized(): return self.reply({"erro":"Acesso local não autorizado."},403)
            path=urlsplit(self.path).path
            if not path.startswith("/api/"): return self.reply({"erro":"Operação inválida."},404)
            try:
                tamanho=int(self.headers.get("Content-Length","0"))
                limite=140*1024*1024 if path=="/api/restore" else 12*1024*1024
                if not 0<tamanho<=limite: raise ValueError("Tamanho da solicitação inválido.")
                d = json.loads(self.rfile.read(tamanho))
                if not isinstance(d, dict):
                    raise ValueError("A solicitação deve ser um objeto JSON.")
                result = flow.act(path[5:], d)
                if path in ("/api/pdf","/api/pdf-history"): return self.send_data(result,"application/pdf")
                if path=="/api/export": return self.send_data(result,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                if path=="/api/backup": return self.send_data(result,"application/octet-stream")
                return self.reply(result)
            except ConflitoAlocacao as e:
                return self.reply({"erro":str(e),"conflitos":e.conflitos,"destino":e.destino},409)
            except (ValueError,KeyError,TypeError,ET.ParseError,InvalidOperation,binascii.Error,OSError) as e:
                return self.reply({"erro":str(e)},400)
            except Exception:
                return self.reply({"erro":"Falha inesperada ao processar a operação."},500)
    class Server(ThreadingHTTPServer):
        daemon_threads=True
    httpd=Server(("127.0.0.1",port),Handler)
    url=f"http://127.0.0.1:{httpd.server_port}/"
    print(f"RomaneioFlow V3.1 — {url}\nMantenha esta janela aberta. Ctrl+C para encerrar.",flush=True)
    if abrir: threading.Timer(.3,lambda:webbrowser.open(url)).start()
    try: httpd.serve_forever()
    except KeyboardInterrupt: pass
    finally: httpd.server_close()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="RomaneioFlow V3.1")
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--data-dir",default=str(Path.home()/".romaneioflow"))
    args=parser.parse_args()
    trava=trava_instancia(args.data_dir)
    try: serve(FlowV3(args.data_dir),args.port,not args.no_browser)
    finally: trava.close()
