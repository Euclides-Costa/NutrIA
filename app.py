import os
from uuid import uuid4

from flask import Flask, render_template, request, jsonify, session
from dotenv import load_dotenv
from langchain_groq import ChatGroq

from perfil_db import (
    init_db,
    obter_perfil_usuario,
    criar_perfil,
    limpar_consumo_hoje
)
from extrator import extrair_informacoes_relato
from ferramentas import calcular_saldo_macros
from busca_produtos import inicializar_catalogo
from propositor import propor_refeicao, substituir_alimento


load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", os.urandom(32))

api_key = os.getenv("GROQ_API_KEY")

refeicoes_por_sessao = {}


# =========================
# MODELO DE CONVERSAÇÃO
# =========================

llm_conversa = ChatGroq(
    model="openai/gpt-oss-20b",
    temperature=0.7,
    api_key=api_key
)


def responder_assistente(mensagem, perfil, contexto_adicional=""):

    prompt = f"""
Você é o NutrIA, um assistente de nutrição esportiva.

Seu papel é conversar com o usuário, esclarecer dúvidas e ajudá-lo
a compreender sua alimentação e seus hábitos.

INFORMAÇÕES DO USUÁRIO:
{perfil}

CONTEXTO ADICIONAL:
{contexto_adicional}

REGRAS:
- Converse de maneira natural, amigável e objetiva.
- Considere o perfil do usuário quando for relevante.
- Não sugira refeições automaticamente.
- Não invente informações nutricionais, valores ou cálculos.
- Escreva os números por extenso numérico claro (ex.: 1.553 kcal), sem abreviações ambíguas.
- Quando não tiver dados suficientes, explique isso.
- Não afirme que um alimento foi registrado sem confirmação do sistema.
- Não substitua a orientação de um profissional de saúde.
- Quando o usuário expressar fome, pergunte o que pretende comer.
- Não transforme disponibilidade de alimentos em pedido de sugestão.
- Só sugira refeições quando o usuário solicitar explicitamente.
- Evite listas longas quando uma resposta curta for suficiente.

MENSAGEM DO USUÁRIO:
{mensagem}
"""

    resposta = llm_conversa.invoke(prompt)

    return resposta.content


# =========================
# RESPOSTA DE REGISTRO
# =========================

def formatar_resposta_registro(calculo):
    """
    Monta a resposta utilizando exclusivamente os dados calculados
    pelo Python. O LLM não interpreta nem inventa os resultados.
    """

    alimentos = calculo.get("alimentos_calculados", [])
    pendencias = calculo.get("pendencias", [])
    estimativas = calculo.get("estimativas", [])
    consumo = calculo.get("consumo_acumulado", {})

    partes = []

    if alimentos:
        nomes = [
            item["alimento"]
            for item in alimentos
        ]

        partes.append(
            "Boa! Consegui registrar: "
            + ", ".join(nomes)
            + "."
        )
    else:
        partes.append(
            "Não consegui registrar nenhum alimento deste relato "
            "com os dados disponíveis."
        )

    produtos_identificados = [
        item for item in alimentos
        if item.get("produto")
    ]

    for item in produtos_identificados:
        produto = item["produto"]

        mensagem_produto = (
            f"Identifiquei o produto {produto['marca']} "
            f"{produto['modelo']}"
        )

        if produto.get("sabor"):
            mensagem_produto += (
                f", sabor {produto['sabor']}"
            )

        mensagem_produto += (
            f". Porção de referência: {produto['porcao_g']} g. "
            f"Fonte: {produto['fonte_url']}"
        )

        partes.append(mensagem_produto)

    if estimativas:
        descricoes = []

        for item in estimativas:
            descricoes.append(
                f"{item['alimento']} foi calculado usando "
                f"{item['referencia_utilizada']} como referência."
            )

        partes.append(
            "Alguns valores são estimativas: "
            + " ".join(descricoes)
        )

    if alimentos:
        calorias_operacao = sum(
            item["macros"]["kcal"]
            for item in alimentos
        )

        partes.append(
            "O consumo registrado nesta operação foi de "
            f"{calorias_operacao:.1f} kcal."
        )

    if pendencias:
        mensagens_pendencia = []

        for item in pendencias:
            nome = item["alimento"]
            motivo = item["motivo"]
            justificativa = item.get("justificativa")

            if motivo == "produto_identificacao_necessaria":
                mensagens_pendencia.append(
                    f"Para calcular o {nome}, preciso que você "
                    "informe a marca e o modelo do whey. "
                    "Se souber, informe também o sabor."
                )

            elif motivo == "dados_externos":
                mensagens_pendencia.append(
                    justificativa
                    or (
                        f"Não consegui confirmar os dados nutricionais "
                        f"de {nome}. Não registrei esse alimento."
                    )
                )

            elif motivo == "ambiguo":
                opcoes = item.get("opcoes", [])

                if opcoes:
                    mensagens_pendencia.append(
                        f"Preciso identificar melhor o alimento "
                        f"'{nome}'. As opções encontradas foram: "
                        + ", ".join(opcoes[:5])
                        + "."
                    )
                else:
                    mensagens_pendencia.append(
                        f"Preciso de mais detalhes sobre '{nome}'."
                    )

            elif motivo == "quantidade_indefinida":
                mensagens_pendencia.append(
                    f"Não consegui identificar a quantidade de {nome}."
                )

            else:
                mensagens_pendencia.append(
                    justificativa
                    or (
                        f"Não encontrei uma correspondência adequada "
                        f"para {nome} na tabela nutricional."
                    )
                )

        partes.append(" ".join(mensagens_pendencia))

    if consumo:
        partes.append(
            "Seu consumo acumulado hoje está em "
            f"{consumo.get('calorias', 0):.1f} kcal, "
            f"{consumo.get('proteinas_g', 0):.1f} g de proteínas, "
            f"{consumo.get('carboidratos_g', 0):.1f} g de carboidratos "
            f"e {consumo.get('gorduras_g', 0):.1f} g de gorduras."
        )

    return "\n\n".join(partes)


# =========================
# PÁGINA INICIAL
# =========================

@app.route("/")
def index():

    init_db()
    inicializar_catalogo()

    perfil = obter_perfil_usuario(1)

    precisa_onboarding = not bool(perfil)

    return render_template(
        "index.html",
        precisa_onboarding=precisa_onboarding,
        perfil=perfil
    )


# =========================
# ONBOARDING
# =========================

@app.route("/api/onboarding", methods=["POST"])
def onboarding():

    dados = request.json or {}

    restricoes = [
        r.strip()
        for r in dados.get("restricoes", "").split(",")
        if r.strip()
    ]

    criar_perfil(
        nome=dados["nome"],
        idade=int(dados["idade"]),
        peso=float(dados["peso"]),
        altura=float(dados["altura"]),
        objetivo=dados["objetivo"],
        restricoes=restricoes
    )

    return jsonify({"status": "sucesso"})


# =========================
# RESETAR CONSUMO DE HOJE
# =========================

@app.route("/api/resetar-dia", methods=["POST"])
def resetar_dia():

    perfil = obter_perfil_usuario(1)
    if not perfil:
        return jsonify({"erro": "Perfil não encontrado."}), 400

    limpar_consumo_hoje(perfil["user_id"])

    id_conversa = session.get("id_conversa")
    if id_conversa:
        refeicoes_por_sessao.pop(id_conversa, None)

    return jsonify({
        "status": "sucesso",
        "mensagem": "Consumo de hoje zerado com sucesso!"
    })


# =========================
# CHAT
# =========================

@app.route("/api/chat", methods=["POST"])
def chat():

    dados = request.json or {}

    if "id_conversa" not in session:
        session["id_conversa"] = str(uuid4())

    id_conversa = session["id_conversa"]

    refeicao_atual = refeicoes_por_sessao.get(id_conversa)

    relato = dados.get("mensagem", "").strip()

    perfil = obter_perfil_usuario(1)

    if not perfil:
        return jsonify({
            "erro": "Perfil de usuário não encontrado."
        }), 400

    if not relato:
        return jsonify({
            "erro": "Digite uma mensagem."
        }), 400

    # Atalho por texto para zerar o consumo acumulado do dia atual
    if relato.lower() in {"resetar dia", "limpar hoje", "zerar consumo", "zerar dia"}:
        limpar_consumo_hoje(perfil["user_id"])
        refeicoes_por_sessao.pop(id_conversa, None)
        return jsonify({
            "resposta": "✅ Consumo de hoje zerado com sucesso! Pode relatar suas refeições novamente.",
            "saldo": perfil["metas_diarias"],
            "pendencias": []
        })

    try:

        dados_extraidos = extrair_informacoes_relato(
            relato,
            api_key,
            refeicao_atual=refeicao_atual
        )

        print("\n========== DADOS EXTRAÍDOS ==========")
        print(dados_extraidos.model_dump())
        print("=====================================\n")

        intencao = dados_extraidos.intencao

        if intencao == "conversa":
            resposta = responder_assistente(
                relato,
                perfil
            )

            return jsonify({
                "resposta": resposta,
                "saldo": None,
                "pendencias": []
            })

        if intencao == "duvida_nutricional":
            calculo_atual = calcular_saldo_macros(
                perfil,
                [],
                dados_extraidos.intensidade_treino
            )

            resposta = responder_assistente(
                relato,
                perfil,
                contexto_adicional=(
                    "O usuário fez uma pergunta sobre nutrição ou saldo diário. "
                    "Responda de maneira educativa e não invente "
                    "valores nutricionais."
                )
            )

            return jsonify({
                "resposta": resposta,
                "saldo": calculo_atual["saldo_restante"],
                "pendencias": []
            })

        if (
            intencao == "registro_consumo"
            and dados_extraidos.registrar_consumo
        ):
            alimentos_para_registrar = (
                dados_extraidos.alimentos_consumidos
            )
        else:
            alimentos_para_registrar = []

        calculo = calcular_saldo_macros(
            perfil,
            alimentos_para_registrar,
            dados_extraidos.intensidade_treino
        )

        if intencao == "registro_consumo":
            resposta_final = formatar_resposta_registro(
                calculo
            )

        elif intencao == "sugestao_refeicao":
            resultado_proposta = propor_refeicao(
                perfil=perfil,
                dados_calculo=calculo,
                refeicao_alvo=dados_extraidos.proxima_refeicao_alvo,
                intensidade_treino=dados_extraidos.intensidade_treino,
                retornar_dados=True,
                observacoes_usuario=relato,
                refeicao_anterior=refeicao_atual
            )

            resposta_final = resultado_proposta["resposta"]

            if resultado_proposta.get("refeicao") is not None:
                refeicoes_por_sessao[id_conversa] = (
                    resultado_proposta["refeicao"]
                )

        elif intencao == "substituicao_alimento":
            if not refeicao_atual:
                resposta_final = (
                    "Ainda não tenho uma refeição recente para atualizar. "
                    "Peça primeiro uma sugestão de refeição e depois "
                    "me diga qual alimento deseja substituir."
                )

            elif not dados_extraidos.alimento_a_substituir:
                resposta_final = (
                    "Qual alimento da refeição você deseja substituir?"
                )

            else:
                resultado_substituicao = substituir_alimento(
                    perfil=perfil,
                    dados_calculo=calculo,
                    refeicao_atual=refeicao_atual,
                    alimento_a_substituir=(
                        dados_extraidos.alimento_a_substituir
                    ),
                    motivo_substituicao=(
                        dados_extraidos.motivo_substituicao
                    ),
                    alimento_substituto=(
                        dados_extraidos.alimento_substituto
                    ),
                    observacoes_usuario=relato
                )

                resposta_final = resultado_substituicao["resposta"]

                if resultado_substituicao.get("refeicao") is not None:
                    refeicoes_por_sessao[id_conversa] = (
                        resultado_substituicao["refeicao"]
                    )

        else:
            resposta_final = responder_assistente(
                relato,
                perfil
            )

        return jsonify({
            "resposta": resposta_final,
            "saldo": calculo["saldo_restante"],
            "pendencias": calculo.get("pendencias", [])
        })

    except Exception as erro:

        import traceback

        print("\n========== ERRO NO CHAT ==========")
        traceback.print_exc()
        print("==================================\n")

        return jsonify({
            "erro": "Ocorreu um erro ao processar sua mensagem."
        }), 500


# =========================
# INICIALIZAÇÃO
# =========================

if __name__ == "__main__":

    init_db()
    inicializar_catalogo()

    app.run(debug=True)