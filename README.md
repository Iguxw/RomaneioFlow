# RomaneioFlow

Aplicativo desktop para organizar cargas e gerar romaneios de entrega em PDF a partir de arquivos XML da NF-e modelo 55. **Idealização e desenvolvimento por Igor Santos.**

## Problema e solução

### O problema

Em uma operação de entregas com empresas parceiras, algumas cargas chegavam com a mercadoria e as notas fiscais, mas sem um comprovante para o motorista colher a assinatura do cliente. Para registrar o recebimento de cada entrega, a equipe precisava montar o romaneio manualmente antes de liberar o carregamento.

### A solução

Igor Santos criou o RomaneioFlow para automatizar essa etapa. A equipe importa os XMLs das NF-e, informa o número do carregamento, o motorista e a placa, e o programa gera um romaneio em PDF com os dados das notas e os campos para assinatura. O documento é anexado ao carregamento e segue com o motorista. Após a entrega, a assinatura do cliente permite à equipe conferir o recebimento.

## Como usar no Windows

1. Instale o Python 3.13 com Tcl/Tk e `pip`.
2. Salve `Gerador_de_Romaneios.pyw` em uma pasta de sua escolha e abra o arquivo com um duplo clique. A primeira execução instala as bibliotecas ausentes usando o `pip` do Python associado ao arquivo. Essa etapa pode precisar de internet.
3. Em **Editar empresa**, cadastre o remetente. Preencha **Motorista**, **Placa** e **Carregamento nº**.
4. Clique em **Importar XML** e selecione os arquivos. O programa aceita a NF-e avulsa ou processada e extrai os dados de um documento por arquivo. A validação serve para a importação operacional e não consulta a SEFAZ.
5. Selecione as notas na ordem desejada e clique em **Gerar romaneio PDF**. Use **Prévia PDF** para conferir o resultado antes de registrar o romaneio e **Exportar CSV** para obter a relação selecionada.

O PDF de fechamento de carga é formatado para impressão em A4. O aplicativo preenche até oito comprovantes por página com os dados dos XMLs selecionados e repete o cabeçalho da carga e os espaços para assinaturas.

Em **Cadastros**, gerencie motoristas e placas, incluindo o veículo padrão do motorista. Em **Empresas**, alterne entre remetentes. **Histórico** aponta para o local original do PDF. **Backup** salva os cadastros e o histórico em JSON. Guarde os PDFs separadamente.

## Desenvolvimento

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe Gerador_de_Romaneios.pyw
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

No Linux, use `.venv/bin/python` e execute os testes com `xvfb-run -a` quando não houver uma sessão gráfica. A suíte gera dados fictícios em diretórios temporários.

## Autoria, licença e dados

O RomaneioFlow é distribuído sob uma [licença de uso gratuito com direitos reservados](LICENSE.txt).

Consulte as orientações de [privacidade](PRIVACY.md) antes de compartilhar arquivos e as de [segurança](SECURITY.md) para relatar problemas. O romaneio é um documento operacional de entrega.
