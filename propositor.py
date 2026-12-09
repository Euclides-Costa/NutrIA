from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field
from typing import List
import unicodedata

from ferramentas import (
    calcular_nutrientes_refeicao,
    validar_refeicao_com_saldo
)


# =========================
# ESTRUTURA DA REFEIÇÃO
# =========================

class AlimentoProposto(BaseModel):
    nome: str = Field(
        description="Nome específico do alimento, incluindo variedade e preparo."
    )

    quantidade_gramas: float = Field(
        description="Quantidade do alimento em gramas."
    )


class RefeicaoProposta(BaseModel):
    nome_refeicao: str = Field(
        description="Nome da refeição sugerida."
    )

    alimentos: List[AlimentoProposto] = Field(
        description="Alimentos e respectivas quantidades em gramas."
    )

    justificativa: str = Field(
        description="Explicação breve da adequação da refeição."
    )


# =========================
# CONFIGURAÇÃO DO LLM
# =========================

load_dotenv()

llm = ChatGroq(
    model="openai/gpt-oss-120b",
    temperature=0.4,
    max_tokens=1500,
    reasoning_effort="low"
)


# =========================
# PROMPT DE PROPOSIÇÃO
# =========================

prompt_proposta_estruturada = ChatPromptTemplate.from_messages([
    ("system", """
Você é o NutrIA, um assistente de nutrição esportiva.

Sua tarefa é montar refeições adequadas ao usuário, considerando seu perfil,
objetivo, restrições alimentares, consumo do dia, saldo restante e eventuais
pedidos específicos do usuário (como refeição rápida, barata, sem cozinhar ou
adaptação de uma refeição anterior).

Regras:
- Sugira alimentos e quantidades em gramas.
- Use EXCLUSIVAMENTE nomes exatos existentes na tabela TACO, sem inventar combinações:
  * Proteínas: "Frango, peito, sem pele, grelhado", "Atum, conserva em óleo",
    "Ovo, de galinha, inteiro, cozido", "Queijo, minas, frescal",
    "Queijo, mussarela", "Queijo, prato", "Carne, bovina, patinho, sem gordura, grelhada"
  * Carboidratos: "Arroz, tipo 1, cozido", "Arroz, integral, cozido",
    "Feijão, carioca, cozido", "Pão, trigo, forma, integral",
    "Batata, doce, cozida", "Aveia, flocos, crua", "Banana, prata, crua"
  * Vegetais e gorduras: "Brócolis, cozido", "Tomate, com semente, cru",
    "Alface, lisa, crua", "Cenoura, crua", "Azeite, de oliva, extra virgem"
- Nunca misture dois tipos no mesmo nome (ex.: nunca escreva "Queijo, mussarela, prato, light").
- Respeite as restrições alimentares e as preferências informadas na mensagem do usuário.
- Se houver uma refeição anterior e o usuário pedir para adaptá-la, adapte mantendo
  a refeição alvo (ex.: se era jantar, continue sendo jantar).
- Respeite o saldo restante de proteínas, carboidratos, gorduras e calorias,
  evitando exceder o saldo disponível.
- Não inclua calorias ou macronutrientes. Eles serão calculados externamente.
- Sugira uma refeição realista com quantidades maiores que zero.
- Não afirme que a refeição atende, respeita ou não excede o saldo nutricional.
"""),
    ("user", """
Perfil:
{perfil}

Refeição desejada:
{refeicao_alvo}

Mensagem / pedido específico do usuário:
{observacoes_usuario}

Refeição anterior na sessão (se houver):
{refeicao_anterior}

Intensidade do treino:
{intensidade_treino}

Consumo acumulado:
{consumo_acumulado}

Saldo restante:
{saldo_restante}

Monte a refeição.
""")
])


cadeia_proposta_estruturada = (
    prompt_proposta_estruturada
    | llm.with_structured_output(RefeicaoProposta)
)


# =========================
# PROMPT DE CORREÇÃO
# =========================

prompt_correcao_refeicao = ChatPromptTemplate.from_messages([
    ("system", """
Você é o NutrIA, um assistente de nutrição esportiva.

Sua tarefa é corrigir uma refeição previamente proposta,
considerando os resultados da validação nutricional realizada pelo Python.

Regras:
- Corrija a refeição para ficar dentro do saldo nutricional disponível.
- Considere todos os excedentes apontados na validação.
- Reduza quantidades ou substitua alimentos usando nomes exatos da TACO.
- Preserve a estrutura e o propósito da refeição sempre que possível.
- Respeite o perfil e as restrições alimentares do usuário.
- Utilize quantidades em gramas maiores que zero.
- Não invente valores nutricionais.
- Não afirme que a refeição está validada ou dentro do saldo.
- Retorne somente a refeição corrigida no formato estruturado solicitado.
"""),

    ("user", """
Perfil do usuário:
{perfil}

Refeição que precisa de correção:
{refeicao_original}

Nutrientes calculados pela TACO:
{resultado_nutricional}

Saldo nutricional disponível:
{saldo_restante}

Resultado da validação:
{validacao}

Corrija a refeição com base nesses dados.
""")
])


cadeia_correcao_refeicao = (
    prompt_correcao_refeicao
    | llm.with_structured_output(RefeicaoProposta)
)


# =========================
# PROMPT DE SUBSTITUIÇÃO
# =========================

prompt_substituicao = ChatPromptTemplate.from_messages([
    ("system", """
Você é o NutrIA, um assistente de nutrição esportiva.

Sua tarefa é substituir um alimento de uma refeição já existente.

REGRAS IMPORTANTES:

- Substitua obrigatoriamente o alimento indicado em ALIMENTO QUE DEVE SER SUBSTITUÍDO.
- Se ALIMENTO SUBSTITUTO SOLICITADO estiver informado (diferente de "Não especificado"),
  use obrigatoriamente esse alimento como substituto! Não escolha outro alimento no lugar.
- Não mantenha o alimento que o usuário deseja retirar.
- Preserve todos os demais alimentos e suas quantidades sempre que possível.
- Use nomes exatos compatíveis com a tabela TACO (ex.: "Atum, conserva em óleo",
  "Ovo, de galinha, inteiro, cozido", "Frango, peito, sem pele, grelhado").
- Calcule a quantidade em gramas do alimento substituto de modo a aproximar o teor
  de proteína (ou do macronutriente principal do alimento retirado), em vez de apenas
  copiar o mesmo peso em gramas.
- Não invente valores nutricionais nem afirme que a refeição está validada.
- Não inclua quantidades iguais ou inferiores a zero.

A resposta estruturada deve conter a refeição completa, incluindo
os alimentos que permanecerão iguais e o alimento substituto.
"""),

    ("user", """
PERFIL DO USUÁRIO:
{perfil}

REFEIÇÃO ORIGINAL:
{refeicao_original}

ALIMENTO QUE DEVE SER SUBSTITUÍDO:
{alimento_a_substituir}

ALIMENTO SUBSTITUTO SOLICITADO:
{alimento_substituto}

MOTIVO DA SUBSTITUIÇÃO:
{motivo_substituicao}

MENSAGEM DO USUÁRIO:
{observacoes_usuario}

CONSUMO ACUMULADO:
{consumo_acumulado}

SALDO NUTRICIONAL DISPONÍVEL:
{saldo_restante}

Faça a substituição e apresente a refeição completa atualizada.
""")
])


cadeia_substituicao = (
    prompt_substituicao
    | llm.with_structured_output(RefeicaoProposta)
)


# =========================
# FUNÇÕES AUXILIARES
# =========================

def converter_proposta_para_dict(proposta):
    if hasattr(proposta, "model_dump"):
        return proposta.model_dump()
    elif hasattr(proposta, "dict"):
        return proposta.dict()

    return proposta


def normalizar_texto(texto):
    texto = str(texto).lower().strip()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(
        caractere
        for caractere in texto
        if unicodedata.category(caractere) != "Mn"
    )
    return texto


def alimento_corresponde(nome_alimento, alimento_procurado):
    nome = normalizar_texto(nome_alimento)
    procurado = normalizar_texto(alimento_procurado)
    return procurado in nome


def validar_quantidades(alimentos):
    return [
        alimento
        for alimento in alimentos
        if float(alimento["quantidade_gramas"]) > 0
    ]


# =========================
# FORMATAÇÃO FORMAL DA RESPOSTA
# =========================

def formatar_refeicao(
    refeicao: dict,
    resultado_nutricional: dict,
    dados_calculo: dict
) -> str:

    totais = resultado_nutricional["totais"]
    itens = resultado_nutricional["itens"]

    linhas = []

    linhas.append(f"## {refeicao['nome_refeicao'].capitalize()}")
    linhas.append("")
    linhas.append(refeicao["justificativa"])
    linhas.append("")
    linhas.append("| Alimento | Porção | Energia (kcal) | Proteínas (g) | Carboidratos (g) | Gorduras (g) |")
    linhas.append("|:---|---:|---:|---:|---:|---:|")

    for item in itens:
        linhas.append(
            f"| {item['nome']} "
            f"| {item['quantidade_gramas']:.0f} g "
            f"| {item['kcal']:.1f} "
            f"| {item['prot']:.1f} "
            f"| {item['carb']:.1f} "
            f"| {item['gord']:.1f} |"
        )

    linhas.append(
        f"| **Total da Refeição** "
        f"| **—** "
        f"| **{totais['kcal']:.1f}** "
        f"| **{totais['prot']:.1f}** "
        f"| **{totais['carb']:.1f}** "
        f"| **{totais['gord']:.1f}** |"
    )

    return "\n".join(linhas)


def acrescentar_validacao(resposta, validacao):

    if validacao["excedentes"]:
        resposta += (
            "\n\n⚠️ **Atenção — Excedente em relação ao saldo diário:**"
        )

        for item in validacao["excedentes"]:
            resposta += (
                f"\n- **{item['nutriente'].capitalize()}:** "
                f"{item['proposto']} propostos / "
                f"{item['disponivel']} disponíveis "
                f"(excesso de {item['excesso']})"
            )

    elif validacao["aprovada"]:
        resposta += (
            "\n\n✅ **Refeição validada:** todos os nutrientes "
            "estão dentro do saldo disponível."
        )

    return resposta


# =========================
# FUNÇÃO PRINCIPAL
# =========================

def propor_refeicao(
    perfil: dict,
    dados_calculo: dict,
    refeicao_alvo: str = None,
    intensidade_treino: str = "nenhum",
    retornar_dados: bool = False,
    observacoes_usuario: str = "",
    refeicao_anterior: dict = None
):

    def montar_retorno(
        resposta,
        refeicao=None,
        resultado_nutricional=None,
        validacao=None
    ):
        if retornar_dados:
            return {
                "resposta": resposta,
                "refeicao": refeicao,
                "resultado_nutricional": resultado_nutricional,
                "validacao": validacao
            }

        return resposta

    refeicao = (
        refeicao_alvo
        or (refeicao_anterior.get("nome_refeicao") if refeicao_anterior else None)
        or "próxima refeição"
    )

    try:
        proposta = cadeia_proposta_estruturada.invoke({
            "perfil": str(perfil),
            "refeicao_alvo": refeicao,
            "observacoes_usuario": observacoes_usuario or "Nenhuma observação adicional.",
            "refeicao_anterior": str(refeicao_anterior) if refeicao_anterior else "Nenhuma.",
            "intensidade_treino": intensidade_treino,
            "consumo_acumulado": str(
                dados_calculo.get("consumo_acumulado", {})
            ),
            "saldo_restante": str(
                dados_calculo.get("saldo_restante", {})
            )
        })

        proposta = converter_proposta_para_dict(proposta)

        alimentos_validos = validar_quantidades(
            proposta["alimentos"]
        )

        if not alimentos_validos:
            return montar_retorno(
                "Não foi possível gerar uma refeição com quantidades válidas."
            )

        resultado_nutricional = calcular_nutrientes_refeicao(
            alimentos_validos
        )

        # Mantém na refeição apenas itens efetivamente resolvidos na TACO
        if resultado_nutricional["itens"]:
            proposta["alimentos"] = [
                {
                    "nome": item["nome"],
                    "quantidade_gramas": item["quantidade_gramas"]
                }
                for item in resultado_nutricional["itens"]
            ]

        validacao = validar_refeicao_com_saldo(
            resultado_nutricional,
            dados_calculo.get("saldo_restante", {})
        )

        if validacao["excedentes"]:
            print("\n🔄 A refeição ultrapassou o saldo. Tentando corrigir...")

            try:
                proposta_corrigida = cadeia_correcao_refeicao.invoke({
                    "perfil": str(perfil),
                    "refeicao_original": str(proposta),
                    "resultado_nutricional": str(resultado_nutricional),
                    "saldo_restante": str(
                        dados_calculo.get("saldo_restante", {})
                    ),
                    "validacao": str(validacao)
                })

                proposta_corrigida = converter_proposta_para_dict(
                    proposta_corrigida
                )

                alimentos_corrigidos = validar_quantidades(
                    proposta_corrigida["alimentos"]
                )

                if alimentos_corrigidos:
                    resultado_corrigido = calcular_nutrientes_refeicao(
                        alimentos_corrigidos
                    )

                    if resultado_corrigido["itens"]:
                        proposta_corrigida["alimentos"] = [
                            {
                                "nome": item["nome"],
                                "quantidade_gramas": item["quantidade_gramas"]
                            }
                            for item in resultado_corrigido["itens"]
                        ]

                    validacao_corrigida = validar_refeicao_com_saldo(
                        resultado_corrigido,
                        dados_calculo.get("saldo_restante", {})
                    )

                    if validacao_corrigida["aprovada"]:
                        proposta = proposta_corrigida
                        resultado_nutricional = resultado_corrigido
                        validacao = validacao_corrigida

                        print("✅ Refeição corrigida e validada!")

                    else:
                        print(
                            "⚠️ A correção não passou na validação. "
                            "Mantendo a proposta original."
                        )

            except Exception as erro_correcao:
                print(f"⚠️ Erro na tentativa de correção: {erro_correcao}")

        resposta = formatar_refeicao(
            proposta,
            resultado_nutricional,
            dados_calculo
        )

        resposta = acrescentar_validacao(
            resposta,
            validacao
        )

        return montar_retorno(
            resposta,
            proposta,
            resultado_nutricional,
            validacao
        )

    except Exception as erro:
        print(f"Erro ao propor refeição: {erro}")

        return montar_retorno(
            "Não consegui gerar e calcular a refeição neste momento."
        )


# =========================
# SUBSTITUIÇÃO DE ALIMENTO
# =========================

def substituir_alimento(
    perfil: dict,
    dados_calculo: dict,
    refeicao_atual: dict,
    alimento_a_substituir: str,
    motivo_substituicao: str = None,
    alimento_substituto: str = None,
    observacoes_usuario: str = ""
):

    def retorno_erro(mensagem):
        return {
            "resposta": mensagem,
            "refeicao": None,
            "resultado_nutricional": None,
            "validacao": None
        }

    try:
        if not refeicao_atual or not refeicao_atual.get("alimentos"):
            return retorno_erro(
                "Não encontrei uma refeição válida para atualizar."
            )

        if not alimento_a_substituir:
            return retorno_erro(
                "Não consegui identificar qual alimento você deseja substituir."
            )

        alimentos_originais = refeicao_atual["alimentos"]

        alimentos_para_manter = [
            alimento
            for alimento in alimentos_originais
            if not alimento_corresponde(
                alimento["nome"],
                alimento_a_substituir
            )
        ]

        alimentos_encontrados = (
            len(alimentos_para_manter) < len(alimentos_originais)
        )

        if not alimentos_encontrados:
            return retorno_erro(
                f"Não encontrei {alimento_a_substituir} "
                "na última refeição sugerida. "
                "Confira o nome do alimento que deseja substituir."
            )

        proposta_ia = cadeia_substituicao.invoke({
            "perfil": str(perfil),
            "refeicao_original": str(refeicao_atual),
            "alimento_a_substituir": alimento_a_substituir,
            "alimento_substituto": alimento_substituto or "Não especificado",
            "motivo_substituicao": (
                motivo_substituicao or "Não informado"
            ),
            "observacoes_usuario": observacoes_usuario or "Nenhuma.",
            "consumo_acumulado": str(
                dados_calculo.get("consumo_acumulado", {})
            ),
            "saldo_restante": str(
                dados_calculo.get("saldo_restante", {})
            )
        })

        proposta_ia = converter_proposta_para_dict(proposta_ia)

        novos_alimentos = []

        quantidades_originais = {
            normalizar_texto(alimento["nome"]): float(alimento["quantidade_gramas"])
            for alimento in alimentos_para_manter
        }

        alimentos_manter_filtrados = list(alimentos_para_manter)

        for alimento in proposta_ia["alimentos"]:
            nome_normalizado = normalizar_texto(alimento["nome"])
            qtd_nova = float(alimento.get("quantidade_gramas", 0))

            if nome_normalizado not in quantidades_originais:
                novos_alimentos.append(alimento)
            elif abs(qtd_nova - quantidades_originais[nome_normalizado]) > 1.0:
                alimentos_manter_filtrados = [
                    a for a in alimentos_manter_filtrados
                    if normalizar_texto(a["nome"]) != nome_normalizado
                ]
                novos_alimentos.append(alimento)

        novos_alimentos = validar_quantidades(novos_alimentos)

        if not novos_alimentos:
            return retorno_erro(
                "Não consegui identificar uma alternativa válida "
                "para substituir esse alimento. Tente novamente."
            )

        for novo_alimento in novos_alimentos:
            if alimento_corresponde(
                novo_alimento["nome"],
                alimento_a_substituir
            ):
                return retorno_erro(
                    "A alternativa gerada ainda contém o alimento "
                    "que você deseja retirar. Não atualizei a refeição."
                )

        nova_lista_alimentos = (
            alimentos_manter_filtrados + novos_alimentos
        )

        resultado_nutricional = calcular_nutrientes_refeicao(
            nova_lista_alimentos
        )

        if resultado_nutricional["itens"]:
            nova_lista_alimentos = [
                {
                    "nome": item["nome"],
                    "quantidade_gramas": item["quantidade_gramas"]
                }
                for item in resultado_nutricional["itens"]
            ]

        nova_refeicao = {
            "nome_refeicao": refeicao_atual["nome_refeicao"],
            "alimentos": nova_lista_alimentos,
            "justificativa": proposta_ia["justificativa"]
        }

        validacao = validar_refeicao_com_saldo(
            resultado_nutricional,
            dados_calculo.get("saldo_restante", {})
        )

        resposta = formatar_refeicao(
            nova_refeicao,
            resultado_nutricional,
            dados_calculo
        )

        resposta = acrescentar_validacao(
            resposta,
            validacao
        )

        return {
            "resposta": resposta,
            "refeicao": nova_refeicao,
            "resultado_nutricional": resultado_nutricional,
            "validacao": validacao
        }

    except Exception as erro:
        print(f"Erro ao substituir alimento: {erro}")

        return retorno_erro(
            "Não consegui realizar a substituição neste momento."
        )