
import json
import os
import re
import sqlite3
import unicodedata
import requests

from datetime import datetime
from typing import Optional
from urllib.parse import urlparse, urlunparse

from dotenv import load_dotenv
from pydantic import BaseModel
from langchain_groq import ChatGroq


load_dotenv()

DB_PATH = "nutria.db"


# =========================
# MODELO DE DADOS EXTRAÍDOS
# =========================

class ProdutoExtraido(BaseModel):
    produto_identificado: bool = False

    marca: Optional[str] = None
    modelo: Optional[str] = None
    sabor: Optional[str] = None

    porcao_g: Optional[float] = None
    calorias: Optional[float] = None
    proteinas_g: Optional[float] = None
    carboidratos_g: Optional[float] = None
    gorduras_g: Optional[float] = None

    evidencia_porcao: Optional[str] = None
    evidencia_calorias: Optional[str] = None
    evidencia_proteinas: Optional[str] = None
    evidencia_carboidratos: Optional[str] = None
    evidencia_gorduras: Optional[str] = None

    url_fonte: Optional[str] = None


# =========================
# NORMALIZAÇÃO
# =========================

def normalizar(texto):
    texto = str(texto or "").lower().strip()
    texto = unicodedata.normalize("NFKD", texto)

    texto = "".join(
        c for c in texto
        if not unicodedata.combining(c)
    )

    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def normalizar_marca(marca):
    marca = normalizar(marca)

    aliases = {
        "growth": "growth supplements",
        "growth supplements": "growth supplements"
    }

    return aliases.get(marca, marca)


def normalizar_modelo(modelo):
    modelo = normalizar(modelo)

    modelo = re.sub(
        r"^(100\s*)?whey(\s+protein)?\s+",
        "",
        modelo
    )

    if modelo:
        modelo = "whey " + modelo

    return modelo


def normalizar_sabor(sabor):
    return normalizar(sabor)


def gerar_chave_produto(marca, modelo, sabor=None):
    return "|".join([
        normalizar_marca(marca),
        normalizar_modelo(modelo),
        normalizar_sabor(sabor)
    ])


# =========================
# BANCO DE PRODUTOS
# =========================

def inicializar_catalogo():
    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS produtos_nutricionais (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chave_produto TEXT NOT NULL UNIQUE,
                marca TEXT NOT NULL,
                modelo TEXT NOT NULL,
                sabor TEXT,
                porcao_g REAL NOT NULL,
                calorias_100g REAL NOT NULL,
                proteinas_100g REAL NOT NULL,
                carboidratos_100g REAL NOT NULL,
                gorduras_100g REAL NOT NULL,
                fonte_url TEXT NOT NULL,
                fonte_tipo TEXT NOT NULL,
                data_consulta TEXT NOT NULL
            )
        """)

        conn.commit()

    finally:
        conn.close()


def produto_corresponde(row, marca, modelo, sabor=None):
    return (
        normalizar_marca(row["marca"]) == normalizar_marca(marca)
        and normalizar_modelo(row["modelo"]) == normalizar_modelo(modelo)
        and normalizar_sabor(row["sabor"]) == normalizar_sabor(sabor)
    )


def buscar_produto_salvo(marca, modelo, sabor=None):
    inicializar_catalogo()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        cursor = conn.execute("""
            SELECT *
            FROM produtos_nutricionais
        """)

        for resultado in cursor.fetchall():
            if produto_corresponde(
                resultado,
                marca,
                modelo,
                sabor
            ):
                print(
                    "   💾 Produto encontrado no catálogo:",
                    resultado["marca"],
                    resultado["modelo"],
                    resultado["sabor"]
                )

                return dict(resultado)

        return None

    finally:
        conn.close()


def buscar_produtos_por_marca_sabor(marca, sabor=None):
    """
    Busca produtos no catálogo usando marca e, quando informado,
    sabor. Não escolhe arbitrariamente quando existem vários resultados.
    """

    if not marca:
        return []

    inicializar_catalogo()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        cursor = conn.execute("""
            SELECT *
            FROM produtos_nutricionais
        """)

        resultados = []

        for row in cursor.fetchall():

            if (
                normalizar_marca(row["marca"])
                != normalizar_marca(marca)
            ):
                continue

            if (
                sabor
                and normalizar_sabor(row["sabor"])
                != normalizar_sabor(sabor)
            ):
                continue

            resultados.append(dict(row))

        return resultados

    finally:
        conn.close()


def salvar_produto(produto):
    inicializar_catalogo()

    chave = gerar_chave_produto(
        produto["marca"],
        produto["modelo"],
        produto.get("sabor")
    )

    porcao = produto["porcao_g"]

    if porcao <= 0:
        raise ValueError("Porção inválida para salvar o produto.")

    fator = 100.0 / porcao

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        cursor = conn.execute("""
            SELECT *
            FROM produtos_nutricionais
        """)

        produto_existente = None

        for row in cursor.fetchall():
            if produto_corresponde(
                row,
                produto["marca"],
                produto["modelo"],
                produto.get("sabor")
            ):
                produto_existente = row
                break

        valores = (
            produto["marca"],
            produto["modelo"],
            produto.get("sabor"),
            porcao,
            produto["calorias"] * fator,
            produto["proteinas_g"] * fator,
            produto["carboidratos_g"] * fator,
            produto["gorduras_g"] * fator,
            produto["fonte_url"],
            produto["fonte_tipo"],
            datetime.now().isoformat(timespec="seconds")
        )

        if produto_existente:
            conn.execute("""
                UPDATE produtos_nutricionais
                SET
                    marca = ?,
                    modelo = ?,
                    sabor = ?,
                    porcao_g = ?,
                    calorias_100g = ?,
                    proteinas_100g = ?,
                    carboidratos_100g = ?,
                    gorduras_100g = ?,
                    fonte_url = ?,
                    fonte_tipo = ?,
                    data_consulta = ?
                WHERE id = ?
            """, valores + (produto_existente["id"],))

            print("   🔄 Produto existente atualizado no catálogo.")

        else:
            conn.execute("""
                INSERT INTO produtos_nutricionais (
                    chave_produto,
                    marca,
                    modelo,
                    sabor,
                    porcao_g,
                    calorias_100g,
                    proteinas_100g,
                    carboidratos_100g,
                    gorduras_100g,
                    fonte_url,
                    fonte_tipo,
                    data_consulta
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                chave,
                produto["marca"],
                produto["modelo"],
                produto.get("sabor"),
                porcao,
                produto["calorias"] * fator,
                produto["proteinas_g"] * fator,
                produto["carboidratos_g"] * fator,
                produto["gorduras_g"] * fator,
                produto["fonte_url"],
                produto["fonte_tipo"],
                datetime.now().isoformat(timespec="seconds")
            ))

            print("   💾 Novo produto salvo no catálogo.")

        conn.commit()

    finally:
        conn.close()


# =========================
# VALIDAÇÃO DE DOMÍNIOS
# =========================

DOMINIOS_OFICIAIS = {
    "growth supplements": [
        "gsuplementos.com.br"
    ]
}


def fonte_eh_oficial(url, marca):
    try:
        dominio = (urlparse(url).hostname or "").lower()
        dominio = dominio.removeprefix("www.")

        marca_normalizada = normalizar_marca(marca)

        dominios_marca = DOMINIOS_OFICIAIS.get(
            marca_normalizada,
            []
        )

        return any(
            dominio == permitido
            or dominio.endswith("." + permitido)
            for permitido in dominios_marca
        )

    except Exception:
        return False


# =========================
# NORMALIZAÇÃO DE URL
# =========================

def normalizar_url(url):
    try:
        partes = urlparse(url)

        return urlunparse((
            partes.scheme.lower(),
            partes.netloc.lower().removeprefix("www."),
            partes.path.rstrip("/"),
            "",
            "",
            ""
        ))

    except Exception:
        return str(url or "").strip()


# =========================
# BUSCA NA WEB
# =========================

def pesquisar_produto(marca, modelo, sabor=None):

    marca_normalizada = normalizar_marca(marca)
    modelo_normalizado = normalizar_modelo(modelo)
    sabor_normalizado = normalizar_sabor(sabor)

    if marca_normalizada != "growth supplements":
        return {
            "status": "nao_encontrado",
            "mensagem": "Marca ainda não possui estratégia de busca configurada."
        }

    if not modelo:
        return {
            "status": "identificacao_incompleta",
            "mensagem": "O modelo do produto precisa ser informado para a busca externa."
        }

    urls_diretas = []

    if (
        modelo_normalizado == "whey concentrado"
        and sabor_normalizado == "chocolate"
    ):
        urls_diretas = [
            "https://www.gsuplementos.com.br/100-whey-protein-concentrado-chocolate",
            "https://www.gsuplementos.com.br/100-whey-protein-concentrado-chocolate-1"
        ]

    fontes = []
    urls_tentadas = set()

    for url in urls_diretas:

        if normalizar_url(url) in urls_tentadas:
            continue

        urls_tentadas.add(normalizar_url(url))

        try:
            response = requests.get(
                url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
                    )
                },
                timeout=20
            )

            response.raise_for_status()

            from bs4 import BeautifulSoup

            soup = BeautifulSoup(
                response.text,
                "html.parser"
            )

            for elemento in soup([
                "script", "style", "noscript",
                "header", "footer", "nav"
            ]):
                elemento.decompose()

            texto = soup.get_text(
                separator=" ",
                strip=True
            )

            if len(texto) > 300:

                fontes.append({
                    "titulo": soup.title.get_text(strip=True)
                    if soup.title else modelo,
                    "url": response.url,
                    "conteudo": texto[:12000]
                })

                print(f"   ✅ Página direta acessada: {response.url}")
                print(f"   📄 Conteúdo extraído: {len(texto)} caracteres")

                break

        except Exception as erro:
            print(f"   ⚠️ Erro ao acessar página direta: {erro}")

    if not fontes:

        api_key = os.getenv("TAVILY_API_KEY")

        if not api_key:
            return {
                "status": "configuracao_ausente",
                "mensagem": "TAVILY_API_KEY não configurada."
            }

        query = (
            f'site:gsuplementos.com.br '
            f'"{modelo}" "{sabor or ""}" '
            f'tabela nutricional informação nutricional'
        )

        try:
            response = requests.post(
                "https://api.tavily.com/search",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "query": query,
                    "search_depth": "advanced",
                    "max_results": 5,
                    "include_raw_content": True,
                    "include_answer": False,
                    "topic": "general",
                    "country": "brazil"
                },
                timeout=30
            )

            response.raise_for_status()
            dados = response.json()

        except requests.RequestException as erro:
            print(f"Erro na busca do produto: {erro}")

            return {
                "status": "erro_busca",
                "mensagem": "Não foi possível consultar a busca externa."
            }

        for resultado in dados.get("results", []):

            url = resultado.get("url", "")

            if not fonte_eh_oficial(url, marca):
                continue

            texto = (
                resultado.get("raw_content")
                or resultado.get("content")
                or ""
            )

            if not texto:
                continue

            fontes.append({
                "titulo": resultado.get("title", ""),
                "url": url,
                "conteudo": texto[:12000]
            })

            print(f"   🌐 Fonte: {url}")

    if not fontes:
        return {
            "status": "nao_encontrado",
            "mensagem": "Não foi possível obter conteúdo da página do produto."
        }

    print(f"   🔎 Fontes úteis: {len(fontes)}")

    return {
        "status": "fontes_encontradas",
        "fontes": fontes
    }


# =========================
# EVIDÊNCIAS E VALIDAÇÃO
# =========================

def _numeros_do_texto(texto):
    encontrados = re.findall(
        r"(?<![a-zA-Z])\d+(?:[.,]\d+)?",
        str(texto or "")
    )

    return {
        round(float(valor.replace(",", ".")), 2)
        for valor in encontrados
    }


def _evidencia_valida(valor, evidencia, conteudo):

    if valor is None or not evidencia:
        return False

    evidencia_normalizada = normalizar(evidencia)
    conteudo_normalizado = normalizar(conteudo)

    if not evidencia_normalizada:
        return False

    if evidencia_normalizada not in conteudo_normalizado:
        return False

    numeros = _numeros_do_texto(evidencia)

    return any(
        abs(numero - float(valor)) <= 0.01
        for numero in numeros
    )


def _url_corresponde(url_a, url_b):
    return normalizar_url(url_a) == normalizar_url(url_b)


# =========================
# EXTRAÇÃO E VALIDAÇÃO
# =========================

def extrair_dados_rotulo(marca, modelo, sabor, fontes):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        print("⚠️ GROQ_API_KEY não configurada.")
        return None

    llm = ChatGroq(
        model="openai/gpt-oss-20b",
        temperature=0,
        api_key=api_key
    )

    fontes_relevantes = []

    for fonte in fontes:

        referencia = normalizar(
            fonte["titulo"] + " " +
            fonte["url"] + " " +
            fonte["conteudo"][:1500]
        )

        modelo_encontrado = (
            normalizar_modelo(modelo)
            in normalizar_modelo(referencia)
            or normalizar(modelo) in referencia
        )

        sabor_encontrado = (
            not sabor or normalizar(sabor) in referencia
        )

        if modelo_encontrado and sabor_encontrado:
            fontes_relevantes.append(fonte)

    if fontes_relevantes:
        fontes_para_analise = fontes_relevantes
    else:
        fontes_para_analise = fontes

    fontes_oficiais = [
        fonte for fonte in fontes_para_analise
        if fonte_eh_oficial(fonte["url"], marca)
    ]

    if not fontes_oficiais:
        print("⚠️ Nenhuma fonte oficial encontrada.")
        return None

    fontes_para_analise = fontes_oficiais[:2]

    conteudo_fontes = "\n\n".join([
        (
            f"FONTE {indice}:\n"
            f"TÍTULO: {fonte['titulo']}\n"
            f"URL: {fonte['url']}\n"
            f"CONTEÚDO:\n{fonte['conteudo']}"
        )
        for indice, fonte in enumerate(fontes_para_analise, start=1)
    ])

    prompt = f"""
Você é um extrator de informações nutricionais.

PRODUTO SOLICITADO:
Marca: {marca}
Modelo: {modelo}
Sabor: {sabor or "não informado"}

FONTES OFICIAIS:
{conteudo_fontes}

TAREFA:
Encontre a tabela nutricional do produto solicitado.

Extraia os seguintes dados POR PORÇÃO:
- Porção em gramas.
- Calorias.
- Proteínas em gramas.
- Carboidratos em gramas.
- Gorduras totais em gramas.

REGRAS OBRIGATÓRIAS:
1. Utilize exclusivamente as informações presentes nas fontes.
2. Não invente, estime ou complete valores ausentes.
3. Não confunda valores por 100g com valores por porção.
4. Não utilize informações de outro produto ou sabor.
5. Confirme marca, modelo e sabor.
6. Cada evidência deve reproduzir um trecho da fonte que sustente o valor.
7. A evidência deve incluir o número correspondente.
8. A URL deve ser copiada exatamente da fonte utilizada.
9. Se não encontrar a informação, use null.
10. produto_identificado só pode ser true se conseguir confirmar
    que a fonte corresponde ao produto solicitado.
11. Não use valores de outra página para completar a tabela.
12. A marca Growth também pode aparecer como Growth Supplements.
13. O modelo Concentrado também pode aparecer como Whey Concentrado.

IMPORTANTE:
Não retorne o exemplo abaixo como resposta padrão.
Analise o conteúdo das fontes e preencha os campos somente
quando houver informação comprovável.

RETORNE SOMENTE JSON VÁLIDO, sem Markdown.

Estrutura:
{{
    "produto_identificado": true,
    "marca": "marca encontrada",
    "modelo": "modelo encontrado",
    "sabor": "sabor encontrado",
    "porcao_g": 0,
    "calorias": 0,
    "proteinas_g": 0,
    "carboidratos_g": 0,
    "gorduras_g": 0,
    "evidencia_porcao": "trecho literal da fonte",
    "evidencia_calorias": "trecho literal da fonte",
    "evidencia_proteinas": "trecho literal da fonte",
    "evidencia_carboidratos": "trecho literal da fonte",
    "evidencia_gorduras": "trecho literal da fonte",
    "url_fonte": "URL exata"
}}
"""

    try:
        resposta = llm.invoke(prompt)
        conteudo = resposta.content

        if isinstance(conteudo, list):
            partes = []

            for bloco in conteudo:
                if isinstance(bloco, dict):
                    partes.append(bloco.get("text", ""))
                elif isinstance(bloco, str):
                    partes.append(bloco)

            conteudo = "\n".join(partes)

        if not isinstance(conteudo, str):
            print("⚠️ A IA retornou conteúdo em formato inesperado.")
            print("Tipo recebido:", type(conteudo))
            return None

        correspondencia = re.search(
            r"\{[\s\S]*\}",
            conteudo
        )

        if not correspondencia:
            print("⚠️ A IA não retornou um JSON válido.")
            print("Resposta recebida:", conteudo[:1500])
            return None

        dados = json.loads(correspondencia.group(0))

        produto = ProdutoExtraido.model_validate(
            dados
        ).model_dump()

    except Exception as erro:
        print(f"Erro na extração nutricional: {erro}")
        return None

    print("\n========== RESPOSTA DA EXTRAÇÃO ==========")
    print(json.dumps(produto, ensure_ascii=False, indent=2))
    print("==========================================\n")

    if not produto.get("produto_identificado"):
        print("⚠️ Produto não identificado pela IA.")
        return None

    fonte = next(
        (
            item for item in fontes_para_analise
            if _url_corresponde(
                item["url"],
                produto.get("url_fonte")
            )
        ),
        None
    )

    if not fonte:
        print("⚠️ A URL retornada não corresponde às fontes analisadas.")
        print("URL retornada:", produto.get("url_fonte"))
        print("URLs disponíveis:")

        for item in fontes_para_analise:
            print(" -", item["url"])

        return None

    campos = [
        (
            "porcao_g",
            produto.get("porcao_g"),
            produto.get("evidencia_porcao")
        ),
        (
            "calorias",
            produto.get("calorias"),
            produto.get("evidencia_calorias")
        ),
        (
            "proteinas_g",
            produto.get("proteinas_g"),
            produto.get("evidencia_proteinas")
        ),
        (
            "carboidratos_g",
            produto.get("carboidratos_g"),
            produto.get("evidencia_carboidratos")
        ),
        (
            "gorduras_g",
            produto.get("gorduras_g"),
            produto.get("evidencia_gorduras")
        )
    ]

    evidencias_invalidas = []

    for nome, valor, evidencia in campos:

        valido = _evidencia_valida(
            valor,
            evidencia,
            fonte["conteudo"]
        )

        if not valido:
            evidencias_invalidas.append(nome)

            print(f"⚠️ Evidência inválida: {nome}")
            print(f"   Valor retornado: {valor}")
            print(f"   Evidência: {evidencia}")

    if evidencias_invalidas:
        print(
            "⚠️ Dados extraídos sem evidências suficientes. "
            "Campos reprovados:",
            ", ".join(evidencias_invalidas)
        )

        print("Fonte utilizada:", fonte["url"])
        return None

    porcao = produto.get("porcao_g")

    if porcao is None or porcao <= 0 or porcao > 300:
        print("⚠️ Porção inválida.")
        return None

    valores = [
        produto.get("calorias"),
        produto.get("proteinas_g"),
        produto.get("carboidratos_g"),
        produto.get("gorduras_g")
    ]

    if any(valor is None or valor < 0 for valor in valores):
        print("⚠️ Valores nutricionais ausentes ou inválidos.")
        return None

    energia_calculada = (
        produto["proteinas_g"] * 4
        + produto["carboidratos_g"] * 4
        + produto["gorduras_g"] * 9
    )

    if abs(energia_calculada - produto["calorias"]) > 35:
        print("⚠️ Valores nutricionais inconsistentes.")
        print("Energia declarada:", produto["calorias"])
        print("Energia calculada:", energia_calculada)
        return None

    if not fonte_eh_oficial(fonte["url"], marca):
        print("⚠️ Fonte não validada como oficial.")
        return None

    if normalizar_marca(produto.get("marca")) != normalizar_marca(marca):
        print("⚠️ Marca extraída diferente da marca solicitada.")
        return None

    if normalizar_modelo(produto.get("modelo")) != normalizar_modelo(modelo):
        print("⚠️ Modelo extraído diferente do modelo solicitado.")
        print("Modelo solicitado:", modelo)
        print("Modelo extraído:", produto.get("modelo"))
        return None

    if (
        sabor
        and normalizar_sabor(produto.get("sabor"))
        != normalizar_sabor(sabor)
    ):
        print("⚠️ Sabor extraído diferente do sabor solicitado.")
        return None

    print("✅ Rótulo nutricional validado com sucesso!")

    return {
        "status": "encontrado",
        "marca": "Growth Supplements",
        "modelo": normalizar_modelo(produto.get("modelo")),
        "sabor": produto.get("sabor") or sabor,
        "porcao_g": porcao,
        "calorias": produto["calorias"],
        "proteinas_g": produto["proteinas_g"],
        "carboidratos_g": produto["carboidratos_g"],
        "gorduras_g": produto["gorduras_g"],
        "fonte_url": fonte["url"],
        "fonte_tipo": "fabricante"
    }


# =========================
# FUNÇÃO PRINCIPAL
# =========================

def obter_ou_buscar_produto(marca, modelo=None, sabor=None):

    if not marca:
        return {
            "status": "identificacao_incompleta",
            "mensagem": "A marca do produto precisa ser informada."
        }

    print(
        f"\n🔎 Consultando produto: "
        f"{marca} | {modelo or 'modelo não informado'} | {sabor}"
    )

    # 1. Com modelo informado, busca o produto exato.
    if modelo:

        produto_salvo = buscar_produto_salvo(
            marca,
            modelo,
            sabor
        )

        if produto_salvo:
            return {
                "status": "encontrado",
                "produto": produto_salvo,
                "origem": "catalogo_local"
            }

    else:
        # 2. Sem modelo, tenta identificar pelo catálogo.
        candidatos = buscar_produtos_por_marca_sabor(
            marca,
            sabor
        )

        if len(candidatos) == 1:
            produto = candidatos[0]

            print(
                "   ✅ Produto identificado pelo catálogo "
                "usando marca e sabor:",
                produto["marca"],
                produto["modelo"],
                produto["sabor"]
            )

            return {
                "status": "encontrado",
                "produto": produto,
                "origem": "catalogo_local",
                "identificacao_automatica": True
            }

        if len(candidatos) > 1:
            opcoes = [
                {
                    "modelo": produto["modelo"],
                    "sabor": produto["sabor"]
                }
                for produto in candidatos
            ]

            print(
                "   ⚠️ Mais de um produto compatível no catálogo."
            )

            return {
                "status": "produto_ambiguo",
                "opcoes": opcoes,
                "mensagem": (
                    "Encontrei mais de um produto compatível. "
                    "Preciso confirmar o modelo."
                )
            }

        print(
            "   ⚠️ Nenhum produto único encontrado no catálogo "
            "com a marca e o sabor informados."
        )

        return {
            "status": "identificacao_incompleta",
            "mensagem": (
                "Não foi possível identificar um produto único "
                "com a marca e o sabor informados. "
                "Informe o modelo do whey."
            )
        }

    # 3. Se não estiver salvo, pesquisa na web.
    resultado_busca = pesquisar_produto(
        marca,
        modelo,
        sabor
    )

    if resultado_busca["status"] != "fontes_encontradas":
        return resultado_busca

    # 4. Extrai e valida os dados nutricionais.
    produto = extrair_dados_rotulo(
        marca,
        modelo,
        sabor,
        resultado_busca["fontes"]
    )

    if not produto:
        return {
            "status": "dados_nao_confirmados"
        }

    if produto["status"] != "encontrado":
        return produto

    # 5. Salva ou atualiza o produto.
    salvar_produto(produto)

    # 6. Recupera o registro persistido.
    produto_salvo = buscar_produto_salvo(
        marca,
        modelo,
        sabor
    )

    if not produto_salvo:
        print("⚠️ Produto validado, mas não foi recuperado do catálogo.")

        return {
            "status": "erro_catalogo",
            "mensagem": "Não foi possível recuperar o produto após salvá-lo."
        }

    return {
        "status": "encontrado",
        "produto": produto_salvo,
        "origem": "busca_web"
    }


# Inicializa o catálogo ao carregar o módulo.
inicializar_catalogo()
