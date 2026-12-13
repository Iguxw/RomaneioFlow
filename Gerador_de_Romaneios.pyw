# =============================================================
# RomaneioFlow. Idealização e desenvolvimento por Igor Santos.
# Consulte LICENSE.txt antes de redistribuir.
# Versão automática: lê exclusivamente XML de NF-e e exige somente
# Motorista, Placa e Carregamento.
# =============================================================

import os
import json
import sqlite3
import tempfile
import uuid
import csv
import base64
import io
from pathlib import Path
import math
import sys
import subprocess
import importlib
import importlib.util
from decimal import Decimal
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime

def preparar_dependencias():
    """Instala somente as bibliotecas ausentes, no Python em execução."""
    pacotes = {"reportlab": "reportlab==5.1.3", "defusedxml": "defusedxml==0.7.1", "PIL": "Pillow==13.0.0"}
    faltantes = [pacote for modulo, pacote in pacotes.items()
                 if importlib.util.find_spec(modulo) is None]
    if not faltantes:
        return
    root = tk.Tk()
    root.title("Gerador de Romaneios — configuração inicial")
    root.geometry("460x135")
    ttk.Label(root, text="Instalando bibliotecas necessárias…", padding=15).pack()
    ttk.Label(root, text="É necessária conexão com a internet na primeira instalação.", wraplength=420).pack()
    barra = ttk.Progressbar(root, mode="indeterminate", length=380)
    barra.pack(pady=12)
    barra.start(15)
    try:
        import tempfile
        import time
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with tempfile.TemporaryFile() as log:
            proc = subprocess.Popen([sys.executable, "-m", "pip", "install", *faltantes],
                                    stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
            root.protocol("WM_DELETE_WINDOW", lambda: None)
            inicio = time.monotonic()
            while proc.poll() is None:
                if time.monotonic() - inicio > 300:
                    proc.kill(); proc.wait()
                    raise RuntimeError("Tempo limite da instalação excedido.")
                root.update()
                time.sleep(0.05)
            if proc.returncode:
                log.seek(0)
                detalhe = log.read().decode("utf-8", errors="replace")[-2000:]
                raise RuntimeError(detalhe or "Falha na instalação pelo pip.")
        importlib.invalidate_caches()
    except Exception as exc:
        messagebox.showerror("Instalação não concluída", f"Verifique a internet, o pip e as permissões do Python.\n\n{exc}", parent=root)
        raise SystemExit(1)
    finally:
        root.destroy()


if __name__ == "__main__":
    preparar_dependencias()

from defusedxml import ElementTree as SafeET
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor

pt = 1.0
VERSAO = '4.2.0-beta.1'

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
P_C3 = 0.26

H_TITULO = 40 * pt
H_REMETENTE = 34 * pt
H_CARGA = 28 * pt
BLOCO_H = 75 * pt
ESPACO_BLOCOS = 3 * pt
MAX_BLOCOS = 8

PRETO = HexColor("#000000")
CINZA_CLARO = HexColor('#f2f2f2')


# ═══════════════════════════════════════════════════════════════
# LEITOR / EXTRATOR DE XML DE NF-e
# ═══════════════════════════════════════════════════════════════
class XmlNFeParser:
    """
    Extrai os dados necessários do XML da NF-e.
    Campos que NÃO estiverem na nota não são inventados.
    """

    @staticmethod
    def _digits(s):
        return re.sub(r"\D", "", s or "")

    @classmethod
    def _format_document(cls, s):
        d = cls._digits(s)
        if len(d) == 14:
            return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
        if len(d) == 11:
            return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
        return s.strip()

    @classmethod
    def _extract_cod_cli(cls, text):
        # Só preenche se houver explicitamente um código de cliente no XML.
        patterns = [
            r"C[ÓO]D(?:IGO)?\.?\s*(?:DO\s*)?CLIENTE\s*[:\-]?\s*(\d+)",
            r"COD\.?\s*CLI\s*[:\-]?\s*(\d+)",
            r"C[ÓO]D\s*CLI\s*[:\-]?\s*(\d+)",
        ]
        for p in patterns:
            m = re.search(p, text, re.I)
            if m:
                return m.group(1)
        return ""

    @classmethod
    def parse_xml(cls, path):
        with open(path, 'rb') as source:
            content = source.read(20 * 1024 * 1024 + 1)
        if len(content) > 20 * 1024 * 1024:
            raise ValueError('XML excede 20 MB.')
        root = SafeET.fromstring(content, forbid_dtd=True, forbid_entities=True, forbid_external=True)
        for node in root.iter():
            node.tag = node.tag.split('}')[-1]
        if root.tag not in ('NFe', 'nfeProc'):
            raise ValueError('O arquivo deve conter uma NF-e avulsa ou processada.')
        inf = root.find('infNFe' if root.tag == 'NFe' else 'NFe/infNFe')
        if inf is None or sum(1 for _ in root.iter('infNFe')) != 1:
            raise ValueError('O arquivo deve conter exatamente uma NF-e.')
        if inf.findtext('ide/mod') != '55':
            raise ValueError('Somente NF-e modelo 55 é aceita.')
        def get(tag):
            return (inf.findtext(tag) or '').strip()
        nf, valor = get('ide/nNF'), get('total/ICMSTot/vNF')
        if not re.fullmatch(r'[0-9]{1,9}', nf) or not re.fullmatch(r'[0-9]{1,3}', get('ide/serie')) or not re.fullmatch(r'[0-9]{1,13}(?:\.[0-9]{1,2})?', valor):
            raise ValueError('XML sem número ou valor total da NF.')
        adicional = get('infAdic/infCpl')
        pedidos = list(dict.fromkeys(n.text.strip() for n in inf.findall('det/prod/xPed') if n.text and n.text.strip()))
        if not pedidos:
            m = re.search(r'\bpedido\s*[:#-]?\s*([A-Z0-9./-]+)', adicional, re.I)
            if m:
                pedidos = [m.group(1)]
        valor_decimal = Decimal(valor)
        if not valor_decimal.is_finite() or valor_decimal < 0:
            raise ValueError('Valor total da NF inválido.')
        total = format(valor_decimal, ',.2f').replace(',', 'X').replace('.', ',').replace('X', '.')
        if not get('dest/xNome') or not (get('dest/CNPJ') or get('dest/CPF') or get('dest/idEstrangeiro')):
            raise ValueError('Destinatário não identificado no XML.')
        endereco = ', '.join(filter(None, [get('dest/enderDest/xLgr'), get('dest/enderDest/nro'), get('dest/enderDest/xCpl'), get('dest/enderDest/xBairro'), ' - '.join(filter(None, [get('dest/enderDest/xMun'), get('dest/enderDest/UF')])), get('dest/enderDest/CEP')]))
        documento = get('dest/CNPJ') or get('dest/CPF')
        return dict(endereco=endereco, bairro=get('dest/enderDest/xBairro'), cidade=get('dest/enderDest/xMun'), empresa=get('dest/xNome'),
                    cnpj=cls._format_document(documento) if documento else get('dest/idEstrangeiro'),
                    nf=nf, serie=get('ide/serie'), valor=total,
                    cod_cli=cls._extract_cod_cli(adicional), pedido=', '.join(pedidos),
                    chave=inf.get('Id', '').removeprefix('NFe'),
                    emitente=get('emit/CNPJ') or get('emit/CPF'),
                    arquivo=os.path.basename(path))

    @classmethod
    def parse(cls, path):
        if not str(path).lower().endswith('.xml'):
            raise ValueError('Somente arquivos XML de NF-e são aceitos.')
        return cls.parse_xml(path)


# ═══════════════════════════════════════════════════════════════
# GERADOR DO PDF
# ═══════════════════════════════════════════════════════════════
class RomaneioGenerator:
    def __init__(self, dados, notas, saida, logo_path=None, secondary_logo_path=None):
        self.d = dados
        self.notas = notas
        self.saida = saida
        self.logo_path = logo_path
        self.secondary_logo_path = secondary_logo_path

    def gerar(self):
        if not self.notas:
            raise ValueError('Selecione pelo menos uma nota para o romaneio.')
        destino = Path(self.saida)
        if destino.suffix.lower() != '.pdf':
            raise ValueError('Salve o romaneio com a extensão .pdf.')
        total_pag = math.ceil(len(self.notas) / MAX_BLOCOS)
        emitido_em = datetime.now().strftime('%d/%m/%Y %H:%M')
        total = sum(Decimal(n['valor'].replace('.', '').replace(',', '.')) for n in self.notas)
        total_formatado = f'{total:,.2f}'.translate(str.maketrans(',.', '.,'))
        with tempfile.TemporaryDirectory(dir=destino.parent) as pasta:
            provisorio = Path(pasta) / 'romaneio.pdf'
            c = canvas.Canvas(str(provisorio), pagesize=A4)
            c.setTitle('Romaneio de Entrega')
            for pagina, inicio in enumerate(range(0, len(self.notas), MAX_BLOCOS), start=1):
                self._pagina(c, self.notas[inicio:inicio + MAX_BLOCOS], pagina, total_pag,
                             emitido_em, total_formatado)
                c.showPage()
            c.save()
            provisorio.replace(destino)

    @staticmethod
    def _texto_ajustado(c, texto, x, y, largura, fonte, tamanho, minimo=5):
        texto = ' '.join(str(texto).split())
        while tamanho > minimo and c.stringWidth(texto, fonte, tamanho) > largura:
            tamanho = max(minimo, tamanho - 0.25)
        if c.stringWidth(texto, fonte, tamanho) > largura:
            meio = largura - c.stringWidth('...', fonte, tamanho)
            if meio <= 0:
                return
            inicio, fim = 0, len(texto)
            while inicio < fim:
                indice = (inicio + fim + 1) // 2
                if c.stringWidth(texto[:indice], fonte, tamanho) <= meio:
                    inicio = indice
                else:
                    fim = indice - 1
            texto = texto[:inicio].rstrip() + '...'
        c.setFont(fonte, tamanho)
        c.drawString(x, y, texto)

    def _pagina(self, c, notas, pag, total, emitido_em, total_formatado):
        y = PAGE_H - MAR_T
        y = self._cabecalho(c, y, pag, total, emitido_em, total_formatado)
        for nf in notas:
            y = self._bloco_nf(c, nf, y)
        self._assinaturas_finais(c, y)

    def _cabecalho(self, c, y, pag, total, emitido_em, total_formatado):
        from reportlab.lib.utils import ImageReader

        x = MAR_L
        c.setStrokeColor(PRETO)
        c.setFillColor(PRETO)
        c.setLineWidth(0.8)
        c.rect(x, y - H_TITULO, CW, H_TITULO, stroke=1, fill=0)

        logo = self.d.get('logo')
        if logo:
            imagem = ImageReader(io.BytesIO(base64.b64decode(logo)))
            c.drawImage(imagem, x + 7, y - H_TITULO + 5, width=85, height=30,
                        preserveAspectRatio=True, anchor='w', mask='auto')
        c.setFont('Helvetica-Bold', 12)
        c.drawCentredString(x + CW / 2, y - 24, 'Relatório de Fechamento de Carga')
        if self.d.get('previa'):
            c.setFont('Helvetica-Bold', 7)
            c.drawCentredString(x + CW / 2, y - 34, 'PRÉVIA')
        c.setFont('Helvetica', 7)
        c.drawRightString(x + CW - 7, y - 15, f'Emissão: {emitido_em}')
        c.drawRightString(x + CW - 7, y - 26, f'Página {pag}/{total}')

        y -= H_TITULO
        c.rect(x, y - H_REMETENTE, CW, H_REMETENTE, stroke=1, fill=0)
        c.line(x + CW * 0.64, y, x + CW * 0.64, y - H_REMETENTE)
        remetente = f"Remetente: {self.d.get('razao', '')}"
        self._texto_ajustado(c, remetente, x + 7, y - 13, CW * 0.64 - 14, 'Helvetica-Bold', 9, minimo=7)
        self._texto_ajustado(c, self.d.get('endereco', ''), x + 7, y - 25, CW * 0.64 - 14, 'Helvetica', 7)
        doc = f"CNPJ/CPF: {self.d.get('documento') or '—'}"
        telefone = self.d.get('telefone')
        if telefone:
            doc += f'  |  {telefone}'
        direita = x + CW * 0.64 + 7
        self._texto_ajustado(c, doc, direita, y - 13, CW * 0.36 - 14, 'Helvetica', 7)
        self._texto_ajustado(c, f"Transportadora: {self.d.get('transportadora') or '—'}",
                            direita, y - 25, CW * 0.36 - 14, 'Helvetica', 7)

        y -= H_REMETENTE
        c.setFillColor(CINZA_CLARO)
        c.rect(x, y - H_CARGA, CW, H_CARGA, stroke=1, fill=1)
        c.setFillColor(PRETO)
        campos = (
            ('Carregamento', self.d.get('carregamento', ''), 0.22),
            ('Motorista', self.d.get('motorista', ''), 0.39),
            ('Placa', self.d.get('placa', ''), 0.14),
            (f'Total da carga · {len(self.notas)} NF(s)', f'R$ {total_formatado}', 0.25),
        )
        for rotulo, valor, fracao in campos:
            if x > MAR_L:
                c.line(x, y, x, y - H_CARGA)
            largura = CW * fracao
            c.setFont('Helvetica', 6.5)
            c.drawString(x + 7, y - 9, rotulo)
            self._texto_ajustado(c, valor, x + 7, y - 21, largura - 14, 'Helvetica-Bold', 9, minimo=6)
            x += largura
        return y - H_CARGA - ESPACO_BLOCOS

    def _bloco_nf(self, c, nf, y):
        x = MAR_L
        bh = BLOCO_H
        c1w = CW * P_C1
        c3w = CW * P_C3

        c.setLineWidth(0.8)
        c.rect(x, y - bh, CW, bh, stroke=1, fill=0)

        c.setLineWidth(0.5)
        h_mid = 49
        c.line(x, y - h_mid, x + CW, y - h_mid)
        c.line(x + c1w, y - h_mid, x + c1w, y - bh)
        c.line(x + CW - c3w, y, x + CW - c3w, y - bh)

        ty = y - 8
        c.setFont("Helvetica", 6)
        c.drawString(
            x + 4, ty,
            "RECEBEMOS OS PRODUTOS CONSTANTES NA NOTA FISCAL INDICADA AO LADO"
        )

        max_w = CW - c3w - 8
        self._texto_ajustado(c, nf.get('empresa', ''), x + 4, ty - 10, max_w, 'Helvetica-Bold', 8)
        self._texto_ajustado(c, f"Documento: {nf.get('cnpj', '')}", x + 4, ty - 20, max_w, 'Helvetica', 7)
        endereco = nf.get('endereco') or 'Endereço não informado no XML'
        self._texto_ajustado(c, endereco, x + 4, ty - 29, max_w, 'Helvetica', 7)
        c.setFont('Helvetica-Bold', 5.5)
        c.drawCentredString(
            x + (CW - c3w) / 2,
            y - h_mid + 3,
            "COMPROVANTE DE ENTREGA E ACEITE"
        )

        rx = x + CW - c3w + 5
        # Linhas independentes: número e valor nunca se sobrepõem.
        def fit(text, yy, font, size, width):
            self._texto_ajustado(c, text, rx, yy, width, font, size)

        fit(f"NF: {nf.get('nf', '')}", y - 10, 'Helvetica-Bold', 9, c3w - 10)
        fit(f"VALOR: {self._fmt_valor(nf.get('valor', '0'))}", y - 20, 'Helvetica-Bold', 8, c3w - 10)
        logo_ok = self.secondary_logo_path and os.path.exists(self.secondary_logo_path)
        w = c3w - (62 if logo_ok else 10)
        fit(f"SÉRIE: {nf.get('serie', '')}  Cod Cli: {nf.get('cod_cli') or '—'}", y - 31, 'Helvetica', 6.5, w)
        fit(f"Carga: {self.d.get('carregamento', '')}", y - 42, 'Helvetica', 7, w)
        if logo_ok:
            c.drawImage(self.secondary_logo_path, x + CW - 53, y - 43,
                        width=48, height=18, preserveAspectRatio=True, mask='auto')

        by = y - h_mid
        c.setFont("Helvetica", 6)
        c.drawString(x + 2, by - 8, "DATA DE RECEBIMENTO")
        c.drawCentredString(x + c1w / 2, by - 20, "_______/_______/_______")

        c.setFont("Helvetica", 6)
        c.drawString(
            x + c1w + 5, by - 8,
            "IDENTIFICAÇÃO E ASSINATURA DO CLIENTE / RECEBEDOR"
        )
        documento_x = x + CW - c3w - 105
        c.drawString(documento_x, by - 19, "RG / CPF:")
        c.line(x + c1w + 5, by - 21, documento_x - 10, by - 21)
        c.line(documento_x + 30, by - 21, x + CW - c3w - 5, by - 21)

        c.setFont("Helvetica-Bold", 6)
        c.drawString(x + CW - c3w + 5, by - 8, "Conferência")
        c.drawString(x + CW - 45, by - 8, "Volume")
        c.drawString(x + CW - 20, by - 8, "Item")

        c.rect(x + CW - c3w + 15, by - 22, 9, 9)
        c.rect(x + CW - 40, by - 22, 9, 9)
        c.rect(x + CW - 15, by - 22, 9, 9)

        return y - bh - ESPACO_BLOCOS

    def _assinaturas_finais(self, c, y):
        x = MAR_L
        y -= 25
        c.setFont('Helvetica', 8)
        c.setLineWidth(0.5)
        for inicio, fim, rotulo in (
            (0, 0.40, 'Assinatura do motorista'),
            (0.43, 0.81, 'Assinatura do responsável'),
            (0.84, 1, 'Data'),
        ):
            c.line(x + CW * inicio, y, x + CW * fim, y)
            c.drawCentredString(x + CW * (inicio + fim) / 2, y - 11, rotulo)

    @staticmethod
    def _fmt_valor(v):
        try:
            v2 = str(v).replace("R$", "").replace(" ", "").replace(".", "").replace(",", ".")
            return f"R$ {Decimal(v2):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except Exception:
            return str(v)


# ═══════════════════════════════════════════════════════════════
# INTERFACE
# ═══════════════════════════════════════════════════════════════
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'RomaneioFlow | {VERSAO}')
        self.geometry("1250x760")
        self.minsize(950, 650)
        self.configure(bg="#edf2f6")

        self.notas = []
        self.logo_var = tk.StringVar()
        self.secondary_logo_var = tk.StringVar()

        self.vg = {
            "motorista": tk.StringVar(),
            "placa": tk.StringVar(),
            "carregamento": tk.StringVar(),
        }

        self.status_var = tk.StringVar(value="Importe notas fiscais em XML.")
        self.config_path = Path(os.getenv('LOCALAPPDATA') or (Path.home()/'.config')) / 'GeradorRomaneios' / 'empresa.json'
        self.db_path = self.config_path.with_name("cadastros_v4.sqlite3")
        self._revision = 0
        self.db = self._load_db()
        self.perfil = self.db["empresas"].get(self.db["ativa"], {})
        self._build_ui()

    def _carregar_perfil(self):
        try:
            data=json.loads(self.config_path.read_text(encoding='utf-8'))
            if not isinstance(data,dict): raise ValueError('Perfil inválido')
            return {k:v for k,v in data.items() if isinstance(v,str)}
        except FileNotFoundError: return {}
        except Exception as e:
            messagebox.showwarning('Cadastro local',f'Não foi possível ler o cadastro salvo.\n{e}')
            return {}

    def _cadastro(self):
        win=tk.Toplevel(self); win.title('Cadastro da empresa'); win.geometry('650x470'); win.transient(self); win.grab_set()
        frame=ttk.Frame(win,padding=24); frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='Dados permanentes da empresa',style='Title.TLabel').pack(anchor='w',pady=(0,10))
        vars={}
        for k,label in [('razao','Nome / razão social *'),('documento','CNPJ / CPF'),('endereco','Endereço completo'),('telefone','Telefone'),('transportadora','Transportadora padrão')]:
            ttk.Label(frame,text=label).pack(anchor='w'); vars[k]=tk.StringVar(value=self.perfil.get(k,'')); ttk.Entry(frame,textvariable=vars[k]).pack(fill='x',pady=(2,8))
        logo=[self.perfil.get('logo','')]; status=tk.StringVar(value='Logo cadastrada' if logo[0] else 'Sem logotipo')
        def escolher():
            path=filedialog.askopenfilename(parent=win,filetypes=[('Imagens','*.png *.jpg *.jpeg *.webp')])
            if not path:return
            try:
                from PIL import Image
                if os.path.getsize(path)>10*1024*1024: raise ValueError('Imagem excede 10 MB')
                with Image.open(path) as im:
                    if im.width*im.height>25000000: raise ValueError('Imagem muito grande')
                    im.thumbnail((800,800)); buf=io.BytesIO(); im.convert('RGBA').save(buf,format='PNG')
                logo[0]=base64.b64encode(buf.getvalue()).decode('ascii'); status.set('Logo cadastrada')
            except Exception as e:messagebox.showerror('Logotipo',str(e),parent=win)
        row=ttk.Frame(frame); row.pack(fill='x',pady=5)
        ttk.Button(row,text='Escolher logo',command=escolher).pack(side='left')
        def remover():logo[0]='';status.set('Sem logotipo')
        ttk.Button(row,text='Remover',command=remover).pack(side='left',padx=6); ttk.Label(row,textvariable=status).pack(side='left')
        def salvar():
            d={k:v.get().strip() for k,v in vars.items()}; d['logo']=logo[0]
            if not d['razao']:messagebox.showwarning('Cadastro','Informe o nome da empresa.',parent=win);return
            try:
                novo = json.loads(json.dumps(self.db))
                key = uuid.uuid4().hex if getattr(self,'_nova_empresa',False) else (novo['ativa'] or uuid.uuid4().hex)
                novo['empresas'][key] = d; novo['ativa'] = key
                self._save_db(novo)
                self.perfil=d;self.empresa_var.set(d['razao']);win.destroy()
            except Exception as e:messagebox.showerror('Cadastro',str(e),parent=win)
        ttk.Button(frame,text='Salvar empresa',style='Accent.TButton',command=salvar).pack(anchor='e',pady=8)

    def _build_ui(self):
        style=ttk.Style(self); style.theme_use('clam')
        style.configure('.',font=('Segoe UI',10),background='#edf2f6',foreground='#18354a')
        style.configure('Title.TLabel',font=('Segoe UI',17,'bold'))
        style.configure('TButton',padding=(10,7),background='#ffffff')
        style.configure('Accent.TButton',background='#146c75',foreground='white',font=('Segoe UI',10,'bold'))
        style.map('Accent.TButton',background=[('active','#10535b')],foreground=[('active','white')])
        style.configure('Treeview',rowheight=29,background='white',fieldbackground='white')
        style.configure('Treeview.Heading',font=('Segoe UI',10,'bold'),background='#dce7ee',padding=7)
        style.map('Treeview',background=[('selected','#246b8b')],foreground=[('selected','white')])
        main=ttk.Frame(self,padding=20);main.pack(fill='both',expand=True)
        banner=tk.Frame(main,bg='#18354a',padx=18,pady=14);banner.pack(fill='x')
        tk.Label(banner,text='ROMANEIO  |  Gestão de entregas',bg='#18354a',fg='white',font=('Segoe UI',20,'bold')).pack(anchor='w')
        tk.Label(banner,text='Importe NF-e em XML • Organize sua carga • Gere comprovantes em PDF',bg='#18354a',fg='#c6dce7',font=('Segoe UI',10)).pack(anchor='w')
        row=ttk.Frame(main);row.pack(fill='x',pady=12)
        self.empresa_var=tk.StringVar(value=self.perfil.get('razao') or 'Nenhuma empresa cadastrada')
        ttk.Label(row,text='EMPRESA / REMETENTE').pack(side='left');ttk.Label(row,textvariable=self.empresa_var,font=('Segoe UI',11,'bold')).pack(side='left',padx=12)
        ttk.Button(row,text='Cadastros',style='Accent.TButton',command=self._cadastros).pack(side='right')
        ttk.Button(row,text='Empresas',command=self._empresas).pack(side='right')
        ttk.Button(row,text='Editar empresa',command=self._cadastro).pack(side='right',padx=5)
        top=ttk.LabelFrame(main,text='  Dados da carga  ',padding=12);top.pack(fill='x',pady=(0,12))
        self.combos = {}
        for i,(label,key) in enumerate([('Motorista','motorista'),('Placa','placa'),('Carregamento nº','carregamento')]):
            top.columnconfigure(i,weight=1)
            ttk.Label(top,text=label).grid(row=0,column=i,sticky='w',padx=6)
            if key in ('motorista','placa'):
                widget=ttk.Combobox(top,textvariable=self.vg[key],values=self.db['frota'][key])
                self.combos[key]=widget
            else: widget=ttk.Entry(top,textvariable=self.vg[key])
            widget.grid(row=1,column=i,sticky='ew',padx=6,pady=4)
        self.combos['motorista'].bind('<<ComboboxSelected>>',self._motorista_selecionado)
        self._refresh_combos(self)
        bar=ttk.Frame(main);bar.pack(fill='x',pady=(0,8))
        ttk.Button(bar,text='+ Importar XML',style='Accent.TButton',command=self._selecionar_nfs).pack(side='left')
        ttk.Button(bar,text='Selecionar pendentes',command=self._pendentes).pack(side='left',padx=6)
        ttk.Button(bar,text='Desmarcar',command=lambda:self.tree.selection_remove(*self.tree.selection())).pack(side='left')
        ttk.Button(bar,text='Remover',command=self._rm_nf).pack(side='right')
        ttk.Button(bar,text='Limpar lista',command=self._limpar).pack(side='right',padx=6)
        tools=ttk.Frame(main);tools.pack(fill='x',pady=(0,8))
        for label,cmd in [('↑ Subir',lambda:self._move(-1)),('↓ Descer',lambda:self._move(1)),('Ordenar por cliente',self._sort),('Prévia PDF',self._preview),('Exportar CSV',self._csv),('Histórico',self._history),('Backup',self._backup),('Restaurar',self._restore),('Sobre',self._about)]:
            ttk.Button(tools,text=label,command=cmd).pack(side='left',padx=2)
        table=ttk.Frame(main);table.pack(fill='both',expand=True)
        cols=('empresa','doc','nf','valor','serie','pedido','cidade','status')
        self.tree=ttk.Treeview(table,columns=cols,show='headings',selectmode='extended')
        for col,label,w in zip(cols,['Cliente / destinatário','CNPJ / CPF','NF','Valor','Série','Pedido','Cidade / bairro','Situação'],[220,140,75,100,55,95,165,160]):
            self.tree.heading(col,text=label);self.tree.column(col,width=w,minwidth=45,anchor='w')
        vs=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview);hs=ttk.Scrollbar(table,orient='horizontal',command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set);vs.pack(side='right',fill='y');hs.pack(side='bottom',fill='x');self.tree.pack(fill='both',expand=True)
        self.tree.tag_configure('gerada',foreground='#146b38');self.tree.bind('<<TreeviewSelect>>',lambda e:self._atualizar_status())
        bottom=ttk.Frame(main);bottom.pack(fill='x',pady=(12,0));ttk.Label(bottom,textvariable=self.status_var,wraplength=700).pack(side='left')
        ttk.Button(bottom,text='GERAR ROMANEIO PDF',style='Accent.TButton',command=self._gerar).pack(side='right')
        ttk.Label(main,text='Ctrl + clique para selecionar notas individuais • Cadastro salvo neste computador • XMLs não são armazenados pelo programa',font=('Segoe UI',9)).pack(anchor='w',pady=(8,0))

    def _connect(self):
        self.db_path.parent.mkdir(parents=True,exist_ok=True)
        return sqlite3.connect(self.db_path,timeout=10)

    def _load_db(self):
        from contextlib import closing
        with closing(self._connect()) as con, con:
            con.execute('CREATE TABLE IF NOT EXISTS estado (id INTEGER PRIMARY KEY CHECK(id=1), revisao INTEGER NOT NULL, dados TEXT NOT NULL)')
            row = con.execute('SELECT revisao,dados FROM estado WHERE id=1').fetchone()
            if row is None:
                old = self.config_path.with_name('cadastros_v3.json')
                if old.exists():
                    dados = json.loads(old.read_text(encoding='utf-8'))
                else:
                    perfil = self._carregar_perfil()
                    key = uuid.uuid4().hex if perfil else ''
                    dados = dict(empresas={key: perfil} if key else {}, ativa=key,
                                 frota={'motorista': [], 'placa': []}, historico=[])
                self._check_db(dados)
                con.execute('INSERT OR IGNORE INTO estado VALUES (1,1,?)', (json.dumps(dados, ensure_ascii=False),))
                row = con.execute('SELECT revisao,dados FROM estado WHERE id=1').fetchone()
        self._revision, payload = row
        dados = json.loads(payload)
        self._check_db(dados)
        return dados

    @staticmethod
    def _check_db(d):
        if not isinstance(d,dict) or not isinstance(d.get('empresas'),dict) or not isinstance(d.get('frota'),dict) or not isinstance(d.get('historico'),list): raise ValueError('Backup inválido')
        if d.get('ativa') not in d['empresas'] and d.get('ativa')!='': raise ValueError('Empresa ativa inválida')
        for p in d['empresas'].values():
            if not isinstance(p,dict) or not p.get('razao') or any(not isinstance(v,str) for v in p.values()): raise ValueError('Empresa inválida')
            if p.get('logo'):
                from PIL import Image
                with Image.open(io.BytesIO(base64.b64decode(p['logo'],validate=True))) as im: im.verify()
        for k in ('motorista','placa'):
            if not isinstance(d['frota'].get(k),list) or any(not isinstance(v,str) for v in d['frota'][k]): raise ValueError('Frota inválida')
        meta=d.get('frota_meta',{})
        if not isinstance(meta,dict):raise ValueError('Metadados da frota inválidos')
        for k,records in meta.items():
            if k not in ('motorista','placa') or not isinstance(records,dict):raise ValueError('Metadados inválidos')
            for n,m in records.items():
                if n not in d['frota'][k] or not isinstance(m,dict) or not isinstance(m.get('ativo',True),bool) or any(not isinstance(v,str) for a,v in m.items() if a!='ativo'):raise ValueError('Cadastro de frota inválido')
        for h in d['historico']:
            campos = ('data', 'empresa', 'motorista', 'placa', 'carga', 'arquivo')
            if (not isinstance(h, dict) or any(not isinstance(h.get(k), str) for k in campos)
                    or type(h.get('notas')) is not int or h['notas'] < 1):
                raise ValueError('Histórico inválido')

    def _save_db(self,d):
        from contextlib import closing
        self._check_db(d)
        payload=json.dumps(d,ensure_ascii=False)
        with closing(self._connect()) as con, con:
            con.execute('BEGIN IMMEDIATE')
            row=con.execute('SELECT revisao FROM estado WHERE id=1').fetchone()
            if (row[0] if row else 0)!=self._revision:
                raise RuntimeError('A base foi alterada em outra janela. Feche e reabra o programa antes de salvar.')
            rev=self._revision+1
            con.execute('INSERT OR REPLACE INTO estado VALUES (1,?,?)',(rev,payload))
        self._revision=rev; self.db=d

    @staticmethod
    def _meta(d,key):
        return d.setdefault('frota_meta',{}).setdefault(key,{})

    def _refresh_combos(self,w=None):
        for k,combo in getattr(self,'combos',{}).items():
            meta=self.db.get('frota_meta',{}).get(k,{})
            combo.configure(values=sorted((v for v in self.db['frota'][k] if meta.get(v,{}).get('ativo',True)),key=str.casefold))

    def _motorista_selecionado(self,event=None):
        nome=self.vg['motorista'].get()
        placa=self.db.get('frota_meta',{}).get('motorista',{}).get(nome,{}).get('placa','')
        if placa in self.combos['placa']['values']: self.vg['placa'].set(placa)
        else: self.vg['placa'].set('')

    @staticmethod
    def _placa(v):
        v=re.sub(r'[\s-]','',v.upper())
        if not re.fullmatch(r'[A-Z]{3}[0-9][A-Z0-9][0-9]{2}',v):
            raise ValueError('Informe uma placa brasileira válida (ABC1234 ou ABC1D23).')
        return v

    def _cadastros(self):
        win=tk.Toplevel(self); win.title('Central de cadastros'); win.geometry('850x530'); win.minsize(650,420); win.transient(self); win.grab_set()
        frame=ttk.Frame(win,padding=18); frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='Cadastros permanentes',style='Title.TLabel').pack(anchor='w')
        ttk.Label(frame,text='Gerencie sua frota antes de gerar os romaneios.').pack(anchor='w',pady=(0,12))
        tabs=ttk.Notebook(frame); tabs.pack(fill='both',expand=True)
        refreshers=[]
        for key,title in [('motorista','Motoristas'),('placa','Veículos')]:
            tab=ttk.Frame(tabs,padding=10); tabs.add(tab,text=title)
            cols=('nome','extra','cap','ativo')
            tree=ttk.Treeview(tab,columns=cols,show='headings',selectmode='browse')
            for c,label,width in zip(cols,('Nome' if key=='motorista' else 'Placa','Veículo padrão' if key=='motorista' else 'Modelo','Observação' if key=='motorista' else 'Capacidade','Situação'),(250,180,150,100)):
                tree.heading(c,text=label);tree.column(c,width=width)
            tree.pack(fill='both',expand=True)
            def refresh(key=key,tree=tree):
                tree.delete(*tree.get_children())
                meta=self.db.get('frota_meta',{}).get(key,{})
                for nome in sorted(self.db['frota'][key],key=str.casefold):
                    m=meta.get(nome,{})
                    tree.insert('','end',values=(nome,m.get('placa' if key=='motorista' else 'modelo',''),m.get('obs' if key=='motorista' else 'capacidade',''),'Ativo' if m.get('ativo',True) else 'Inativo'))
            refreshers.append(refresh);refresh()
            def editar(novo=False,key=key,tree=tree):
                if not novo and not tree.selection():return
                old='' if novo else str(tree.item(tree.selection()[0],'values')[0])
                m=self.db.get('frota_meta',{}).get(key,{}).get(old,{})
                dialog=tk.Toplevel(win);dialog.title('Novo cadastro' if novo else 'Editar cadastro');dialog.geometry('500x330');dialog.transient(win);dialog.grab_set()
                f=ttk.Frame(dialog,padding=20);f.pack(fill='both',expand=True)
                name=tk.StringVar(value=old);extra=tk.StringVar(value=m.get('placa' if key=='motorista' else 'modelo',''));cap=tk.StringVar(value=m.get('obs' if key=='motorista' else 'capacidade',''));active=tk.BooleanVar(value=m.get('ativo',True))
                for label,var in [('Nome do motorista' if key=='motorista' else 'Placa',name),('Veículo padrão' if key=='motorista' else 'Modelo',extra),('Observação' if key=='motorista' else 'Capacidade (ex.: 3 t)',cap)]:
                    ttk.Label(f,text=label).pack(anchor='w')
                    if var is extra and key=='motorista':
                        values=['']+list(self.combos['placa']['values']);
                        if extra.get() not in values: values.append(extra.get())
                        widget=ttk.Combobox(f,textvariable=var,values=values,state='readonly')
                    else:widget=ttk.Entry(f,textvariable=var)
                    widget.pack(fill='x',pady=(0,8))
                ttk.Checkbutton(f,text='Cadastro ativo',variable=active).pack(anchor='w')
                def save():
                    try:
                        n=name.get().strip();n=self._placa(n) if key=='placa' else n
                        if not n:raise ValueError('Preencha o nome.')
                        d=json.loads(json.dumps(self.db)); entries=d['frota'][key];meta=self._meta(d,key)
                        if any(v.casefold()==n.casefold() and v!=old for v in entries):raise ValueError('Cadastro já existente.')
                        if old:entries.remove(old);meta.pop(old,None)
                        entries.append(n);meta[n]={'ativo':active.get(),('placa' if key=='motorista' else 'modelo'):extra.get().strip(),('obs' if key=='motorista' else 'capacidade'):cap.get().strip()}
                        if key=='placa' and old:
                            for record in self._meta(d,'motorista').values():
                                if record.get('placa')==old:record['placa']=n if active.get() else ''
                        self._save_db(d);self._refresh_combos(self)
                        if self.vg[key].get()==old and old:self.vg[key].set(n if active.get() else '')
                        for r in refreshers:r()
                        dialog.destroy();win.grab_set()
                    except Exception as e:messagebox.showerror('Cadastro',str(e),parent=dialog)
                ttk.Button(f,text='Salvar cadastro',style='Accent.TButton',command=save).pack(anchor='e',pady=12)
                dialog.protocol('WM_DELETE_WINDOW',lambda:(dialog.destroy(),win.grab_set()))
            def excluir(key=key,tree=tree):
                if not tree.selection():return
                n=str(tree.item(tree.selection()[0],'values')[0])
                if not messagebox.askyesno('Excluir cadastro',f'Excluir {n}? Os romaneios antigos não serão alterados.',parent=win):return
                try:
                    d=json.loads(json.dumps(self.db));d['frota'][key].remove(n);self._meta(d,key).pop(n,None)
                    if key=='placa':
                        for m in self._meta(d,'motorista').values():
                            if m.get('placa')==n:m['placa']=''
                    self._save_db(d);self._refresh_combos(self)
                    if self.vg[key].get()==n:self.vg[key].set('')
                    for r in refreshers:r()
                except Exception as e:messagebox.showerror('Cadastro',str(e),parent=win)
            row=ttk.Frame(tab);row.pack(fill='x',pady=10)
            ttk.Button(row,text='+ Novo',style='Accent.TButton',command=lambda fn=editar:fn(True)).pack(side='left')
            ttk.Button(row,text='Editar / Inativar',command=editar).pack(side='left',padx=8)
            ttk.Button(row,text='Excluir',command=excluir).pack(side='left')
        ttk.Button(frame,text='Fechar',command=win.destroy).pack(anchor='e',pady=(10,0))

    def _empresas(self):
        win=tk.Toplevel(self);win.title('Empresas cadastradas');win.geometry('560x340');win.transient(self)
        keys=list(self.db['empresas']); box=tk.Listbox(win,font=('Segoe UI',12));box.pack(fill='both',expand=True,padx=16,pady=16)
        for k in keys: box.insert('end',self.db['empresas'][k]['razao'])
        def ativar():
            if not box.curselection():return
            d=json.loads(json.dumps(self.db));d['ativa']=keys[box.curselection()[0]];self._save_db(d);self.perfil=d['empresas'][d['ativa']];self.empresa_var.set(self.perfil['razao']);win.destroy()
        def nova():
            win.destroy();perfil=self.perfil;self.perfil={};self._nova_empresa=True;self._cadastro();
            # O cadastro é modal: restaura a seleção anterior se cancelado.
            dialogs=[w for w in self.winfo_children() if isinstance(w,tk.Toplevel)]
            if dialogs:self.wait_window(dialogs[-1])
            self._nova_empresa=False;self.perfil=self.db['empresas'].get(self.db['ativa'],perfil)
        def excluir():
            if not box.curselection():return
            key=keys[box.curselection()[0]]
            if not messagebox.askyesno('Excluir empresa','Excluir o cadastro? O histórico será preservado.',parent=win):return
            try:
                d=json.loads(json.dumps(self.db));del d['empresas'][key]
                if d['ativa']==key:d['ativa']=next(iter(d['empresas']),'')
                self._save_db(d);self.perfil=d['empresas'].get(d['ativa'],{});self.empresa_var.set(self.perfil.get('razao') or 'Nenhuma empresa cadastrada');win.destroy()
            except Exception as e:messagebox.showerror('Empresa',str(e),parent=win)
        row=ttk.Frame(win);row.pack(pady=8);ttk.Button(row,text='Ativar selecionada',command=ativar).pack(side='left');ttk.Button(row,text='Nova empresa',command=nova).pack(side='left',padx=8);ttk.Button(row,text='Excluir',command=excluir).pack(side='left')

    def _move(self,direction):
        selected=set(self.tree.selection()); ids=list(self.tree.get_children()); indices=range(len(ids)) if direction<0 else range(len(ids)-1,-1,-1)
        for i in indices:
            j=i+direction
            if ids[i] in selected and 0<=j<len(ids) and ids[j] not in selected:
                ids[i],ids[j]=ids[j],ids[i];self.notas[i],self.notas[j]=self.notas[j],self.notas[i]
        for i,item in enumerate(ids):self.tree.move(item,'',i)

    def _sort(self):
        pairs=sorted(zip(self.tree.get_children(),self.notas),key=lambda p:(p[1]['empresa'].casefold(),int(p[1]['nf'])))
        self.notas=[n for _,n in pairs]
        for i,(item,_) in enumerate(pairs):self.tree.move(item,'',i)

    def _open(self,path):
        path = Path(path)
        for resolver in (False, True):
            if resolver:
                path = path.resolve()
            if not path.is_absolute() or path.suffix.lower() != '.pdf':
                raise ValueError('Selecione um PDF local existente.')
            if os.name == 'nt':
                from ctypes import windll
                if path.drive.startswith('\\\\') or windll.kernel32.GetDriveTypeW(str(path.anchor)) == 4:
                    raise ValueError('Selecione um PDF em uma unidade local.')
        if not path.is_file():
            raise ValueError('Selecione um PDF local existente.')
        with path.open('rb') as arquivo:
            if arquivo.read(5) != b'%PDF-':
                raise ValueError('O arquivo não tem um cabeçalho PDF válido.')
        if os.name == 'nt':
            os.startfile(path)
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(path)])

    def _preview(self):
        if not self._validar():return
        try:
            # Prévia escolhida pelo usuário, sem registrar geração.
            path=filedialog.asksaveasfilename(title='Salvar prévia para conferência',initialfile='PREVIA_ROMANEIO.pdf',defaultextension='.pdf',filetypes=[('PDF','*.pdf')])
            if not path:return
            selecionadas = set(self.tree.selection())
            notas = [self.notas[self.tree.index(i)] for i in self.tree.get_children() if i in selecionadas]
            RomaneioGenerator({**self.perfil,**{k:v.get().strip() for k,v in self.vg.items()},'previa':True},notas,path).gerar();self._open(path)
        except Exception as e:messagebox.showerror('Prévia',str(e))

    def _csv(self):
        selecionadas = set(self.tree.selection())
        notas = [self.notas[self.tree.index(i)] for i in self.tree.get_children() if i in selecionadas]
        if not notas:messagebox.showwarning('Exportação','Selecione as notas.');return
        path=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV para Excel','*.csv')])
        if not path:return
        def safe(v):
            v=str(v);return "'"+v if v.lstrip().startswith(('=','+','-','@')) else v
        try:
            with open(path,'w',encoding='utf-8-sig',newline='') as f:
                w=csv.writer(f,delimiter=';');w.writerow(['Cliente','CNPJ/CPF','NF','Série','Valor','Pedido','Endereço'])
                for n in notas:w.writerow([safe(n.get(k,'')) for k in ('empresa','cnpj','nf','serie','valor','pedido','endereco')])
        except Exception as e:messagebox.showerror('Exportação',str(e))

    def _history(self):
        win=tk.Toplevel(self);win.title('Histórico local de romaneios');win.geometry('1000x420');win.transient(self)
        cols=('data','empresa','motorista','placa','carga','notas'); tree=ttk.Treeview(win,columns=cols,show='headings');tree.pack(fill='both',expand=True,padx=10,pady=10)
        for k in cols:tree.heading(k,text=k.title());tree.column(k,width=145)
        records=list(reversed(self.db['historico']))
        for i,h in enumerate(records):tree.insert('','end',iid=str(i),values=[h[k] for k in cols])
        def abrir():
            if not tree.selection():return
            try:self._open(records[int(tree.selection()[0])]['arquivo'])
            except Exception as e:messagebox.showerror('Histórico',str(e),parent=win)
        ttk.Button(win,text='Abrir PDF selecionado',command=abrir).pack(pady=8)

    def _backup(self):
        path=filedialog.asksaveasfilename(defaultextension='.json',initialfile='backup_romaneios.json',filetypes=[('Backup JSON','*.json')])
        if path:
            try:Path(path).write_text(json.dumps(self.db,ensure_ascii=False),encoding='utf-8');messagebox.showinfo('Backup','Backup salvo. Guarde em local seguro; contém dados cadastrais.')
            except Exception as e:messagebox.showerror('Backup',str(e))

    def _restore(self):
        path=filedialog.askopenfilename(filetypes=[('Backup JSON','*.json')]);
        if not path:return
        try:
            if os.path.getsize(path)>50*1024*1024:raise ValueError('Backup excede 50 MB')
            d=json.loads(Path(path).read_text(encoding='utf-8'));self._check_db(d)
            if not messagebox.askyesno('Restaurar','Substituir os cadastros e histórico atuais? Os PDFs não serão alterados.'):return
            self._save_db(d);self.perfil=d['empresas'].get(d['ativa'],{});self.empresa_var.set(self.perfil.get('razao') or 'Nenhuma empresa cadastrada');self._refresh_combos(self)
        except Exception as e:messagebox.showerror('Restaurar',str(e))

    def _about(self):
        messagebox.showinfo(
            'Sobre',
            f'RomaneioFlow {VERSAO}\n'
            'Aplicativo independente de gestão de entregas.\n'
            'Dados processados localmente.\n'
            'Idealização e desenvolvimento por Igor Santos.\n'
            'Não substitui documentos fiscais oficiais.'
        )

    def _selecionar_nfs(self):
        paths = filedialog.askopenfilenames(
            title="Selecione um ou vários XMLs de NF-e",
            filetypes=[("XML de NF-e", "*.xml")]
        )
        if not paths:
            return

        adicionadas = 0
        duplicadas = 0
        erros = []

        for path in paths:
            try:
                nf = XmlNFeParser.parse(path)

                def identity(n):
                    return (n.get('emitente'), str(n.get('nf', '')).lstrip('0'),
                            str(n.get('serie', '')).lstrip('0'))
                duplicate = any(
                    (nf.get('chave') and nf['chave'] == n.get('chave')) or
                    (nf.get('emitente') and identity(nf) == identity(n)
                     and not (nf.get('chave') and n.get('chave')))
                    for n in self.notas
                )
                if duplicate:
                    duplicadas += 1
                    continue

                self.notas.append(nf)
                self.tree.insert(
                    "", tk.END,
                    values=(
                        nf["empresa"],
                        nf["cnpj"],
                        nf["nf"],
                        self._fmt_valor(nf["valor"]),
                        nf["serie"],
                        nf["pedido"] or "—",
                        " / ".join(filter(None,[nf["cidade"],nf["bairro"]])),
                        "Pendente",
                    )
                )
                adicionadas += 1

            except Exception as e:
                erros.append(f"{os.path.basename(path)}: {e}")

        self.status_var.set(
            f"{len(self.notas)} nota(s) na lista. {adicionadas} nova(s) adicionada(s). {duplicadas} duplicada(s) ignorada(s)."
        )

        if erros:
            messagebox.showwarning(
                "Algumas notas não foram lidas",
                "\n\n".join(erros)
            )

    def _atualizar_status(self):
        pendentes = sum(not n.get('gerada') for n in self.notas)
        selecionadas=[self.notas[self.tree.index(i)] for i in self.tree.selection()]
        total=sum((Decimal(n['valor'].replace('.','').replace(',','.')) for n in selecionadas),Decimal(0))
        valor=format(total,',.2f').replace(',','X').replace('.',',').replace('X','.')
        self.status_var.set(f'{len(self.notas)} notas | {pendentes} pendentes | {len(selecionadas)} selecionadas | R$ {valor}')

    def _pendentes(self):
        self.tree.selection_set([i for i in self.tree.get_children() if not self.notas[self.tree.index(i)].get('gerada')])
        self._atualizar_status()

    def _rm_nf(self):
        selected = self.tree.selection()
        if not selected:
            return

        # Remove de trás para frente para preservar os índices.
        indices = sorted((self.tree.index(item) for item in selected), reverse=True)
        for idx in indices:
            self.notas.pop(idx)

        for item in selected:
            self.tree.delete(item)

        self.status_var.set(f"{len(self.notas)} nota(s) na lista.")

    def _limpar(self):
        if self.notas and not messagebox.askyesno("Limpar lista", "Remover todas as notas desta sessão?"): return
        self.notas.clear()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.status_var.set("Lista limpa. Selecione os XMLs novamente.")

    @staticmethod
    def _fmt_valor(v):
        try:
            v2 = str(v).replace("R$", "").replace(" ", "").replace(".", "").replace(",", ".")
            return f"R$ {Decimal(v2):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except Exception:
            return str(v)

    def _validar(self):
        if not self.perfil.get("razao"):
            messagebox.showwarning("Empresa", "Cadastre a empresa remetente antes de gerar."); self._cadastro(); return False
        faltantes = []
        for key, nome in [
            ("motorista", "Motorista"),
            ("placa", "Placa"),
            ("carregamento", "Carregamento"),
        ]:
            if not self.vg[key].get().strip():
                faltantes.append(nome)

        if faltantes:
            messagebox.showwarning(
                "Preenchimento obrigatório",
                "Informe somente estes campos:\n\n• " + "\n• ".join(faltantes)
            )
            return False

        try:
            self.vg['placa'].set(self._placa(self.vg['placa'].get()))
            for k in ('motorista','placa'):
                val=self.vg[k].get().strip()
                match=next((v for v in self.db['frota'][k] if v.casefold()==val.casefold()),val)
                if not self.db.get('frota_meta',{}).get(k,{}).get(match,{}).get('ativo',True):raise ValueError(f'Cadastro inativo: {match}')
                self.vg[k].set(match)
        except ValueError as e:
            messagebox.showwarning('Dados da carga',str(e));return False

        if not self.tree.selection():
            messagebox.showwarning(
                "Nenhuma NF",
                "Marque na lista as notas que entrarão neste romaneio."
            )
            return False

        return True

    def _gerar(self):
        if not self._validar():
            return

        selecionadas = set(self.tree.selection())
        itens = [i for i in self.tree.get_children() if i in selecionadas]
        notas = [self.notas[self.tree.index(i)] for i in itens]
        if any(n.get('gerada') for n in notas):
            if not messagebox.askyesno('Notas já geradas', 'Há notas já incluídas em outro romaneio. Deseja gerar novamente?'):
                return
        mot = self.vg["motorista"].get().strip() or "ROMANEIO"
        nome = re.sub(r'[^\w-]+', '_', mot)
        carga = re.sub(r'[^\w-]+', '_', self.vg['carregamento'].get())

        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            initialfile=f"ROMANEIO_{nome}_{carga}.pdf",
            filetypes=[("PDF", "*.pdf")]
        )
        if not path:
            return

        dados = {**self.perfil, **{k: v.get().strip() for k, v in self.vg.items()}}

        try:
            gen = RomaneioGenerator(
                dados,
                notas,
                path,
                None,
                None
            )
            gen.gerar()
            try:
                novo=json.loads(json.dumps(self.db))
                for k in ('motorista','placa'):
                    if dados[k] not in novo['frota'][k]: novo['frota'][k].append(dados[k])
                novo['historico'].append(dict(data=datetime.now().isoformat(timespec='seconds'),empresa=dados['razao'],motorista=dados['motorista'],placa=dados['placa'],carga=dados['carregamento'],notas=len(notas),arquivo=str(Path(path).resolve())))
                self._save_db(novo)
                for widget in self.winfo_children():
                    self._refresh_combos(widget)
            except Exception as e:
                messagebox.showwarning('Cadastro local',f'PDF salvo, mas não foi possível atualizar o histórico: {e}')
            for item, nf in zip(itens, notas):
                nf['gerada'] = True
                self.tree.set(item, 'status', f"{dados['motorista']} / {dados['carregamento']}")
                self.tree.item(item, tags=('gerada',))
            self.tree.selection_remove(*itens)
            self._atualizar_status()

            abrir = messagebox.askyesno(
                "Sucesso — abrir PDF?",
                f"Romaneio gerado com sucesso!\n\n"
                f"Notas: {len(notas)}\n"
                f"Motorista: {dados['motorista']}\n"
                f"Placa: {dados['placa']}\n"
                f"Carregamento: {dados['carregamento']}\n\n"
                f"Arquivo:\n{path}\n\nAbrir para imprimir?"
            )
            if abrir:
                try:
                    self._open(str(Path(path).absolute()))
                except (OSError, ValueError) as e:
                    messagebox.showwarning("PDF salvo", f"Abra manualmente: {path}\n{e}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao gerar PDF:\n{e}")


if __name__ == "__main__":
    try:
        app = App()
        app.mainloop()
    except Exception as e:
        import traceback
        erro = traceback.format_exc()
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "Erro ao iniciar o Gerador de Romaneio",
                f"{e}\n\nDetalhes técnicos:\n{erro}"
            )
            root.destroy()
        except Exception:
            print(erro)
        # A mensagem de erro já foi exibida.

