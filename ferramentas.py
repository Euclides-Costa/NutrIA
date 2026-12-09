import sqlite3
import re
import unicodedata

from perfil_db import registrar_consumo_hoje, obter_consumo_hoje, DB_PATH
from busca_produtos import obter_ou_buscar_produto


# =========================
# NORMALIZAÇÃO
# =========================

def normalizar_nome(texto: str) -> str:
    texto = str(texto or "").lower().strip()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(
        c for c in texto
        if not unicodedata.combining(c)
    )
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()


def _obter_campo(objeto, campo, padrao=None):
    if isinstance(objeto, dict):
        return objeto.get(campo, padrao)
    return getattr(objeto, campo, padrao)


def _carregar_alimentos_taco():
    conn = sqlite3.connect(DB_PATH)

    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT nome, calorias, proteinas_g,
                   carboidratos_g, gorduras_g
            FROM alimentos_taco
        """)
        return cursor.fetchall()
    finally:
        conn.close()


# =========================
# CONVERSÃO DE MEDIDAS
# =========================

def _buscar_medida_pof(palavras: list, termo_medida: str) -> tuple:
    conn = sqlite3.connect(DB_PATH)

    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT gramas, alimento, medida
            FROM medidas_caseiras
            WHERE LOWER(medida) LIKE ?
              AND alimento NOT LIKE '%DOCE%'
            ORDER BY LENGTH(alimento) ASC
        """, (f"%{termo_medida}%",))

        resultados = cursor.fetchall()
        candidatos = []

        for gramas, alimento_pof, medida_pof in resultados:
            alimento_norm = normalizar_nome(alimento_pof)
            tokens = set(alimento_norm.split())

            correspondencia = [
                palavra for palavra in palavras
                if palavra in tokens
            ]

            if correspondencia:
                candidatos.append((
                    len(correspondencia),
                    gramas,
                    alimento_pof,
                    medida_pof
                ))

        if not candidatos:
            return None

        candidatos.sort(
            key=lambda item: (-item[0], len(item[2]))
        )

        return candidatos[0]

    except sqlite3.Error as erro:
        print(f"   ❌ Erro ao consultar medidas POF: {erro}")
        return None

    finally:
        conn.close()


def converter_medida_caseira_para_gramas(
    nome_alimento: str,
    medida: str,
    qtd_unidade: float
) -> float:

    nome = normalizar_nome(nome_alimento)
    medida_norm = normalizar_nome(medida)

    quantidade = float(qtd_unidade or 0)

    if quantidade <= 0:
        return 0.0

    # Fatias de pão de forma
    if medida_norm in {"fatia", "fatias"} and "pao" in nome:
        peso = quantidade * 25.0
        print(f"   🍞 Conversão: {quantidade:g} fatia(s) de pão = {peso:.1f}g")
        return peso

    # Unidades individuais conhecidas
    if medida_norm in {
        "unidade", "unidades", "und", "un", "unid"
    }:
        if "ovo" in nome:
            peso = quantidade * 50.0
            print(f"   🥚 Conversão: {quantidade:g} ovo(s) = {peso:.1f}g")
            return peso

        if "banana" in nome:
            peso = quantidade * 80.0
            print(f"   🍌 Conversão: {quantidade:g} banana(s) = {peso:.1f}g")
            return peso

        if "pao" in nome and ("forma" in nome or "integral" in nome):
            peso = quantidade * 25.0
            print(f"   🍞 Conversão: {quantidade:g} fatia(s) de pão = {peso:.1f}g")
            return peso

    # Whey: somente como fallback.
    if medida_norm in {
        "scoop", "scoops", "dosador", "dosadores",
        "medida", "medidas"
    } and "whey" in nome:
        return quantidade * 30.0

    # Café com leite em xícara
    if "cafe com leite" in nome and "xicara" in medida_norm:
        peso = quantidade * 150.0
        print(f"   ☕ Conversão: {quantidade:g} xícara(s) de café com leite = {peso:.1f}g")
        return peso

    # Leite líquido
    if medida_norm in {"ml", "mililitro", "mililitros"}:
        if "leite" in nome:
            return quantidade * (208.0 / 240.0)

    # Quilogramas e litros
    if medida_norm in {"kg", "quilo", "quilos", "quilograma"}:
        return quantidade * 1000.0

    if medida_norm in {"l", "litro", "litros"}:
        return quantidade * 1000.0

    # Medidas caseiras da POF/IBGE
    palavras = [
        p for p in nome.split()
        if p not in {"de", "da", "do", "com", "sem", "e"}
    ]

    if not palavras:
        return 0.0

    medida_busca = medida_norm.rstrip("s")
    melhor = _buscar_medida_pof(palavras, medida_busca)
    fator_tamanho = 1.0

    # Fallback para modificadores de tamanho (ex.: "concha pequena" -> "concha")
    if not melhor:
        tokens_medida = medida_busca.split()
        if "pequena" in tokens_medida or "pequeno" in tokens_medida:
            fator_tamanho = 0.7
        elif "grande" in tokens_medida:
            fator_tamanho = 1.3

        medida_base = " ".join(
            t for t in tokens_medida
            if t not in {"pequena", "pequeno", "media", "medio", "grande", "rasa", "cheia"}
        ).strip()

        if medida_base and medida_base != medida_busca:
            melhor = _buscar_medida_pof(palavras, medida_base)

    if not melhor:
        return 0.0

    _, peso_unitario, alimento_pof, medida_pof = melhor
    peso_total = float(peso_unitario) * quantidade * fator_tamanho

    print(
        f"   🥄 POF: {quantidade:g}x {medida_pof} "
        f"de {alimento_pof} (fator {fator_tamanho:g}) = {peso_total:.1f}g"
    )

    return peso_total


# =========================
# PADRÕES DE ALIMENTOS
# =========================

PADROES_ALIMENTOS = {
    "arroz": "Arroz, tipo 1, cozido",
    "arroz branco": "Arroz, tipo 1, cozido",
    "arroz branco cozido": "Arroz, tipo 1, cozido",
    "arroz integral": "Arroz, integral, cozido",
    "feijao": "Feijão, carioca, cozido",
    "feijao carioca": "Feijão, carioca, cozido",
    "feijao cozido": "Feijão, carioca, cozido",
    "azeite": "Azeite, de oliva, extra virgem",
    "azeite extravirgem": "Azeite, de oliva, extra virgem",
    "azeite extra virgem": "Azeite, de oliva, extra virgem",
    "azeite de oliva": "Azeite, de oliva, extra virgem",
    "azeite de oliva cru": "Azeite, de oliva, extra virgem",
}


PADROES_ESTIMADOS = {
    "banana": {
        "nome_taco": "Banana, prata, crua",
        "justificativa": (
            "Variedade não informada; utilizada banana-prata "
            "crua como referência aproximada."
        )
    },
    "leite": {
        "nome_taco": "Leite, de vaca, integral",
        "justificativa": (
            "Tipo não informado; utilizado leite de vaca integral "
            "como referência aproximada."
        )
    }
}


# =========================
# BUSCA NA TACO
# =========================

def buscar_candidatos_taco(nome_alimento: str) -> list:

    termo = normalizar_nome(nome_alimento)

    if not termo:
        return []

    alimentos = _carregar_alimentos_taco()

    exatos = [
        item for item in alimentos
        if normalizar_nome(item[0]) == termo
    ]

    if exatos:
        return exatos

    palavras = set(termo.split())
    palavras -= {"de", "da", "do", "com", "sem", "e", "em", "no", "na", "ao", "a"}

    # Banana
    if "banana" in palavras:
        variedade = palavras & {
            "prata", "nanica", "maca", "ouro",
            "terra", "figo", "pacova"
        }

        candidatos = []

        for item in alimentos:
            nome = normalizar_nome(item[0])
            tokens = set(nome.split())

            if not nome.startswith("banana "):
                continue

            if tokens & {
                "barra", "doce", "passa", "farinha",
                "bolo", "frita", "frito"
            }:
                continue

            if "crua" not in tokens:
                continue

            if variedade and not variedade.issubset(tokens):
                continue

            candidatos.append(item)

        return candidatos

    # Leite (sem achocolatado/condensado)
    if "leite" in palavras:
        tipo = palavras & {
            "integral", "desnatado", "semidesnatado"
        }

        candidatos = []

        for item in alimentos:
            nome = normalizar_nome(item[0])
            tokens = set(nome.split())

            if not nome.startswith("leite "):
                continue

            if "vaca" not in tokens:
                continue

            if tokens & {
                "po", "condensado", "fermentado",
                "evaporado", "achocolatado"
            }:
                continue

            if tipo and not tipo.issubset(tokens):
                continue

            candidatos.append(item)

        return candidatos

    # Busca geral
    ignorar = {
        "cubos", "cubo", "picado", "picada",
        "fatiado", "fatiada", "cortado", "cortada",
        "file", "branco", "branca", "polpa", "vapor"
    }

    palavras_busca = palavras - ignorar

    resultados = []

    for item in alimentos:
        nome = normalizar_nome(item[0])
        tokens = set(nome.split())

        if palavras_busca.issubset(tokens):
            resultados.append(item)

    # Fallback: se não encontrou com o modo de preparo (ex.: "assada"), tenta sem o preparo
    if not resultados:
        preparos = {"assado", "assada", "grelhado", "grelhada", "refogado", "refogada", "frito", "frita"}
        palavras_sem_preparo = palavras_busca - preparos
        if palavras_sem_preparo and palavras_sem_preparo != palavras_busca:
            for item in alimentos:
                nome = normalizar_nome(item[0])
                tokens = set(nome.split())
                if palavras_sem_preparo.issubset(tokens) and "cru" not in tokens and "crua" not in tokens:
                    resultados.append(item)

    return resultados


# =========================
# CONSULTA NUTRICIONAL
# =========================

def consultar_tabela_nutricional(
    nome_alimento: str,
    quantidade_g: float,
    marca=None,
    modelo=None,
    sabor=None,
    produto_resolvido=None
) -> dict:

    def resposta(
        status,
        metodo=None,
        alimento=None,
        opcoes=None,
        justificativa=None
    ):
        resultado = {
            "status": status,
            "metodo": metodo,
            "nome_oficial": None,
            "kcal": 0.0,
            "prot": 0.0,
            "carb": 0.0,
            "gord": 0.0,
            "opcoes": opcoes or [],
            "justificativa": justificativa
        }

        if alimento:
            nome, kcal, prot, carb, gord = alimento
            fator = quantidade_g / 100.0

            resultado.update({
                "nome_oficial": nome,
                "kcal": float(kcal) * fator,
                "prot": float(prot) * fator,
                "carb": float(carb) * fator,
                "gord": float(gord) * fator
            })

        return resultado

    if quantidade_g <= 0:
        return resposta("quantidade_invalida")

    termo = normalizar_nome(nome_alimento)

    # WHEY: CATÁLOGO DE PRODUTOS
    if "whey" in termo:

        if not marca:
            return resposta(
                "produto_identificacao_necessaria",
                justificativa=(
                    "Para identificar o whey, preciso que informe "
                    "a marca do produto."
                )
            )

        if produto_resolvido is None:
            produto_resolvido = obter_ou_buscar_produto(
                marca,
                modelo,
                sabor
            )

        if produto_resolvido.get("status") == "produto_ambiguo":
            return resposta(
                "produto_identificacao_necessaria",
                opcoes=produto_resolvido.get("opcoes", []),
                justificativa=(
                    "Encontrei mais de um produto compatível com "
                    "a marca e o sabor informados. Preciso confirmar "
                    "o modelo do whey."
                )
            )

        if produto_resolvido.get("status") == "identificacao_incompleta":
            return resposta(
                "produto_identificacao_necessaria",
                justificativa=produto_resolvido.get(
                    "mensagem",
                    "Preciso do modelo do whey para identificá-lo."
                )
            )

        if produto_resolvido.get("status") != "encontrado":
            motivo = produto_resolvido.get("status")

            return resposta(
                "dados_externos",
                justificativa=(
                    f"Não consegui confirmar a tabela nutricional "
                    f"do produto {marca} {modelo or ''}. "
                    f"Resultado da busca: {motivo}."
                )
            )

        produto = produto_resolvido.get("produto")

        if not produto:
            return resposta(
                "dados_externos",
                justificativa="Produto sem dados nutricionais disponíveis."
            )

        nome_produto = (
            f"Whey, {produto['marca']}, {produto['modelo']}"
        )

        if produto.get("sabor"):
            nome_produto += f", {produto['sabor']}"

        registro = (
            nome_produto,
            produto["calorias_100g"],
            produto["proteinas_100g"],
            produto["carboidratos_100g"],
            produto["gorduras_100g"]
        )

        resultado = resposta(
            "encontrado",
            "catalogo_produtos",
            registro,
            justificativa="Dados nutricionais obtidos da fonte do fabricante."
        )

        resultado["produto"] = {
            "marca": produto["marca"],
            "modelo": produto["modelo"],
            "sabor": produto.get("sabor"),
            "porcao_g": produto["porcao_g"],
            "fonte_url": produto["fonte_url"]
        }

        return resultado

    # CAFÉ COM LEITE: ESTIMATIVA PROPORCIONAL (50% LEITE INTEGRAL + 50% CAFÉ INFUSÃO)
    if "cafe com leite" in termo:
        cafe_leite_ref = (
            "Café com leite (estimativa 1:1 leite integral e café)",
            37.0, 1.5, 4.3, 1.5
        )
        return resposta(
            "estimativa",
            "composicao_padrao",
            cafe_leite_ref,
            justificativa="Estimativa baseada em partes iguais de café infusão e leite integral."
        )

    # AZEITE: REFERÊNCIA PADRÃO TACO
    if "azeite" in termo:
        candidatos_azeite = buscar_candidatos_taco("Azeite, de oliva, extra virgem")
        if candidatos_azeite:
            return resposta(
                "estimativa",
                "padrao_definido",
                candidatos_azeite[0],
                justificativa="Utilizado azeite de oliva extra virgem da TACO como referência."
            )

    # LEITE: REFERÊNCIA TBCA
    if termo in {
        "leite",
        "leite integral",
        "leite de vaca integral"
    }:
        leite_tbca = (
            "Leite, vaca, integral, fluido, UHT (TBCA)",
            65.0, 2.35, 7.16, 3.04
        )

        return resposta(
            "estimativa",
            "tbca",
            leite_tbca,
            justificativa=(
                "Composição obtida da TBCA/USP. "
                "Utilizado leite de vaca integral fluido UHT."
            )
        )

    # PADRÕES DE ALIMENTOS
    if termo in PADROES_ALIMENTOS:
        nome_padrao = normalizar_nome(PADROES_ALIMENTOS[termo])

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
                candidato,
                justificativa=(
                    "Foi utilizada a preparação padrão cadastrada "
                    "para este alimento."
                )
            )

        return resposta("nao_encontrado")

    # BANANA SEM VARIEDADE
    if termo in {"banana", "banana crua"}:
        padrao = PADROES_ESTIMADOS["banana"]

        candidatos = buscar_candidatos_taco(
            padrao["nome_taco"]
        )

        candidato = next(
            (
                item for item in candidatos
                if normalizar_nome(item[0]) ==
                normalizar_nome(padrao["nome_taco"])
            ),
            None
        )

        if candidato:
            return resposta(
                "estimativa",
                "variedade_padrao",
                candidato,
                justificativa=padrao["justificativa"]
            )

        return resposta("nao_encontrado")

    # OVO MEXIDO: APROXIMAÇÃO COM OVO FRITO
    if "ovo" in termo and "mexido" in termo:

        candidatos = buscar_candidatos_taco("ovo frito")

        candidato = next(
            (
                item for item in candidatos
                if "ovo" in normalizar_nome(item[0]).split()
                and "galinha" in normalizar_nome(item[0]).split()
                and "inteiro" in normalizar_nome(item[0]).split()
                and "frito" in normalizar_nome(item[0]).split()
            ),
            None
        )

        if candidato:
            return resposta(
                "estimativa",
                "preparo_aproximado",
                candidato,
                justificativa=(
                    "Ovo mexido aproximado pela referência "
                    "de ovo de galinha inteiro frito da TACO."
                )
            )

        return resposta(
            "nao_encontrado",
            justificativa=(
                "Não foi encontrada a referência de ovo frito na TACO."
            )
        )

    # COXINHA SEM PREPARO INFORMADO
    if "coxinha" in termo and not (
        {"frita", "frito", "assada", "assado"} & set(termo.split())
    ):
        return resposta("ambiguo")

    # BUSCA GERAL NA TACO
    candidatos = buscar_candidatos_taco(nome_alimento)

    if not candidatos:
        return resposta("nao_encontrado")

    if len(candidatos) > 1:
        candidatos.sort(key=lambda x: len(x[0]))
        if "atum" in termo:
            conserva = next((c for c in candidatos if "conserva" in normalizar_nome(c[0])), None)
            if conserva:
                return resposta("estimativa", "correspondencia_aproximada", conserva)

        return resposta(
            "ambiguo",
            opcoes=[item[0] for item in candidatos]
        )

    return resposta(
        "encontrado",
        "correspondencia_direta",
        candidatos[0]
    )


# =========================
# CÁLCULO DO SALDO DE MACROS
# =========================

def calcular_saldo_macros(
    perfil: dict,
    alimentos_extraidos: list,
    intensidade_treino: str
) -> dict:

    user_id = perfil["user_id"]
    metas = perfil["metas_diarias"].copy()

    pendencias = []
    estimativas = []
    alimentos_calculados = []

    for alimento in alimentos_extraidos:

        nome = _obter_campo(alimento, "nome", "")

        marca = _obter_campo(alimento, "marca")
        modelo = _obter_campo(alimento, "modelo")
        sabor = _obter_campo(alimento, "sabor")

        quantidade_g = float(
            _obter_campo(alimento, "quantidade_gramas", 0) or 0
        )

        quantidade_unidade = float(
            _obter_campo(alimento, "quantidade_unidade", 0) or 0
        )

        medida = (
            _obter_campo(alimento, "unidade_medida")
            or _obter_campo(alimento, "medida_caseira")
        )

        produto_resolvido = None

        if "whey" in normalizar_nome(nome) and marca:
            produto_resolvido = obter_ou_buscar_produto(
                marca,
                modelo,
                sabor
            )

        if quantidade_g <= 0 and medida:

            medida_normalizada = normalizar_nome(medida)

            medidas_scoop = {
                "scoop", "scoops", "dosador", "dosadores",
                "medida", "medidas"
            }

            if (
                produto_resolvido
                and produto_resolvido.get("status") == "encontrado"
                and medida_normalizada in medidas_scoop
            ):
                porcao = float(
                    produto_resolvido["produto"]["porcao_g"]
                )

                quantidade_g = quantidade_unidade * porcao

                print(
                    f"   🥄 Porção do fabricante: "
                    f"{quantidade_unidade:g}x {porcao:g}g "
                    f"= {quantidade_g:.1f}g"
                )

            else:
                quantidade_g = converter_medida_caseira_para_gramas(
                    nome,
                    medida,
                    quantidade_unidade
                )

        if quantidade_g <= 0:
            justificativa = (
                f"Não encontrei uma conversão confiável para "
                f"{quantidade_unidade:g} {medida or 'unidade(s)'} "
                f"de {nome}. Informe o peso em gramas ou uma medida "
                f"com referência disponível."
            )

            pendencias.append({
                "alimento": nome,
                "motivo": "quantidade_indefinida",
                "justificativa": justificativa
            })

            print(f"   ⚠️ {nome}: quantidade não convertida ({medida})")
            continue

        info = consultar_tabela_nutricional(
            nome,
            quantidade_g,
            marca=marca,
            modelo=modelo,
            sabor=sabor,
            produto_resolvido=produto_resolvido
        )

        if info["status"] not in ("encontrado", "estimativa"):
            pendencias.append({
                "alimento": nome,
                "quantidade_gramas": round(quantidade_g, 1),
                "motivo": info["status"],
                "opcoes": info.get("opcoes", []),
                "justificativa": info.get("justificativa")
            })

            print(
                f"   ⚠️ {nome}: {info['status']} "
                f"({quantidade_g:.1f}g)"
            )
            continue

        item_calculado = {
            "alimento": info["nome_oficial"],
            "quantidade_gramas": quantidade_g,
            "macros": {
                "kcal": info["kcal"],
                "prot": info["prot"],
                "carb": info["carb"],
                "gord": info["gord"]
            }
        }

        if info.get("produto"):
            item_calculado["produto"] = info["produto"]

        alimentos_calculados.append(item_calculado)

        if info["status"] == "estimativa":
            estimativas.append({
                "alimento": nome,
                "referencia_utilizada": info["nome_oficial"],
                "justificativa": info.get("justificativa")
            })

        print(
            f"   📊 Calculado: {info['nome_oficial']} "
            f"({quantidade_g:.1f}g) - {info['kcal']:.1f} kcal"
        )

    # PERSISTÊNCIA
    for item in alimentos_calculados:

        registrar_consumo_hoje(
            user_id,
            item["alimento"],
            item["quantidade_gramas"],
            item["macros"]
        )

        print(
            f"   💾 Registrado: {item['alimento']} "
            f"({item['quantidade_gramas']:.1f}g)"
        )

    consumo = obter_consumo_hoje(user_id)

    saldo = {
        "calorias": metas["calorias"] - consumo["calorias"],
        "proteinas_g": metas["proteinas_g"] - consumo["proteinas_g"],
        "carboidratos_g": (
            metas["carboidratos_g"] - consumo["carboidratos_g"]
        ),
        "gorduras_g": (
            metas["gorduras_g"] - consumo["gorduras_g"]
        )
    }

    return {
        "saldo_restante": saldo,
        "metas_recalculadas": metas,
        "consumo_acumulado": consumo,
        "pendencias": pendencias,
        "estimativas": estimativas,
        "alimentos_calculados": alimentos_calculados
    }


# =========================
# CÁLCULO NUTRICIONAL DE REFEIÇÕES
# =========================

def calcular_nutrientes_refeicao(alimentos: list) -> dict:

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

        info = consultar_tabela_nutricional(
            nome,
            quantidade_g
        )

        if info["status"] not in ("encontrado", "estimativa"):
            pendencias.append({
                "alimento": nome,
                "quantidade_gramas": quantidade_g,
                "motivo": info["status"],
                "opcoes": info.get("opcoes", []),
                "justificativa": info.get("justificativa")
            })
            continue

        item = {
            "nome": info["nome_oficial"],
            "quantidade_gramas": quantidade_g,
            "kcal": round(info["kcal"], 2),
            "prot": round(info["prot"], 2),
            "carb": round(info["carb"], 2),
            "gord": round(info["gord"], 2),
            "status": info["status"],
            "justificativa": info.get("justificativa")
        }

        itens_calculados.append(item)

        total["kcal"] += info["kcal"]
        total["prot"] += info["prot"]
        total["carb"] += info["carb"]
        total["gord"] += info["gord"]

    total = {
        chave: round(valor, 2)
        for chave, valor in total.items()
    }

    return {
        "itens": itens_calculados,
        "totais": total,
        "pendencias": pendencias
    }


# =========================
# VALIDAÇÃO DA REFEIÇÃO
# =========================

def validar_refeicao_com_saldo(
    resultado_nutricional,
    saldo_restante,
    tolerancia=0.05
):

    totais = resultado_nutricional["totais"]

    comparacoes = {
        "calorias": (
            totais["kcal"],
            saldo_restante["calorias"]
        ),
        "proteinas": (
            totais["prot"],
            saldo_restante["proteinas_g"]
        ),
        "carboidratos": (
            totais["carb"],
            saldo_restante["carboidratos_g"]
        ),
        "gorduras": (
            totais["gord"],
            saldo_restante["gorduras_g"]
        )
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

    validacao_completa = (
        len(resultado_nutricional["pendencias"]) == 0
    )

    return {
        "aprovada": (
            len(excedentes) == 0 and validacao_completa
        ),
        "validacao_completa": validacao_completa,
        "excedentes": excedentes,
        "pendencias": resultado_nutricional["pendencias"]
    }