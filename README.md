# Painel de Empresas (CNPJ)

Painel de busca de empresas ativas a partir dos dados abertos de CNPJ da Receita Federal.
Filtros por atividade (nome ou código CNAE), estado, cidade, porte, e-mail e celular, com download em CSV.

> Este repositório contém **só o código**. Os dados (vários GB, com contatos) ficam fora do Git.

## Arquivos

| Arquivo | Função |
|---|---|
| `construir_base.py` | Lê os CSVs da Receita e gera `dados/empresas.parquet` (só ativas; marca e-mail de contador e celular) |
| `servidor.py` | Servidor local com a API de busca e de download (Python + DuckDB) |
| `index.html` | Tela do painel |

## Como usar localmente

1. Baixe os arquivos do CNPJ (Estabelecimentos, Empresas, Cnaes, Municipios) do repositório público de dados abertos da Receita Federal e descompacte.
2. `pip install duckdb`
3. `python construir_base.py <pasta_dos_csv> ./dados`
4. `python servidor.py` e abra http://127.0.0.1:8765

## Aviso

Os e-mails vêm do cadastro da Receita e não são validados. Use só para contato comercial com empresas
e ofereça sempre uma forma de a pessoa pedir para sair da lista (LGPD).
