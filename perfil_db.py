import os
import sqlite3
import json
from datetime import datetime


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "nutria.db")


def init_db():
    """Cria as tabelas de usuários e do diário alimentar se não existirem."""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Tabela de Perfil
    c.execute('''
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT,
            idade INTEGER,
            peso REAL,
            altura REAL,
            objetivo TEXT,
            restricoes TEXT,
            metas_json TEXT
        )
    ''')

    # Nova Tabela: Memória Diária de Refeições
    c.execute('''
        CREATE TABLE IF NOT EXISTS diario_alimentar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            data_registro TEXT,
            alimento TEXT,
            quantidade_g REAL,
            calorias REAL,
            proteinas_g REAL,
            carboidratos_g REAL,
            gorduras_g REAL,
            FOREIGN KEY(user_id) REFERENCES usuarios(id)
        )
    ''')

    conn.commit()
    conn.close()


def calcular_metas_iniciais(peso: float, objetivo: str) -> dict:
    """Calcula uma meta diária simplificada com base no peso e objetivo."""
    if objetivo == 'emagrecer':
        kcal = peso * 25
    elif objetivo == 'ganhar':
        kcal = peso * 35
    else:
        kcal = peso * 30

    proteina = peso * 2.0
    gordura = peso * 1.0
    carboidrato = (kcal - (proteina * 4) - (gordura * 9)) / 4

    return {
        "calorias": round(kcal),
        "proteinas_g": round(proteina),
        "carboidratos_g": round(carboidrato),
        "gorduras_g": round(gordura)
    }


def criar_perfil(nome: str, idade: int, peso: float, altura: float, objetivo: str, restricoes: list):
    """Salva o novo usuário no banco de dados."""
    metas = calcular_metas_iniciais(peso, objetivo)

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        INSERT INTO usuarios (nome, idade, peso, altura, objetivo, restricoes, metas_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (nome, idade, peso, altura, objetivo, json.dumps(restricoes), json.dumps(metas)))

    user_id = c.lastrowid
    conn.commit()
    conn.close()
    return user_id


def registrar_consumo_hoje(user_id: int, alimento: str, quantidade_g: float, macros: dict):
    """Salva um alimento consumido na memória do dia atual."""
    hoje = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        INSERT INTO diario_alimentar (user_id, data_registro, alimento, quantidade_g, calorias, proteinas_g, carboidratos_g, gorduras_g)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        user_id,
        hoje,
        alimento,
        quantidade_g,
        macros["kcal"],
        macros["prot"],
        macros["carb"],
        macros["gord"]
    ))
    conn.commit()
    conn.close()


def limpar_consumo_hoje(user_id: int):
    """Remove todos os registros alimentares do usuário na data de hoje."""
    hoje = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB_PATH)
    try:
        c = conn.cursor()
        c.execute('''
            DELETE FROM diario_alimentar
            WHERE user_id = ? AND data_registro = ?
        ''', (user_id, hoje))
        conn.commit()
    finally:
        conn.close()


def obter_consumo_hoje(user_id: int) -> dict:
    """Soma todos os macronutrientes consumidos pelo usuário na data de hoje."""
    hoje = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        SELECT 
            COALESCE(SUM(calorias), 0),
            COALESCE(SUM(proteinas_g), 0),
            COALESCE(SUM(carboidratos_g), 0),
            COALESCE(SUM(gorduras_g), 0)
        FROM diario_alimentar
        WHERE user_id = ? AND data_registro = ?
    ''', (user_id, hoje))
    row = c.fetchone()
    conn.close()

    return {
        "calorias": round(row[0], 1),
        "proteinas_g": round(row[1], 1),
        "carboidratos_g": round(row[2], 1),
        "gorduras_g": round(row[3], 1)
    }


def obter_perfil_usuario(user_id: int):
    """Busca o perfil completo e o histórico alimentar de hoje."""

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute('''
        SELECT nome, idade, peso, altura, objetivo,
               metas_json, restricoes
        FROM usuarios
        WHERE id = ?
    ''', (user_id,))

    row = c.fetchone()
    conn.close()

    if row:
        consumo_real = obter_consumo_hoje(user_id)

        return {
            "user_id": user_id,
            "nome": row[0],
            "idade": row[1],
            "peso": row[2],
            "altura": row[3],
            "objetivo": row[4],
            "metas_diarias": json.loads(row[5]),
            "restricoes": json.loads(row[6]),
            "historico_consumido_hoje": consumo_real
        }

    return None