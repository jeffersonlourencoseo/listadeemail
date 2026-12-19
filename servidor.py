"""Painel local de empresas (CNPJ). Só biblioteca padrão + duckdb.

Uso: python servidor.py [porta]      -> abre em http://127.0.0.1:8765
Lê dados/empresas.parquet (gerado por construir_base.py).
"""
import csv, io, json, os, re, sys, threading, unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import duckdb

AQUI = os.path.dirname(os.path.abspath(__file__))
PARQUET = os.path.join(AQUI, "dados", "empresas.parquet").replace("\\", "/")
CACHE = os.path.join(AQUI, "dados", "atividades.json")
PORTA = int(sys.argv[1]) if len(sys.argv) > 1 else 8765

base = duckdb.connect()
base.execute("pragma threads=4")
lock = threading.Lock()  # uma consulta por vez no mesmo banco, simples e seguro

COLUNAS = ["cnpj", "razao_social", "nome_fantasia", "porte", "atividade", "cidade", "uf", "bairro",
           "endereco", "cep", "telefone1", "telefone2", "email", "status_email", "inicio_atividade"]


def _tel(c):  # a Receita grava "(0000) 00000000" quando não há telefone
    return f"case when {c} like '(0000)%' then null else {c} end as {c}"


SELECT = ",".join(_tel(c) if c.startswith("telefone") else c for c in COLUNAS)


# Nomes populares -> trecho do nome oficial do CNAE (sem acento)
SINONIMOS = {
    "dentista": "odontol", "dentistas": "odontol", "odontologia": "odontol", "ortodontista": "odontol",
    "advogado": "advocat", "advogados": "advocat", "advocacia": "advocat",
    "medico": "medic", "clinica": "clinica", "psicologo": "psicolog", "psicologia": "psicolog",
    "contador": "contab", "contabilidade": "contab", "veterinario": "veterin",
    "petshop": "animais de estimacao", "pet shop": "animais de estimacao",
    "salao": "cabeleireiro", "barbearia": "cabeleireiro", "cabeleireiro": "cabeleireiro", "manicure": "manicure",
    "academia": "ginastica", "mecanico": "veiculos automotores", "oficina": "veiculos automotores",
    "eletricista": "instalacoes eletricas", "encanador": "instalacoes hidraulicas",
    "pizzaria": "restaurantes", "lanchonete": "lanchonetes", "padaria": "padaria", "cafeteria": "lanchonetes",
    "nutricionista": "nutri", "fonoaudiologo": "fonoaudiolog", "fisioterapeuta": "fisioterap",
    "arquiteto": "arquitetura", "engenheiro": "engenharia", "imobiliaria": "imobili", "corretor": "imobili",
    "escola": "ensino", "curso": "ensino", "autoescola": "ensino de condutores", "estetica": "estetica",
    "farmacia": "farmac", "mercado": "supermercado", "mercadinho": "minimercado", "lavanderia": "lavanderia",
    "despachante": "despachante", "dedetizacao": "controle de pragas", "chaveiro": "chaveiro",
    "tatuagem": "tatuagem", "fotografo": "fotograf", "buffet": "buffet", "hotel": "hotel", "pousada": "hotel",
}


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def q(sql, params=()):
    with lock:
        cur = base.cursor()
        try:
            return cur.execute(sql, list(params)).fetchall(), [d[0] for d in cur.description]
        finally:
            cur.close()


def atividades():
    if os.path.exists(CACHE):
        return json.load(open(CACHE, encoding="utf-8"))
    rows, _ = q(f"""select cnae, any_value(atividade), count(*) filter (where status_email='ok')
                    from '{PARQUET}' group by cnae order by count(*) desc""")
    data = [{"cnae": r[0], "nome": r[1] or r[0], "n": r[2]} for r in rows]
    json.dump(data, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    return data


def filtros(qs):
    """Monta WHERE e parâmetros a partir da query string."""
    w, p = [], []
    def lista(nome):
        v = qs.get(nome, [""])[0]
        return [x for x in v.split(",") if x]
    cn = lista("cnae")
    if cn:
        w.append("cnae in (" + ",".join("?" * len(cn)) + ")"); p += cn
    uf = lista("uf")
    if uf:
        w.append("uf in (" + ",".join("?" * len(uf)) + ")"); p += uf
    ci = qs.get("cidade", [""])[0].strip().upper()
    if ci:
        w.append("cidade = ?"); p.append(ci)
    por = lista("porte")
    if por:
        w.append("porte in (" + ",".join("?" * len(por)) + ")"); p += por
    st = qs.get("status", ["ok"])[0]
    if st == "ok":
        w.append("status_email = 'ok'")
    elif st == "com_email":
        w.append("status_email in ('ok','provavel_contador')")
    elif st == "sem_email":
        w.append("status_email = 'sem_email'")
    if qs.get("celular", ["0"])[0] == "1":
        # Qualquer telefone com DDD válido e 8 ou 9 dígitos (a Receita grava de formas diferentes por região)
        rx = r"^\([1-9][0-9]\) [0-9]{8,9}$"
        w.append(f"(regexp_matches(coalesce(telefone1,''), '{rx}') or regexp_matches(coalesce(telefone2,''), '{rx}'))")
    if qs.get("matriz", ["0"])[0] == "1":
        w.append("matriz")
    ano = qs.get("desde", [""])[0]
    if ano.isdigit() and len(ano) == 4:
        w.append("inicio_atividade >= ?"); p.append(ano + "0101")
    ate = qs.get("ate", [""])[0]
    if ate.isdigit() and len(ate) == 4:
        w.append("inicio_atividade <= ?"); p.append(ate + "1231")
    def nome_norm(v):
        return [sem_acento(x).upper().strip() for x in v.split(",") if x.strip()]
    inc = nome_norm(qs.get("nome", [""])[0])  # nome contém qualquer um destes (OU)
    if inc:
        w.append("(" + " or ".join(
            "(upper(coalesce(nome_fantasia,'')) like ? or upper(coalesce(razao_social,'')) like ?)" for _ in inc) + ")")
        for n in inc:
            p += [f"%{n}%"] * 2
    for n in nome_norm(qs.get("sem", [""])[0]):  # e não contém nenhum destes
        w.append("not (upper(coalesce(nome_fantasia,'')) like ? or upper(coalesce(razao_social,'')) like ?)")
        p += [f"%{n}%"] * 2
    busca = qs.get("texto", [""])[0].strip().upper()
    if busca:
        w.append("(upper(nome_fantasia) like ? or upper(razao_social) like ?)"); p += [f"%{busca}%"] * 2
    return (" where " + " and ".join(w)) if w else "", p


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def enviar(self, corpo, tipo="application/json; charset=utf-8", cod=200, extra=None):
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo, ensure_ascii=False)
        if isinstance(corpo, str):
            corpo = corpo.encode("utf-8")
        self.send_response(cod)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                return self.enviar(open(os.path.join(AQUI, "index.html"), "rb").read(), "text/html; charset=utf-8")
            if u.path == "/api/atividades":
                termo = sem_acento(qs.get("q", [""])[0].strip())
                digitos = re.sub(r"\D", "", termo)  # aceita 8650-0/04, 8650004 ou 8650
                itens = atividades()
                if termo:
                    # o termo e seus sinônimos (ex.: dentista -> odont)
                    buscas = [termo] + [v for k, v in SINONIMOS.items() if k in termo or termo in k and len(termo) >= 4]
                    itens = [a for a in itens
                             if any(b in sem_acento(a["nome"]) for b in buscas)
                             or (digitos and a["cnae"].startswith(digitos))]
                return self.enviar(itens[:40])
            if u.path == "/api/cidades":
                uf = qs.get("uf", [""])[0]
                if not uf:
                    return self.enviar([])
                rows, _ = q(f"select distinct cidade from '{PARQUET}' where uf=? and cidade is not null order by 1", [uf])
                return self.enviar([r[0] for r in rows])
            if u.path == "/api/buscar":
                where, p = filtros(qs)
                pag = max(1, int(qs.get("pag", ["1"])[0]))
                por = min(100, max(5, int(qs.get("por", ["25"])[0])))
                tot, _ = q(f"select count(*) from '{PARQUET}'{where}", p)
                rows, cols = q(f"select {SELECT} from '{PARQUET}'{where} limit {por} offset {(pag-1)*por}", p)
                return self.enviar({"total": tot[0][0], "pagina": pag, "por": por,
                                    "linhas": [dict(zip(cols, r)) for r in rows]})
            if u.path == "/api/baixar":
                where, p = filtros(qs)
                limite = min(500000, max(1, int(qs.get("limite", ["50000"])[0])))
                rows, cols = q(f"select {SELECT} from '{PARQUET}'{where} limit {limite}", p)
                buf = io.StringIO()
                w = csv.writer(buf, delimiter=";")
                w.writerow(cols)
                w.writerows(rows)
                return self.enviar(("\ufeff" + buf.getvalue()).encode("utf-8"), "text/csv; charset=utf-8",
                                   extra={"Content-Disposition": 'attachment; filename="empresas.csv"'})
            self.enviar({"erro": "não encontrado"}, cod=404)
        except Exception as e:  # mostra o erro na tela em vez de derrubar o servidor
            self.enviar({"erro": str(e)}, cod=500)


if __name__ == "__main__":
    if not os.path.exists(PARQUET):
        sys.exit("Falta dados/empresas.parquet. Rode construir_base.py antes.")
    print("Carregando atividades...", flush=True)
    atividades()
    srv = ThreadingHTTPServer(("127.0.0.1", PORTA), H)
    print(f"Painel em http://127.0.0.1:{PORTA}", flush=True)
    srv.serve_forever()
