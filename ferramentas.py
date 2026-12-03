# ferramentas.py
import sqlite3
from perfil_db import registrar_consumo_hoje, obter_consumo_hoje
import re
import unicodedata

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

PADROES_ALIMENTOS = {
    "arroz": "Arroz, tipo 1, cozido",
    "arroz branco": "Arroz, tipo 1, cozido",
    "arroz integral": "Arroz, integral, cozido",
    "feijao carioca": "Feijão, carioca, cozido",
}

def normalizar_nome(texto: str) -> str:
    texto = texto.lower().strip()

    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(
        caractere for caractere in texto
        if not unicodedata.combining(caractere)
    )

    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    texto = re.sub(r"\s+", " ", texto)

    return texto.strip()




def buscar_candidatos_taco(nome_alimento: str) -> list:
    """Encontra candidatos na TACO sem escolher arbitrariamente."""

    conn = sqlite3.connect("nutria.db")

    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT nome, calorias, proteinas_g,
                   carboidratos_g, gorduras_g
            FROM alimentos_taco
        """)
        alimentos = cursor.fetchall()
    finally:
        conn.close()

    termo = normalizar_nome(nome_alimento)

    palavras = set(termo.split())
    palavras -= {"de", "da", "do", "com", "sem", "e", "em"}

    # Descritores que podem ser ignorados para localizar o alimento-base.
    descritores = {
        "cubos", "cubo", "picado", "picada",
        "fatiado", "fatiada", "cortado", "cortada",
        "no", "na", "ao", "a",
        "vapor", "file",
        "branco", "branca",
        "polpa"
    }

    palavras_busca = palavras - descritores

    resultados = []

    for alimento in alimentos:
        nome_oficial = alimento[0]
        nome_norm = normalizar_nome(nome_oficial)
        palavras_taco = set(nome_norm.split())

        # Busca pelas palavras relevantes do alimento.
        if not palavras_busca.issubset(palavras_taco):
            continue

        # Preservar a regra especial de identificação do frango.
        if "frango" in palavras:
            preparacao = {
                "coxinha", "empada", "estrogonofe",
                "linguica", "salpicao"
            }

            if not (palavras & preparacao):
                if not nome_norm.startswith("frango "):
                    continue

        resultados.append(alimento)

    return resultados

def consultar_tabela_nutricional(
    nome_alimento: str,
    quantidade_g: float
) -> dict:
    """Consulta a TACO e identifica correspondências e ambiguidades."""

    def resposta(status, metodo=None, alimento=None, opcoes=None):
        resultado = {
            "status": status,
            "metodo": metodo,
            "nome_oficial": None,
            "kcal": 0,
            "prot": 0,
            "carb": 0,
            "gord": 0,
            "opcoes": opcoes or []
        }

        if alimento:
            nome, kcal, prot, carb, gord = alimento

            fator = quantidade_g / 100.0

            resultado.update({
                "nome_oficial": nome,
                "kcal": kcal * fator,
                "prot": prot * fator,
                "carb": carb * fator,
                "gord": gord * fator
            })

        return resultado

    if quantidade_g <= 0:
        return resposta("quantidade_invalida")

    termo = normalizar_nome(nome_alimento)

    # 1. Regras de alimentos genéricos que precisam
    # de esclarecimento.
    ambiguidades = {
        "frango",
        "feijao"
    }

    if termo in ambiguidades:
        return resposta("ambiguo")

    # 2. Aplica padrões definidos para o MVP.
    if termo in PADROES_ALIMENTOS:
        nome_padrao = normalizar_nome(
            PADROES_ALIMENTOS[termo]
        )

        candidatos = buscar_candidatos_taco(
            PADROES_ALIMENTOS[termo]
        )

        candidato = next(
            (
                item for item in candidatos
                if normalizar_nome(item[0]) == nome_padrao
            ),
            None
        )

        if candidato:
            return resposta(
                "estimativa",
                "padrao_definido",
                candidato
            )

        return resposta("nao_encontrado")

    # 3. Para preparações sem preparo informado,
    # não presumir a forma de preparo.
    if "coxinha" in termo and not (
        {"frita", "frito", "assada", "assado"} & set(termo.split())
    ):
        return resposta("ambiguo")

    # 4. Busca por correspondência direta.
    candidatos = buscar_candidatos_taco(nome_alimento)

    if not candidatos:
        return resposta("nao_encontrado")

    # Se houver mais de um resultado, pedir esclarecimento.
    if len(candidatos) > 1:
        return resposta(
            "ambiguo",
            opcoes=[item[0] for item in candidatos]
        )

    return resposta(
        "encontrado",
        "correspondencia_direta",
        candidatos[0]
    )


def calcular_saldo_macros(perfil: dict, alimentos_extraidos: list, intensidade_treino: str) -> dict:
    user_id = perfil["user_id"]
    metas = perfil["metas_diarias"].copy()

    # 1. Recalcula a meta baseada na demanda do treino relatado
    intensidade = intensidade_treino.lower()

    # A meta diária permanece baseada no perfil do usuário.
    # A intensidade do treino será utilizada pelo propositor
    # como contexto para adaptar as sugestões alimentares.

    # Guarda os alimentos que precisam de esclarecimento
    pendencias = []

    # 2. Consulta os alimentos e registra os identificados
    for alim in alimentos_extraidos:
        qtd_g = alim.quantidade_gramas

        if qtd_g <= 0 and alim.medida_caseira:
            qtd_g = converter_medida_caseira_para_gramas(
                alim.nome,
                alim.medida_caseira,
                alim.quantidade_unidade
            )

        # Não inventa uma quantidade quando não consegue identificá-la
        if qtd_g <= 0:
            pendencias.append({
                "alimento": alim.nome,
                "motivo": "quantidade_indefinida"
            })
            print(f"   ⚠️ Quantidade não identificada: '{alim.nome}'")
            continue

        info = consultar_tabela_nutricional(alim.nome, qtd_g)

        # Alimento ambíguo ou não encontrado não é registrado
        if info["status"] in ("ambiguo", "nao_encontrado"):
            pendencias.append({
                "alimento": alim.nome,
                "motivo": info["status"],
                "opcoes": info.get("opcoes", [])
            })
            print(f"   ⚠️ Não foi possível identificar: '{alim.nome}'")
            continue

        # Registra correspondências diretas e estimativas
        if info["status"] in ("encontrado", "estimativa"):
            registrar_consumo_hoje(
                user_id,
                info["nome_oficial"],
                qtd_g,
                info
            )

            print(
                f"   💾 TACO Match: '{alim.nome}' -> "
                f"'{info['nome_oficial']}' "
                f"({qtd_g:.0f}g = {info['kcal']:.0f} kcal) "
                f"[{info['status']}]"
            )

    # 3. Busca o total atualizado do consumo diário
    consumo_acumulado_hoje = obter_consumo_hoje(user_id)

    # 4. Calcula o saldo restante
    saldo = {
        "calorias": metas["calorias"] - consumo_acumulado_hoje["calorias"],
        "proteinas_g": metas["proteinas_g"] - consumo_acumulado_hoje["proteinas_g"],
        "carboidratos_g": metas["carboidratos_g"] - consumo_acumulado_hoje["carboidratos_g"],
        "gorduras_g": metas["gorduras_g"] - consumo_acumulado_hoje["gorduras_g"],
    }

    return {
        "saldo_restante": saldo,
        "metas_recalculadas": metas,
        "consumo_acumulado": consumo_acumulado_hoje,
        "pendencias": pendencias
    }


def calcular_nutrientes_refeicao(alimentos: list) -> dict:
    """Calcula os macros de uma refeição usando a base TACO."""

    total = {
        "kcal": 0.0,
        "prot": 0.0,
        "carb": 0.0,
        "gord": 0.0
    }

    itens_calculados = []
    pendencias = []

    for alimento in alimentos:
        nome = alimento["nome"]
        quantidade_g = alimento["quantidade_gramas"]

        info = consultar_tabela_nutricional(nome, quantidade_g)

        if info["status"] not in ("encontrado", "estimativa"):
            pendencias.append({
                "alimento": nome,
                "quantidade_gramas": quantidade_g,
                "motivo": info["status"],
                "opcoes": info.get("opcoes", [])
            })
            continue

        item = {
            "nome": info["nome_oficial"],
            "quantidade_gramas": quantidade_g,
            "kcal": round(info["kcal"], 2),
            "prot": round(info["prot"], 2),
            "carb": round(info["carb"], 2),
            "gord": round(info["gord"], 2),
            "status": info["status"]
        }

        itens_calculados.append(item)

        total["kcal"] += info["kcal"]
        total["prot"] += info["prot"]
        total["carb"] += info["carb"]
        total["gord"] += info["gord"]

    total = {
        macro: round(valor, 2)
        for macro, valor in total.items()
    }

    return {
        "itens": itens_calculados,
        "totais": total,
        "pendencias": pendencias
    }

def validar_refeicao_com_saldo(resultado_nutricional, saldo_restante, tolerancia=0.05):
    """
    Compara os nutrientes calculados de uma refeição com o saldo disponível.

    tolerancia=0.05 significa permitir até 5% acima do saldo,
    para evitar reprovações por pequenas diferenças numéricas.
    """

    totais = resultado_nutricional["totais"]

    comparacoes = {
        "calorias": (totais["kcal"], saldo_restante["calorias"]),
        "proteinas": (totais["prot"], saldo_restante["proteinas_g"]),
        "carboidratos": (totais["carb"], saldo_restante["carboidratos_g"]),
        "gorduras": (totais["gord"], saldo_restante["gorduras_g"]),
    }

    excedentes = []

    for nutriente, (consumido, disponivel) in comparacoes.items():

        limite = disponivel * (1 + tolerancia)

        if consumido > limite:
            excedentes.append({
                "nutriente": nutriente,
                "proposto": round(consumido, 2),
                "disponivel": round(disponivel, 2),
                "excesso": round(consumido - disponivel, 2)
            })

    # Se existem alimentos que não foram calculados, a validação
    # não pode ser considerada completa.
    validacao_completa = len(resultado_nutricional["pendencias"]) == 0

    return {
        "aprovada": len(excedentes) == 0 and validacao_completa,
        "validacao_completa": validacao_completa,
        "excedentes": excedentes,
        "pendencias": resultado_nutricional["pendencias"]
    }   