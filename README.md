# RomaneioFlow

![RomaneioFlow, geração de romaneios de entrega com um exemplo de PDF preenchido com dados fictícios](docs/assets/romaneioflow.png)

O RomaneioFlow organiza carregamentos e gera comprovantes de entrega em PDF a partir de NF-e modelo 55. A V3.1 roda no navegador do próprio computador e guarda os rascunhos, as alocações e os documentos emitidos em SQLite.

## Problema e solução

### O problema

Em uma operação de entregas com empresas parceiras, algumas cargas chegavam com a mercadoria e as notas fiscais, mas sem um comprovante para o motorista colher a assinatura do cliente. Para registrar o recebimento de cada entrega, a equipe precisava montar o romaneio manualmente antes de liberar o carregamento.

### A solução

Foi-se criado o RomaneioFlow para automatizar essa etapa. A equipe importa os XMLs das NF-e, informa o número do carregamento, o motorista e a placa, e o programa gera um romaneio em PDF com os dados das notas e os campos para assinatura. O documento é anexado ao carregamento e segue com o motorista. Após a entrega, a assinatura do cliente permite à equipe conferir o recebimento.

## Como usar no Windows

Instale o Python 3.13 e abra o PowerShell na pasta do projeto. Crie o ambiente virtual, instale as dependências e inicie o aplicativo.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe RomaneioFlow.py
```

O navegador abre automaticamente. Mantenha o PowerShell aberto enquanto usa o programa e pressione `Ctrl+C` para encerrar. No Linux, use `.venv/bin/python` nos comandos.

## Fluxo de trabalho

1. Abra um rascunho e preencha o carregamento, o motorista e a placa.
2. Importe os XMLs ou informe as chaves numéricas de 44 dígitos da NF-e. Um leitor de código de barras em modo teclado pode registrar cada chave ao enviar Enter. Para um DANFE em PDF com texto, o aplicativo tenta identificar a chave e completar os campos com os XMLs disponíveis na base.
3. Confira os dados e selecione as notas para emitir o romaneio A4. O PDF inclui campos para colher as assinaturas e fica disponível no histórico de emissões.
4. Use o relatório XLSX para conferir as alocações e as emissões. Faça backups pelo aplicativo para preservar o banco e os PDFs arquivados.

A consulta online é opcional, começa desativada e envia a chave de NF-e ao Consulta DANFE quando autorizada no aplicativo. Quando o serviço está indisponível ou não retorna o XML, use a importação local ou o preenchimento manual. A integração depende dos limites e do formato publicados pelo provedor. [Documentação do Consulta DANFE](https://consultadanfe.com/api)

O executável da beta anterior continua disponível no [release v4.2.0-beta.1](https://github.com/Iguxw/RomaneioFlow/releases/tag/v4.2.0-beta.1). A V3.1 utiliza a pasta `~/.romaneioflow` por padrão e consegue importar o `dados.json` das versões web anteriores. Os cadastros da antiga versão Tkinter ficam em uma base separada.

## Desenvolvimento

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

No Linux, use `.venv/bin/python` e execute a suíte completa com `xvfb-run -a` em ambientes sem interface gráfica, pois ela inclui a versão Tkinter. Os testes usam dados fictícios, diretórios temporários e respostas simuladas para a consulta externa. [Relatório de testes](TESTES.md)

## Autoria, licença e dados

O RomaneioFlow é distribuído sob uma [licença de uso gratuito com direitos reservados](LICENSE.txt).

Consulte as orientações de [privacidade](PRIVACY.md) antes de compartilhar arquivos e as de [segurança](SECURITY.md) para relatar problemas. O romaneio é um documento operacional de entrega.
