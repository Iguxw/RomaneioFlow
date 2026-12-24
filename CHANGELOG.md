# Histórico de versões

## V3.1

- Interface no navegador local com rascunhos de carga, bipagem de chaves e base de XMLs.
- Controle de alocações e histórico com cópias dos PDFs emitidos.
- Exportação XLSX e backup SQLite com restauração.
- Consulta opcional por chave, desativada inicialmente.
- Validação de XML com parser seguro e reversão da emissão quando a gravação falha.

## 4.2.0-beta.1

- Novo modelo de fechamento de carga em A4, com cabeçalho tabular, até oito comprovantes por página e campos para assinaturas.
- Preenchimento automático dos comprovantes a partir das NF-e selecionadas. O remetente, os dados da carga e o total aparecem em todas as páginas.
- Atualização do crédito de autoria na tela Sobre, no código e na documentação.

## 4.2 Beta — candidata a lançamento

- Importação de XML de uma NF-e modelo 55 por arquivo. Preserva identificadores de destinatários estrangeiros.
- Geração de PDF com paginação, ajuste dos textos aos campos e gravação somente após o PDF ser concluído.
- Ordenação por destinatário e número da nota, prévia, CSV, cadastros no SQLite, histórico, backup e restauração.
- Verificação de extensão, arquivo local no Windows e cabeçalho PDF antes de abrir arquivos pelo histórico.
- Suíte automatizada com dados fictícios e configuração do GitHub Actions para Windows e Linux.
