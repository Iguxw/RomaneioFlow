# Privacidade

O RomaneioFlow V3.1 processa os XMLs no computador. Por padrão, a base `dados_v3.sqlite3` e os backups diários ficam em `~/.romaneioflow`. O SQLite guarda dados extraídos das notas fiscais, rascunhos, cadastros de motoristas, alocações, histórico e os PDFs emitidos.

A consulta online começa desativada. Quando habilitada, a aplicação envia a chave da NF-e para o provedor Consulta DANFE e aproveita o XML devolvido na resposta. Verifique a autorização para consultar essas chaves e as condições do serviço. [Termos do Consulta DANFE](https://consultadanfe.com/termos)

Os PDFs, as planilhas e os backups contêm informações operacionais e podem incluir dados pessoais e fiscais. O aplicativo grava o SQLite e os backups sem criptografia própria. Proteja a pasta de dados e use exemplos fictícios ao demonstrar o programa ou relatar problemas.
