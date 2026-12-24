import base64
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock
from xml.etree import ElementTree
import zipfile

from defusedxml.common import DTDForbidden
from pypdf import PdfReader
from reportlab.pdfgen import canvas

import RomaneioFlow as app


def chave(nf):
    base = f"352612{'0' * 14}55001{nf:09d}100000001"
    return base + app.digito_verificador(base)


def xml_nfe(nf=1, modelo="55"):
    return f"""<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe>
    <infNFe Id="NFe{chave(nf)}">
      <ide><mod>{modelo}</mod><nNF>{nf}</nNF><serie>1</serie></ide>
      <emit><CNPJ>00000000000000</CNPJ></emit>
      <dest><xNome>Cliente de Demonstração {nf:02}</xNome><CNPJ>00000000000001</CNPJ>
        <enderDest><xLgr>Rua do Destinatário</xLgr><xMun>Cidade de Teste</xMun></enderDest>
      </dest>
      <entrega><xLgr>Rua de Entrega</xLgr><nro>42</nro><xBairro>Centro</xBairro>
        <xMun>Cidade de Teste</xMun><UF>SP</UF></entrega>
      <det nItem="1"><prod><xProd>Produto fictício</xProd><xPed>P-101</xPed></prod></det>
      <total><ICMSTot><vNF>105.50</vNF></ICMSTot></total>
      <transp><vol><qVol>2</qVol></vol><vol><qVol>3</qVol></vol></transp>
    </infNFe></NFe></nfeProc>""".encode("utf-8")


class LeituraFiscalTests(unittest.TestCase):
    def test_xml_prioriza_endereco_de_entrega_e_soma_volumes(self):
        nota, = app.ler_xml_bytes(xml_nfe())
        self.assertEqual(nota["localizacao"]["logradouro"], "Rua de Entrega")
        self.assertEqual(nota["volumes"], 5)
        self.assertEqual(nota["pedido"], "P-101")

    def test_modelo_divergente_e_xml_com_dtd(self):
        with self.assertRaisesRegex(ValueError, "Modelo no XML"):
            app.ler_xml_bytes(xml_nfe(modelo="65"))
        with self.assertRaises(DTDForbidden):
            app.ler_xml_bytes(b"<!DOCTYPE NFe><NFe/>")
        with self.assertRaisesRegex(ValueError, "5 MB"):
            app.ler_xml_bytes(b" " * (app.MAX_XML_BYTES + 1))

    def test_pdf_com_chave_e_pdf_ilegivel(self):
        pdf = io.BytesIO()
        documento = canvas.Canvas(pdf)
        documento.drawString(36, 750, chave(3))
        documento.save()
        self.assertEqual(app.chave_de_pdf(pdf.getvalue()), chave(3))
        with self.assertRaises(ValueError):
            app.chave_de_pdf(b"%PDF-1.4\n")

    def test_consulta_online_simulada_lida_com_resposta_sem_xml(self):
        resposta = Mock(status=200)
        opener = Mock()
        opener.open.return_value.__enter__ = Mock(return_value=resposta)
        opener.open.return_value.__exit__ = Mock(return_value=False)
        payload = {"status": "ok", "tipo": "nfe", "chave": chave(1)}
        resposta.read.return_value = json.dumps(payload).encode()
        with self.assertRaisesRegex(app.ConsultaErro, "sem dados XML"):
            app.consulta_online(chave(1), opener=opener)
        payload["xml_base64"] = base64.b64encode(xml_nfe()).decode()
        resposta.read.return_value = json.dumps(payload).encode()
        self.assertEqual(app.consulta_online(chave(1), opener=opener)["fonte"], "Consulta DANFE")
        request = opener.open.call_args.args[0]
        self.assertEqual(json.loads(request.data), {"chave": chave(1), "format": "json"})


class FluxoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.consulta = Mock()
        self.flow = app.FlowV3(Path(tmp.name), consultar=self.consulta)
        self.addCleanup(self.flow.db.close)
        self.destino = {"motorista": "Motorista Fictício", "placa": "ABC1D23", "carregamento": "DEMO-01"}

    def importar(self, numero):
        xml = base64.b64encode(xml_nfe(numero)).decode()
        return self.flow.act("import", {"xml": xml, "adicionar": True})

    def test_consulta_desativada_na_primeira_execucao(self):
        self.flow.act("scan", {"chave": chave(1)})
        self.assertFalse(self.flow.state["config"]["online"])
        self.assertNotEqual(self.flow.state["notas"][chave(1)].get("consulta"), "fila")
        self.consulta.assert_not_called()

    def test_emissao_em_duas_paginas_com_copia_no_historico(self):
        for nf in range(1, 10):
            self.importar(nf)
        pdf = self.flow.act("pdf", {"destino": self.destino})
        self.assertEqual(len(PdfReader(io.BytesIO(pdf)).pages), 2)
        historico = self.flow.act("history", {})
        self.assertEqual(len(historico["alocacoes"]), 9)
        emissao, = historico["emissoes"]
        self.assertEqual(self.flow.act("pdf-history", {"id": emissao["id"]}), pdf)

    def test_reserva_evita_reutilizacao_em_outro_rascunho(self):
        self.importar(1)
        self.flow.act("draft/new", {"dados": self.destino})
        self.assertTrue(self.importar(1)["bloqueadas"])
        with self.assertRaisesRegex(ValueError, "outro rascunho"):
            self.flow.act("scan", {"chave": chave(1)})

    def test_falha_de_gravacao_descarta_emissao_e_permite_tentar_de_novo(self):
        self.importar(1)
        self.flow.db.execute(
            "CREATE TEMP TRIGGER falha_ao_gravar BEFORE INSERT ON pdfs "
            "BEGIN SELECT RAISE(ABORT, 'falha simulada'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.flow.act("pdf", {"destino": self.destino})
        for chave_estado in ("emissoes", "alocacoes", "historico", "motoristas"):
            self.assertFalse(self.flow.state[chave_estado])
        self.assertIsNone(self.flow.pending_pdf)
        self.flow.db.execute("DROP TRIGGER falha_ao_gravar")
        self.assertTrue(self.flow.act("pdf", {"destino": self.destino}).startswith(b"%PDF-"))

    def test_backup_restaura_pdf_e_desativa_consulta(self):
        self.importar(1)
        original = self.flow.act("pdf", {"destino": self.destino})
        self.flow.act("config", {"online": True})
        copia = self.flow.act("backup", {})
        self.flow.act("clear", {})
        self.flow.restore(copia)
        emissao, = self.flow.act("history", {})["emissoes"]
        self.assertEqual(self.flow.act("pdf-history", {"id": emissao["id"]}), original)
        self.assertFalse(self.flow.state["config"]["online"])
        self.assertIn(chave(1), self.flow.state["notas"])

    def test_exportacao_xlsx_com_quatro_abas(self):
        self.importar(1)
        with zipfile.ZipFile(io.BytesIO(self.flow.act("export", {}))) as arquivo:
            wb = ElementTree.fromstring(arquivo.read("xl/workbook.xml"))
            self.assertEqual([n.get("name") for n in wb.findall(".//{*}sheet")],
                             ["Romaneio", "Alocacoes", "Historico", "Emissoes"])
            self.assertIn(chave(1), arquivo.read("xl/worksheets/sheet1.xml").decode())
