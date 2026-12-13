# Privacidade

O RomaneioFlow processa os XMLs no computador. O aplicativo não copia os XMLs para o cadastro. A instalação inicial de dependências pode acessar o índice configurado no `pip`.

No Windows, `%LOCALAPPDATA%\GeradorRomaneios\cadastros_v4.sqlite3` guarda perfis de remetentes, logotipos cadastrados, frota e histórico de geração, incluindo os caminhos dos PDFs. Em ambientes sem `LOCALAPPDATA`, o diretório fica em `~/.config/GeradorRomaneios`.

Os PDFs e CSVs podem conter dados pessoais e fiscais das notas selecionadas. Os backups JSON contêm cadastros e histórico em texto, sem criptografia da aplicação, e não incluem os arquivos PDF. Armazene e compartilhe essas saídas conforme as regras da sua operação. Use dados fictícios em demonstrações e relatos públicos.
