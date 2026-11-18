# ferramentas.py
import sqlite3
from perfil_db import registrar_consumo_hoje, obter_consumo_hoje

def converter_medida_caseira_para_gramas(nome_alimento: str, medida: str, qtd_unidade: float) -> float:
    """Consulta a tabela POF/IBGE no SQLite para converter medidas caseiras em gramas."""
    conn = sqlite3.connect('nutria.db')
    c = conn.cursor()

    termo_base = nome_alimento.split(',')[0].strip()
    med_busca = f"%{medida.strip()}%"

    # Prioriza alimentos que começam com o termo, evita preparos doces por engano e favorece cozidos/grelhados
    c.execute('''
        SELECT gramas, alimento, medida FROM medidas_caseiras
        WHERE (alimento LIKE ? OR alimento LIKE ?) AND medida LIKE ?
          AND alimento NOT LIKE '%DOCE%'
        ORDER BY 
            CASE WHEN alimento LIKE ? THEN 0 ELSE 1 END,
            CASE WHEN alimento LIKE '%COZIDO%' OR alimento LIKE '%GRELHADO%' THEN 0 ELSE 1 END,
            LENGTH(alimento) ASC
        LIMIT 1
    ''', (f"{termo_base}%", f"%{termo_base}%", med_busca, f"{termo_base}%"))
    
    res = c.fetchone()
    conn.close()

    if res:
        peso_unitario, alim_pof, med_pof = res
        peso_total = peso_unitario * (qtd_unidade if qtd_unidade > 0 else 1.0)
        print(f"   🥄 POF Match: {qtd_unidade}x '{med_pof}' de '{alim_pof}' = {peso_total:.0f}g")
        return peso_total
    
    return 0.0

def consultar_tabela_nutricional(nome_alimento: str, quantidade_g: float) -> dict:
    """Consulta a Tabela TACO no banco SQLite priorizando alimentos cozidos/grelhados."""
    conn = sqlite3.connect('nutria.db')
    c = conn.cursor()
    
    termo = nome_alimento.strip()
    
    # Busca priorizando: 1) Começa com o termo; 2) Cozido/grelhado/assado (evita alimento cru)
    c.execute('''
        SELECT nome, calorias, proteinas_g, carboidratos_g, gorduras_g 
        FROM alimentos_taco 
        WHERE nome LIKE ?
        ORDER BY 
            CASE WHEN nome LIKE ? THEN 0 ELSE 1 END,
            CASE 
                WHEN nome LIKE '%cozido%' OR nome LIKE '%grelhado%' OR nome LIKE '%assado%' THEN 0 
                WHEN nome LIKE '%cru%' THEN 2
                ELSE 1 
            END,
            LENGTH(nome) ASC
        LIMIT 1
    ''', (f"%{termo}%", f"{termo}%"))
    
    resultado = c.fetchone()
    conn.close()

    if not resultado:
        return {"kcal": 0, "prot": 0, "carb": 0, "gord": 0, "nome_oficial": None}

    nome_oficial, kcal_100g, prot_100g, carb_100g, gord_100g = resultado
    qtd = quantidade_g if quantidade_g > 0 else 100.0
    fator = qtd / 100.0
    
    return {
        "nome_oficial": nome_oficial,
        "kcal": kcal_100g * fator,
        "prot": prot_100g * fator,
        "carb": carb_100g * fator,
        "gord": gord_100g * fator
    }

def calcular_saldo_macros(perfil: dict, alimentos_extraidos: list, intensidade_treino: str) -> dict:
    user_id = perfil["user_id"]
    metas = perfil["metas_diarias"].copy()
    
    # 1. Recalcula a meta baseada na demanda do treino relatado
    intensidade = intensidade_treino.lower()
    if "pesado" in intensidade:
        metas["calorias"] += 300
        metas["carboidratos_g"] += 50
        metas["proteinas_g"] += 10
    elif "moderado" in intensidade:
        metas["calorias"] += 150
        metas["carboidratos_g"] += 25
        
    # 2. Resolve peso (gramas diretas ou POF) e registra na memória diária
    for alim in alimentos_extraidos:
        qtd_g = alim.quantidade_gramas
        
        if qtd_g <= 0 and alim.medida_caseira:
            qtd_g = converter_medida_caseira_para_gramas(alim.nome, alim.medida_caseira, alim.quantidade_unidade)
            
        if qtd_g <= 0:
            qtd_g = 100.0  # Fallback seguro se não achar a medida na POF

        info = consultar_tabela_nutricional(alim.nome, qtd_g)
        
        if info["kcal"] > 0:
            registrar_consumo_hoje(user_id, info["nome_oficial"], qtd_g, info)
            print(f"   💾 TACO Match: '{alim.nome}' -> '{info['nome_oficial']}' ({qtd_g:.0f}g = {info['kcal']:.0f} kcal)")
        else:
            print(f"   ⚠️ Alimento '{alim.nome}' não encontrado na Tabela TACO.")

    # 3. Busca o total atualizado de tudo que já foi consumido hoje no banco
    consumo_acumulado_hoje = obter_consumo_hoje(user_id)
    
    # 4. Calcula o saldo restante exato
    saldo = {
        "calorias": metas["calorias"] - consumo_acumulado_hoje["calorias"],
        "proteinas_g": metas["proteinas_g"] - consumo_acumulado_hoje["proteinas_g"],
        "carboidratos_g": metas["carboidratos_g"] - consumo_acumulado_hoje["carboidratos_g"],
        "gorduras_g": metas["gorduras_g"] - consumo_acumulado_hoje["gorduras_g"],
    }
        
    return {
        "saldo_restante": saldo,
        "metas_recalculadas": metas,
        "consumo_acumulado": consumo_acumulado_hoje
    }