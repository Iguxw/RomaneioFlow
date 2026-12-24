# Testes do RomaneioFlow

## V3.1

No Windows com Python 3.13, passaram 32 testes automatizados, incluindo os 22 testes da versão anterior. Os cenários da V3.1 verificam leitura de XML e chave em PDF, consulta com resposta simulada, reserva em outro rascunho, emissão com cópia no histórico, recuperação após falha de gravação, exportação XLSX e restauração do backup.

O servidor local também foi testado pelo fluxo de importação, emissão e consulta do histórico. A consulta ao serviço com notas reais e a bipagem com leitor físico ainda precisam de validação em operação.

## Série 4.2 Beta

Em 12 de dezembro de 2026, os 22 testes automatizados passaram no Windows com Python 3.13.15 e Tcl/Tk 8.6.15.

| Área | O que foi verificado |
| --- | --- |
| XML | Leitura de NF-e avulsa e processada, destinatário estrangeiro, recusa de NFC-e e PDF, formato de valores, XML malformado, tamanho máximo, documento com DTD e arquivo com mais de uma nota |
| Interface | Importação em lote de mil XMLs fictícios pelo botão de importação, duplicidade, seleção, ordenação e remoção |
| PDF e CSV | Geração de 17 notas em 3 páginas, cabeçalho e total em todas as páginas, textos longos, prévia, histórico, preservação do PDF existente em falha simulada, verificação de arquivos no histórico e proteção da exportação de campos que começam como fórmula |
| Cadastros | Persistência, placa antiga e Mercosul, veículo padrão, migração de JSON, backup e restauração, e recusa de gravações com revisão desatualizada |

Também foi verificada a primeira execução do `.pyw` por `pythonw.exe` em um ambiente virtual limpo, usando os pacotes do PyPI baixados para uma pasta local. A aplicação abriu após instalar as dependências e inicializou um SQLite isolado. O PDF de teste foi renderizado para conferência visual.

Os testes usam dados fictícios e simulam as escolhas nos diálogos de arquivos. A associação `.pyw` do Explorador, a impressão física e o processamento com XMLs fiscais reais permanecem fora desta rodada.

Para repetir a suíte, instale `requirements-dev.txt` e execute `python -m unittest discover -s tests -v`.
