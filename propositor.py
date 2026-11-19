from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field
from typing import List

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


def converter_proposta_para_dict(proposta):
    if hasattr(proposta, "model_dump"):
        return proposta.model_dump()
    elif hasattr(proposta, "dict"):
        return proposta.dict()

    return proposta

# =========================
# FUNÇÃO PRINCIPAL
# =========================

def propor_refeicao(
    perfil: dict,
    dados_calculo: dict,
    refeicao_alvo: str = None,
    intensidade_treino: str = "nenhum"
) -> str:

    refeicao = refeicao_alvo or "próxima refeição"

    try:
        # 1. LLM gera a refeição inicial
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
        alimentos_validos = [
            alimento
            for alimento in proposta["alimentos"]
            if alimento["quantidade_gramas"] > 0
        ]

        if not alimentos_validos:
            return "Não foi possível gerar uma refeição com quantidades válidas."

        # 3. Calcular os nutrientes da primeira proposta
        resultado_nutricional = calcular_nutrientes_refeicao(
            alimentos_validos
        )

        # 4. Validar a primeira proposta
        validacao = validar_refeicao_com_saldo(
            resultado_nutricional,
            dados_calculo.get("saldo_restante", {})
        )

        # 5. Tentar corrigir se houver excedentes e o cálculo estiver completo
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

                alimentos_corrigidos = [
                    alimento
                    for alimento in proposta_corrigida["alimentos"]
                    if alimento["quantidade_gramas"] > 0
                ]

                if alimentos_corrigidos:

                    # 6. Recalcular os nutrientes da refeição corrigida
                    resultado_corrigido = calcular_nutrientes_refeicao(
                        alimentos_corrigidos
                    )

                    # 7. Validar novamente usando o Python
                    validacao_corrigida = validar_refeicao_com_saldo(
                        resultado_corrigido,
                        dados_calculo.get("saldo_restante", {})
                    )

                    # Só substitui a proposta original se a correção
                    # estiver completamente calculada e aprovada.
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
                print("Mantendo a proposta original.")

        # 8. Montar resposta com a refeição final
        resposta = formatar_refeicao(
            proposta,
            resultado_nutricional,
            dados_calculo
        )

        # 9. Informar o resultado da validação final
        if not validacao["aprovada"]:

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

        else:
            resposta += (
                "\n\n✅ Refeição validada: todos os nutrientes "
                "estão dentro do saldo disponível."
            )

        return resposta

    except Exception as erro:
        print(f"Erro ao propor refeição: {erro}")
        return "Não consegui gerar e calcular a refeição neste momento."