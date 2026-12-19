"""Consolida a base do CNPJ (Receita) em um parquet pronto para busca.

Uso: python construir_base.py <pasta_dos_csv> <pasta_de_saida>
Mantém só estabelecimentos ATIVOS. Marca e-mail de contador (repetido) e celular.
"""
import sys, os, duckdb

src = sys.argv[1].rstrip("/\\") + "/"
out = sys.argv[2].rstrip("/\\") + "/"
os.makedirs(out, exist_ok=True)
tmp = out + "tmp_duckdb"
os.makedirs(tmp, exist_ok=True)


def rd(pat, n):
    cols = "{" + ",".join(f"'c{i}':'VARCHAR'" for i in range(1, n + 1)) + "}"
    return (f"read_csv('{src}{pat}',delim=';',header=false,quote='\"',escape='\"',"
            f"columns={cols},auto_detect=false,ignore_errors=true,strict_mode=false)")


con = duckdb.connect(out + "work.duckdb")
con.execute("pragma memory_limit='6GB'")
con.execute(f"pragma temp_directory='{tmp}'")
con.execute("pragma threads=4")

print("1/5 estabelecimentos ativos...", flush=True)
con.execute(f"""
create or replace table est as
select c1 cnpj_basico, c2 ordem, c3 dv, c4='1' matriz, nullif(trim(c5),'') fantasia,
  c11 inicio, c12 cnae, c13 cnae2,
  trim(coalesce(c14,'')||' '||coalesce(c15,'')||', '||coalesce(c16,'')||' '||coalesce(c17,'')) endereco,
  c18 bairro, c19 cep, c20 uf, c21 muni,
  case when nullif(c23,'') is not null then '('||c22||') '||c23 end tel1,
  case when nullif(c25,'') is not null then '('||c24||') '||c25 end tel2,
  (length(c23)=9 and c23 like '9%') cel1, (length(c25)=9 and c25 like '9%') cel2,
  nullif(lower(trim(c28)),'') email
from {rd('*.ESTABELE', 30)} where c6='02'""")
print("   ativos:", con.execute("select count(*) from est").fetchone(), flush=True)

print("2/5 empresas (razao/porte)...", flush=True)
con.execute(f"""create or replace table emp as
select c1 cnpj_basico, c2 razao, case c6 when '01' then 'Micro' when '03' then 'Pequeno' when '05' then 'Demais' else 'N/I' end porte
from {rd('*.EMPRECSV', 7)}""")

print("3/5 tabelas de apoio...", flush=True)
con.execute(f"create or replace table mun as select c1 cod, c2 cidade from {rd('*MUNICCSV', 2)}")
con.execute(f"create or replace table cn as select c1 cnae, c2 cnae_desc from {rd('*CNAECSV', 2)}")

print("4/5 repeticao de e-mail (contadores)...", flush=True)
con.execute("""create or replace table rep as
select email, count(*) n from est where email is not null group by 1""")

print("5/5 gravando parquet...", flush=True)
con.execute(f"""
copy (
 select e.cnpj_basico||e.ordem||e.dv cnpj, p.razao razao_social, e.fantasia nome_fantasia, p.porte,
   e.matriz, e.cnae, c.cnae_desc atividade, e.cnae2 cnae_secundarias,
   m.cidade, e.uf, e.bairro, e.endereco, e.cep,
   e.tel1 telefone1, e.tel2 telefone2, (coalesce(e.cel1,false) or coalesce(e.cel2,false)) tem_celular,
   e.email,
   case when e.email is null or e.email not like '%@%.%' then 'sem_email'
        when r.n>=5 or e.email ~ 'contab|contador|escritorio|assessoria|fiscal' then 'provavel_contador'
        else 'ok' end status_email,
   e.inicio inicio_atividade
 from est e
 left join emp p using(cnpj_basico)
 left join mun m on m.cod=e.muni
 left join cn c on c.cnae=e.cnae
 left join rep r on r.email=e.email
 order by e.cnae, e.uf, m.cidade
) to '{out}empresas.parquet' (format parquet, compression zstd, row_group_size 100000)""")
print("linhas:", con.execute(f"select count(*) from '{out}empresas.parquet'").fetchone(), flush=True)
con.close()
for f in ("work.duckdb",):
    try:
        os.remove(out + f)
    except OSError:
        pass
print("FIM", flush=True)
