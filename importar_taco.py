# importar_taco.py
import urllib.request
import csv
import io
import sqlite3

def baixar_csv(url):
    req = urllib.request.urlopen(url)
    texto = req.read().decode('utf-8-sig')
    return list(csv.DictReader(io.StringIO(texto)))

def para_float(valor):
    try:
        if not valor or valor.strip() in ["", "NA", "Tr", "*", "nan", "NaN"]:
            return 0.0
        return float(valor.replace(',', '.'))
    except ValueError:
        return 0.0

def importar_base_brolesi():
    url_taco = "https://raw.githubusercontent.com/brolesi/taco/main/data/processed/taco/taco_composicao.csv"
    url_pof = "https://raw.githubusercontent.com/brolesi/taco/main/data/processed/pof/pof_medidas_caseiras.csv"

    conn = sqlite3.connect('nutria.db')
    c = conn.cursor()

    # 1. Importar Tabela TACO
    print("⏳ Baixando composição nutricional (TACO)...")
    dados_taco = baixar_csv(url_taco)
    
    c.execute('DROP TABLE IF EXISTS alimentos_taco')
    c.execute('''
        CREATE TABLE alimentos_taco (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT,
            categoria TEXT,
            preparo TEXT,
            calorias REAL,
            proteinas_g REAL,
            carboidratos_g REAL,
            gorduras_g REAL
        )
    ''')

    total_taco = 0
    for row in dados_taco:
        nome = (row.get("descricao") or "").strip()
        kcal = para_float(row.get("energia_kcal"))
        
        if nome and kcal > 0:
            c.execute('''
                INSERT INTO alimentos_taco (nome, categoria, preparo, calorias, proteinas_g, carboidratos_g, gorduras_g)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                nome,
                (row.get("categoria") or "").strip(),
                (row.get("preparo") or "").strip(),
                kcal,
                para_float(row.get("proteina_g")),
                para_float(row.get("carboidrato_g")),
                para_float(row.get("lipideos_g"))
            ))
            total_taco += 1

    # 2. Importar Medidas Caseiras (POF/IBGE)
    print("⏳ Baixando medidas caseiras (POF/IBGE)...")
    dados_pof = baixar_csv(url_pof)

    c.execute('DROP TABLE IF EXISTS medidas_caseiras')
    c.execute('''
        CREATE TABLE medidas_caseiras (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alimento TEXT,
            medida TEXT,
            gramas REAL
        )
    ''')

    total_pof = 0
    for row in dados_pof:
        alimento_pof = (row.get("descricao_alimento") or "").strip()
        medida_pof = (row.get("descricao_medida") or "").strip()
        gramas = para_float(row.get("quantidade_g"))
        
        if alimento_pof and gramas > 0:
            c.execute('''
                INSERT INTO medidas_caseiras (alimento, medida, gramas)
                VALUES (?, ?, ?)
            ''', (alimento_pof, medida_pof, gramas))
            total_pof += 1

    conn.commit()
    conn.close()
    print(f"\n✅ Sucesso! {total_taco} alimentos TACO e {total_pof} medidas caseiras POF salvos no 'nutria.db'.")

if __name__ == "__main__":
    importar_base_brolesi()