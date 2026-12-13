import csv
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from defusedxml.common import DTDForbidden
from pypdf import PdfReader


SOURCE = Path(__file__).resolve().parents[1] / 'Gerador_de_Romaneios.pyw'
loader = importlib.machinery.SourceFileLoader('romaneioflow', str(SOURCE))
spec = importlib.util.spec_from_loader(loader.name, loader)
romaneio = importlib.util.module_from_spec(spec)
loader.exec_module(romaneio)


def nfe(numero=1, *, modelo='55', valor='1234.50', nome='Destinatário fictício',
        documento='<CNPJ>00000000000000</CNPJ>', chave=True, processada=True):
    identificador = f' Id="NFe{numero:044d}"' if chave else ''
    nota = f'''<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><infNFe{identificador}>
        <ide><mod>{modelo}</mod><nNF>{numero}</nNF><serie>1</serie></ide>
        <emit><CNPJ>00000000000001</CNPJ></emit>
        <dest><xNome>{nome}</xNome>{documento}<enderDest>
          <xLgr>Rua de Teste</xLgr><nro>10</nro><xMun>Cidade de Teste</xMun><UF>CE</UF>
        </enderDest></dest>
        <det><prod><xPed>SIMULADO-01</xPed></prod></det>
        <det><prod><xPed>SIMULADO-01</xPed></prod></det>
        <total><ICMSTot><vNF>{valor}</vNF></ICMSTot></total>
        <infAdic><infCpl>Código do cliente: 1234</infCpl></infAdic>
        </infNFe></NFe>'''
    return f'<nfeProc>{nota}</nfeProc>' if processada else nota


def buttons(window, label):
    found = []
    for widget in window.winfo_children():
        if isinstance(widget, romaneio.ttk.Button) and widget.cget('text') == label:
            found.append(widget)
        found.extend(buttons(widget, label))
    return found


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def write(self, text, name='nota.xml'):
        path = self.folder / name
        path.write_text(text, encoding='utf-8')
        return path

    def parse(self, text):
        return romaneio.XmlNFeParser.parse(self.write(text))


class XmlTests(WorkspaceTest):
    def test_extracao_nf_e_processada(self):
        nota = self.parse(nfe())
        self.assertEqual(nota['empresa'], 'Destinatário fictício')
        self.assertEqual(nota['cnpj'], '00.000.000/0000-00')
        self.assertEqual(nota['valor'], '1.234,50')
        self.assertEqual(nota['pedido'], 'SIMULADO-01')
        self.assertEqual(nota['cod_cli'], '1234')
        self.assertIn('Cidade de Teste - CE', nota['endereco'])

    def test_nf_e_avulsa_e_documento_estrangeiro(self):
        nota = self.parse(nfe(documento='<idEstrangeiro>00000000000</idEstrangeiro>', processada=False))
        self.assertEqual(nota['cnpj'], '00000000000')

    def test_nfce_e_destinatario_ausente(self):
        with self.assertRaisesRegex(ValueError, 'modelo 55'):
            self.parse(nfe(modelo='65'))
        with self.assertRaisesRegex(ValueError, 'Destinatário'):
            self.parse(nfe(documento=''))

    def test_valores_invalidos(self):
        for valor in ('NaN', '1e5', '-1', '1.234', '1,20', ''):
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                self.parse(nfe(valor=valor))

    def test_extensao_pdf_rejeitada(self):
        with self.assertRaisesRegex(ValueError, 'Somente arquivos XML'):
            romaneio.XmlNFeParser.parse(self.write(nfe(), 'nota.pdf'))

    def test_xml_invalido_ou_fora_do_envelope(self):
        with self.assertRaises(romaneio.SafeET.ParseError):
            self.parse('<NFe>')
        with self.assertRaisesRegex(ValueError, 'avulsa ou processada'):
            self.parse('<outro>' + nfe(processada=False) + '</outro>')

    def test_multiplas_nf_e_rejeitadas(self):
        with self.assertRaisesRegex(ValueError, 'exatamente uma'):
            self.parse('<nfeProc>' + nfe(1, processada=False) + nfe(2, processada=False) + '</nfeProc>')

    def test_dtd_bloqueado(self):
        with self.assertRaises(DTDForbidden):
            self.parse('<!DOCTYPE NFe><NFe/>')

    def test_limite_de_tamanho_do_xml(self):
        path = self.folder / 'acima-do-limite.xml'
        with path.open('wb') as stream:
            stream.truncate(20 * 1024 * 1024 + 1)
        with self.assertRaisesRegex(ValueError, '20 MB'):
            romaneio.XmlNFeParser.parse(path)


class PdfTests(WorkspaceTest):
    def test_pdf_17_notas_em_tres_paginas(self):
        notas = [self.parse(nfe(numero, nome='Cliente fictício ' + 'W' * 400)) for numero in range(1, 18)]
        path = self.folder / 'romaneio.pdf'
        dados = {'razao': 'Remetente fictício', 'carregamento': 'C' * 1000,
                 'motorista': 'Motorista Teste', 'placa': 'ABC1D23'}
        romaneio.RomaneioGenerator(dados, notas, path).gerar()
        pages = PdfReader(path).pages
        self.assertEqual(len(pages), 3)
        for index, page in enumerate(pages, start=1):
            with self.subTest(page=index):
                content = page.extract_text()
                self.assertIn(f'Página {index}/3', content)
                self.assertIn('Relatório de Fechamento de Carga', content)
                self.assertIn('Remetente fictício', content)
                self.assertIn('Motorista Teste', content)
                self.assertIn('ABC1D23', content)
                self.assertIn('R$ 20.986,50', content)
                self.assertEqual(content.count('COMPROVANTE DE ENTREGA E ACEITE'), 8 if index <= 2 else 1)
                self.assertNotIn('PRÉVIA', content)
        self.assertIn('NF: 17', pages[-1].extract_text())
        self.assertIn('...', pages[0].extract_text())

    def test_falha_na_geracao_preserva_pdf_anterior(self):
        arquivo = self.folder / 'romaneio.pdf'
        nota = self.parse(nfe())
        gerador = romaneio.RomaneioGenerator({}, [nota], arquivo)
        gerador.gerar()
        anterior = arquivo.read_bytes()
        with patch.object(gerador, '_pagina', side_effect=OSError('Falha simulada')):
            with self.assertRaises(OSError):
                gerador.gerar()
        self.assertEqual(arquivo.read_bytes(), anterior)

    def test_saida_deve_ser_pdf(self):
        with self.assertRaisesRegex(ValueError, 'extensão .pdf'):
            romaneio.RomaneioGenerator({}, [self.parse(nfe())], self.folder / 'arquivo.txt').gerar()


class AppTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        environment = patch.dict(os.environ, {'LOCALAPPDATA': str(self.folder)})
        environment.start()
        self.addCleanup(environment.stop)
        for name in ('showwarning', 'showerror', 'showinfo', 'askyesno'):
            dialog = patch.object(romaneio.messagebox, name, return_value=False)
            unexpected = dialog.start()
            self.addCleanup(dialog.stop)
            self.addCleanup(unexpected.assert_not_called)

    def open_app(self):
        app = romaneio.App()
        self.addCleanup(app.destroy)
        app.withdraw()
        return app

    def test_migracao_perfil_legado(self):
        pasta = self.folder / 'GeradorRomaneios'
        pasta.mkdir()
        perfil = pasta / 'empresa.json'
        perfil.write_text(json.dumps({'razao': 'Remetente fictício'}), encoding='utf-8')
        primeiro = self.open_app()
        self.assertEqual(primeiro.perfil['razao'], 'Remetente fictício')
        perfil.write_text('arquivo legado inválido', encoding='utf-8')
        with patch.object(romaneio.messagebox, 'showwarning') as aviso:
            self.assertEqual(self.open_app().perfil, primeiro.perfil)
            aviso.assert_not_called()

    def test_migracao_cadastros_v3(self):
        pasta = self.folder / 'GeradorRomaneios'
        pasta.mkdir()
        dados = {'empresas': {'teste': {'razao': 'Remetente fictício'}}, 'ativa': 'teste',
                 'frota': {'motorista': ['Motorista Teste'], 'placa': ['ABC1234']}, 'historico': []}
        (pasta / 'cadastros_v3.json').write_text(json.dumps(dados), encoding='utf-8')
        self.assertEqual(self.open_app().db, dados)

    def test_concorrencia_preserva_dados(self):
        primeiro, segundo = self.open_app(), self.open_app()
        dados = json.loads(json.dumps(primeiro.db))
        dados['frota']['placa'].append('ABC1234')
        primeiro._save_db(dados)
        with self.assertRaisesRegex(RuntimeError, 'outra janela'):
            segundo._save_db(segundo.db)
        self.assertEqual(self.open_app().db['frota']['placa'], ['ABC1234'])

    def test_cadastro_empresa_por_botoes(self):
        app = self.open_app()
        buttons(app, 'Editar empresa')[0].invoke()
        janela = next(widget for widget in app.winfo_children() if isinstance(widget, tk.Toplevel))
        frame = janela.winfo_children()[0]
        nome = next(widget for widget in frame.winfo_children() if isinstance(widget, romaneio.ttk.Entry))
        nome.insert(0, 'Remetente fictício')
        buttons(janela, 'Salvar empresa')[0].invoke()
        self.assertEqual(self.open_app().perfil['razao'], 'Remetente fictício')

    def test_placas_e_veiculo_padrao(self):
        app = self.open_app()
        self.assertEqual(app._placa('abc-1234'), 'ABC1234')
        self.assertEqual(app._placa('abc1d23'), 'ABC1D23')
        with self.assertRaises(ValueError):
            app._placa('AAA-AAAA')
        dados = app.db
        dados['frota'] = {'motorista': ['Motorista Teste'], 'placa': ['ABC1D23']}
        app._meta(dados, 'motorista')['Motorista Teste'] = {'placa': 'ABC1D23', 'ativo': True}
        app._save_db(dados)
        app._refresh_combos()
        app.vg['motorista'].set('Motorista Teste')
        app._motorista_selecionado()
        self.assertEqual(app.vg['placa'].get(), 'ABC1D23')

    def test_importacao_de_1000_xmls_pela_interface(self):
        app = self.open_app()
        paths = [str(self.write(nfe(numero), f'{numero}.xml')) for numero in range(1, 1001)]
        with patch.object(romaneio.filedialog, 'askopenfilenames', return_value=(*paths, paths[0])):
            buttons(app, '+ Importar XML')[0].invoke()
        self.assertEqual(len(app.tree.get_children()), 1000)
        self.assertEqual(len(app.notas), 1000)
        self.assertIn('1 duplicada', app.status_var.get())

    def test_duplicidade_sem_chave_e_ordem_numerica(self):
        app = self.open_app()
        entradas = [self.write(nfe(10), 'dez.xml'), self.write(nfe(2), 'dois.xml'),
                    self.write(nfe(2, chave=False), 'duplicada.xml')]
        with patch.object(romaneio.filedialog, 'askopenfilenames', return_value=entradas):
            buttons(app, '+ Importar XML')[0].invoke()
        buttons(app, 'Ordenar por cliente')[0].invoke()
        self.assertEqual([nota['nf'] for nota in app.notas], ['2', '10'])
        first = app.tree.get_children()[0]
        app.tree.selection_set(first)
        buttons(app, '↓ Descer')[0].invoke()
        self.assertEqual([nota['nf'] for nota in app.notas], ['10', '2'])
        buttons(app, 'Remover')[0].invoke()
        self.assertEqual([nota['nf'] for nota in app.notas], ['10'])

    def test_previa_geracao_csv_e_historico(self):
        app = self.open_app()
        app.perfil = {'razao': 'Remetente fictício'}
        nota = self.write(nfe(nome='=1+1'))
        for key, value in {'motorista': 'Motorista Teste', 'placa': 'ABC1234', 'carregamento': 'TESTE'}.items():
            app.vg[key].set(value)
        with patch.object(romaneio.filedialog, 'askopenfilenames', return_value=[nota]):
            buttons(app, '+ Importar XML')[0].invoke()
        buttons(app, 'Selecionar pendentes')[0].invoke()
        preview = self.folder / 'previa.pdf'
        with patch.object(romaneio.filedialog, 'asksaveasfilename', return_value=str(preview)), patch.object(app, '_open'):
            buttons(app, 'Prévia PDF')[0].invoke()
        self.assertIn('PRÉVIA', PdfReader(preview).pages[0].extract_text())
        self.assertEqual(app.db['historico'], [])
        csvfile = self.folder / 'notas.csv'
        with patch.object(romaneio.filedialog, 'asksaveasfilename', return_value=csvfile):
            buttons(app, 'Exportar CSV')[0].invoke()
        with csvfile.open(encoding='utf-8-sig', newline='') as stream:
            self.assertEqual(list(csv.reader(stream, delimiter=';'))[1][0], "'=1+1")
        pdf = self.folder / 'romaneio.pdf'
        with (patch.object(romaneio.filedialog, 'asksaveasfilename', return_value=pdf),
              patch.object(romaneio.messagebox, 'askyesno', return_value=False)):
            buttons(app, 'GERAR ROMANEIO PDF')[0].invoke()
        self.assertTrue(pdf.exists())
        self.assertTrue(app.notas[0]['gerada'])
        self.assertEqual(self.open_app().db['historico'][0]['arquivo'], str(pdf.resolve()))

    def test_backup_restauracao_e_formato_invalido(self):
        app = self.open_app()
        backup = self.folder / 'backup.json'
        with (patch.object(romaneio.filedialog, 'asksaveasfilename', return_value=backup),
              patch.object(romaneio.messagebox, 'showinfo')):
            buttons(app, 'Backup')[0].invoke()
        dados = json.loads(backup.read_text(encoding='utf-8'))
        dados['frota']['placa'].append('ABC1D23')
        backup.write_text(json.dumps(dados), encoding='utf-8')
        with (patch.object(romaneio.filedialog, 'askopenfilename', return_value=backup),
              patch.object(romaneio.messagebox, 'askyesno', return_value=True)):
            buttons(app, 'Restaurar')[0].invoke()
        self.assertEqual(app.db['frota']['placa'], ['ABC1D23'])
        backup.write_text('{}', encoding='utf-8')
        with (patch.object(romaneio.filedialog, 'askopenfilename', return_value=backup),
              patch.object(romaneio.messagebox, 'showerror') as erro):
            buttons(app, 'Restaurar')[0].invoke()
        erro.assert_called_once()
        self.assertEqual(app.db['frota']['placa'], ['ABC1D23'])

    def test_historico_aceita_apenas_pdf_local_com_cabecalho(self):
        app = self.open_app()
        fake = self.write('Texto simples', 'arquivo.pdf')
        with self.assertRaisesRegex(ValueError, 'cabeçalho'):
            app._open(fake)
        with self.assertRaisesRegex(ValueError, 'PDF local'):
            app._open(self.write('XML', 'arquivo.xml'))
        if os.name == 'nt':
            with self.assertRaisesRegex(ValueError, 'unidade local'):
                app._open(r'\\servidor.exemplo.invalid\teste\romaneio.pdf')
        pdf = self.folder / 'romaneio.pdf'
        romaneio.RomaneioGenerator({}, [self.parse(nfe())], pdf).gerar()
        launcher = 'os.startfile' if os.name == 'nt' else 'subprocess.Popen'
        with patch(launcher) as abrir:
            app._open(pdf)
        abrir.assert_called_once()


if __name__ == '__main__':
    unittest.main()
