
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
objetivo, restrições alimentares, consumo do dia e saldo restante.

Regras:
- Sugira alimentos e quantidades em gramas.
- Prefira alimentos encontrados na tabela TACO.
- Seja específico sobre o alimento, variedade e preparo.
- Respeite as restrições alimentares.
- Considere o saldo restante, sem tentar consumir tudo em uma refeição.
- Não inclua calorias ou macronutrientes.
  Eles serão calculados externamente usando a TACO.
- Não invente informações ausentes no perfil.
- Sugira uma refeição realista.
- Não inclua quantidades iguais ou inferiores a zero.
- Não inclua alimentos ou ingredientes desnecessários.
- Não afirme que a refeição atende, respeita ou não excede o saldo nutricional. Essa verificação será feita posteriormente pelo Python.
"""),
    ("user", """
Perfil:
{perfil}

Refeição desejada:
{refeicao_alvo}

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
- Corrija a refeição para tentar ficar dentro do saldo nutricional disponível.
- Considere todos os excedentes apontados na validação.
- Reduza quantidades ou substitua alimentos, se necessário.
- Preserve a estrutura e o propósito da refeição sempre que possível.
- Respeite o perfil e as restrições alimentares do usuário.
- Utilize quantidades em gramas maiores que zero.
- Não invente valores nutricionais.
- Não afirme que a refeição está validada ou dentro do saldo.
  A validação será feita novamente pelo Python.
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

O usuário informou que não pode ou não deseja consumir determinado alimento.

Sua função é analisar a refeição completa e escolher uma alternativa
adequada, considerando o motivo da substituição e o contexto nutricional.

REGRAS IMPORTANTES:

- Substitua obrigatoriamente o alimento indicado.
- Não mantenha o alimento que o usuário deseja retirar.
- Não gere uma refeição completamente diferente.
- Preserve todos os demais alimentos e suas quantidades sempre que possível.
- Escolha uma alternativa que tenha função culinária e nutricional semelhante.
- Considere o perfil, objetivo, restrições e saldo nutricional do usuário.
- Prefira alimentos que possam ser identificados na tabela TACO.
- Considere a quantidade necessária da alternativa, não apenas a mesma
  quantidade em gramas do alimento original.
- Não invente valores nutricionais.
- Não inclua calorias ou macronutrientes.
- Não afirme que a refeição está nutricionalmente validada.
  O Python fará os cálculos e a validação.
- Não inclua quantidades iguais ou inferiores a zero.

SOBRE O MOTIVO:

- Se for alergia, exclua completamente o alimento indicado.
- Não escolha alimentos que contenham o alérgeno informado.
- Se houver incerteza sobre a segurança da alternativa para a alergia,
  não improvise: sinalize a incerteza na justificativa.
- Se for preferência pessoal, escolha uma alternativa que combine
  com a refeição e preserve seu propósito nutricional.
- Se for indisponibilidade, considere outra opção acessível.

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

MOTIVO DA SUBSTITUIÇÃO:
{motivo_substituicao}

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
# FORMATAÇÃO DA RESPOSTA
# =========================

def formatar_refeicao(
    refeicao: dict,
    resultado_nutricional: dict,
    dados_calculo: dict
) -> str:

    totais = resultado_nutricional["totais"]
    itens = resultado_nutricional["itens"]
    pendencias = resultado_nutricional["pendencias"]

    linhas = []

    linhas.append(f"## {refeicao['nome_refeicao'].capitalize()}")
    linhas.append("")
    linhas.append(refeicao["justificativa"])
    linhas.append("")
    linhas.append("### Alimentos")
    linhas.append("")
    linhas.append("| Alimento | Quantidade | kcal | Proteína | Carboidratos | Gordura |")
    linhas.append("|---|---:|---:|---:|---:|---:|")

    for item in itens:
        linhas.append(
            f"| {item['nome']} "
            f"| {item['quantidade_gramas']:.0f} g "
            f"| {item['kcal']:.1f} "
            f"| {item['prot']:.1f} g "
            f"| {item['carb']:.1f} g "
            f"| {item['gord']:.1f} g |"
        )

    linhas.append("")
    linhas.append("### Total calculado da refeição")
    linhas.append("")
    linhas.append(f"- **Calorias:** {totais['kcal']:.1f} kcal")
    linhas.append(f"- **Proteínas:** {totais['prot']:.1f} g")
    linhas.append(f"- **Carboidratos:** {totais['carb']:.1f} g")
    linhas.append(f"- **Gorduras:** {totais['gord']:.1f} g")

    if pendencias:
        linhas.append("")
        linhas.append("### Alimentos não calculados")
        linhas.append("")
        linhas.append(
            "Alguns alimentos não puderam ser identificados na TACO "
            "e, por isso, não foram incluídos nos totais:"
        )

        for pendencia in pendencias:
            linhas.append(
                f"- {pendencia['alimento']} "
                f"({pendencia['quantidade_gramas']} g)"
            )

        linhas.append("")
        linhas.append(
            "Os totais nutricionais acima são parciais, "
            "pois não incluem os alimentos pendentes."
        )

    return "\n".join(linhas)


def acrescentar_validacao(resposta, validacao):

    validacao_aprovada = (
        validacao["aprovada"]
        and validacao["validacao_completa"]
    )

    if not validacao["validacao_completa"]:
        resposta += "\n\n⚠️ **Validação nutricional incompleta**"
        resposta += (
            "\nNem todos os alimentos foram identificados na TACO. "
            "Os valores apresentados são parciais e não permitem "
            "validar a refeição completa."
        )

    if validacao["excedentes"]:
        resposta += (
            "\n\n⚠️ **A refeição ultrapassa o saldo disponível:**"
        )

        for item in validacao["excedentes"]:
            resposta += (
                f"\n- {item['nutriente'].capitalize()}: "
                f"{item['proposto']} propostos / "
                f"{item['disponivel']} disponíveis "
                f"(excesso de {item['excesso']})"
            )

    if validacao_aprovada:
        resposta += (
            "\n\n✅ Refeição validada: todos os nutrientes "
            "estão dentro do saldo disponível."
        )

    elif (
        validacao["validacao_completa"]
        and not validacao["aprovada"]
        and not validacao["excedentes"]
    ):
        resposta += (
            "\n\n⚠️ A refeição não foi aprovada na validação nutricional."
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
    retornar_dados: bool = False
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

    refeicao = refeicao_alvo or "próxima refeição"

    try:
        # 1. Gerar a refeição
        proposta = cadeia_proposta_estruturada.invoke({
            "perfil": str(perfil),
            "refeicao_alvo": refeicao,
            "intensidade_treino": intensidade_treino,
            "consumo_acumulado": str(
                dados_calculo.get("consumo_acumulado", {})
            ),
            "saldo_restante": str(
                dados_calculo.get("saldo_restante", {})
            )
        })

        proposta = converter_proposta_para_dict(proposta)

        # 2. Validar quantidades
        alimentos_validos = validar_quantidades(
            proposta["alimentos"]
        )

        if not alimentos_validos:
            return montar_retorno(
                "Não foi possível gerar uma refeição com quantidades válidas."
            )

        proposta["alimentos"] = alimentos_validos

        # 3. Calcular nutrientes
        resultado_nutricional = calcular_nutrientes_refeicao(
            alimentos_validos
        )

        # 4. Validar refeição
        validacao = validar_refeicao_com_saldo(
            resultado_nutricional,
            dados_calculo.get("saldo_restante", {})
        )

        # 5. Tentar corrigir excedentes
        if (
            validacao["excedentes"]
            and validacao["validacao_completa"]
        ):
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
                    proposta_corrigida["alimentos"] = alimentos_corrigidos

                    resultado_corrigido = calcular_nutrientes_refeicao(
                        alimentos_corrigidos
                    )

                    validacao_corrigida = validar_refeicao_com_saldo(
                        resultado_corrigido,
                        dados_calculo.get("saldo_restante", {})
                    )

                    if (
                        validacao_corrigida["aprovada"]
                        and validacao_corrigida["validacao_completa"]
                    ):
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

        # 6. Formatar resposta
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
    motivo_substituicao: str = None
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

        # 1. Encontrar o alimento na refeição original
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

        # 2. Pedir à IA uma nova versão da refeição
        proposta_ia = cadeia_substituicao.invoke({
            "perfil": str(perfil),
            "refeicao_original": str(refeicao_atual),
            "alimento_a_substituir": alimento_a_substituir,
            "motivo_substituicao": (
                motivo_substituicao or "Não informado"
            ),
            "consumo_acumulado": str(
                dados_calculo.get("consumo_acumulado", {})
            ),
            "saldo_restante": str(
                dados_calculo.get("saldo_restante", {})
            )
        })

        proposta_ia = converter_proposta_para_dict(proposta_ia)

        # 3. Identificar os alimentos novos sugeridos pela IA.
        # Os alimentos originais que não foram selecionados para
        # substituição serão preservados pelo Python.
        novos_alimentos = []

        nomes_originais = {
            normalizar_texto(alimento["nome"])
            for alimento in alimentos_para_manter
        }

        for alimento in proposta_ia["alimentos"]:
            nome_normalizado = normalizar_texto(alimento["nome"])

            if nome_normalizado not in nomes_originais:
                novos_alimentos.append(alimento)

        novos_alimentos = validar_quantidades(novos_alimentos)

        if not novos_alimentos:
            return retorno_erro(
                "Não consegui identificar uma alternativa válida "
                "para substituir esse alimento. Tente novamente."
            )

        # 4. Garantir que o alimento retirado não permaneça
        # na refeição, independentemente da resposta da IA.
        for novo_alimento in novos_alimentos:
            if alimento_corresponde(
                novo_alimento["nome"],
                alimento_a_substituir
            ):
                return retorno_erro(
                    "A alternativa gerada ainda contém o alimento "
                    "que você deseja retirar. Não atualizei a refeição."
                )

        # 5. Reconstruir a refeição:
        # alimentos originais preservados + novas alternativas
        nova_lista_alimentos = (
            alimentos_para_manter + novos_alimentos
        )

        nova_refeicao = {
            "nome_refeicao": refeicao_atual["nome_refeicao"],
            "alimentos": nova_lista_alimentos,
            "justificativa": proposta_ia["justificativa"]
        }

        # 6. Calcular novamente a refeição completa pela TACO
        resultado_nutricional = calcular_nutrientes_refeicao(
            nova_lista_alimentos
        )

        # 7. Validar novamente usando o saldo atual
        validacao = validar_refeicao_com_saldo(
            resultado_nutricional,
            dados_calculo.get("saldo_restante", {})
        )

        # 8. Montar a resposta atualizada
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
