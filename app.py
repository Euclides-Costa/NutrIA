
import os
from uuid import uuid4

from flask import Flask, render_template, request, jsonify, session
from dotenv import load_dotenv
from langchain_groq import ChatGroq

from perfil_db import init_db, obter_perfil_usuario, criar_perfil
from extrator import extrair_informacoes_relato
from ferramentas import calcular_saldo_macros
from propositor import propor_refeicao, substituir_alimento


load_dotenv()

app = Flask(__name__)
app.secret_key = os.urandom(32)

api_key = os.getenv("GROQ_API_KEY")

# Armazena a última refeição de cada sessão em memória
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
    """
    Gera respostas conversacionais sem acionar o propositor de refeições.
    """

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
- Quando não tiver dados suficientes, explique isso ao usuário.
- Não afirme que um alimento foi registrado se isso não estiver
  confirmado pelo sistema.
- Não substitua a orientação de um profissional de saúde.
- Quando o usuário expressar fome ou vontade de comer,
  converse e pergunte o que ele pretende comer.
- Pergunte também quais alimentos ele tem disponíveis,
  quando isso for relevante.
- Não sugira refeições espontaneamente.
- Não transforme automaticamente a disponibilidade de
  alimentos em um pedido de sugestão.
- Só acione sugestões de refeições quando o usuário
  solicitar explicitamente.

MENSAGEM DO USUÁRIO:
{mensagem}
"""

    resposta = llm_conversa.invoke(prompt)
    return resposta.content


# =========================
# PÁGINA INICIAL
# =========================

@app.route("/")
def index():
    init_db()
    perfil = obter_perfil_usuario(1)

    precisa_onboarding = True if not perfil else False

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
    dados = request.json

    restricoes = [
        r.strip()
        for r in dados.get("restricoes", "").split(",")
    ] if dados.get("restricoes") else []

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
# CHAT
# =========================

@app.route("/api/chat", methods=["POST"])
def chat():
    dados = request.json

    # 1. Identificar a conversa atual
    if "id_conversa" not in session:
        session["id_conversa"] = str(uuid4())

    id_conversa = session["id_conversa"]

    # 2. Recuperar a última refeição proposta nesta conversa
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

    try:
        # 3. Identificar a intenção e extrair informações
        dados_extraidos = extrair_informacoes_relato(
            relato,
            api_key,
            refeicao_atual=refeicao_atual
        )
        intencao = dados_extraidos.intencao

        # 4. Conversa informal
        if intencao == "conversa":
            resposta_final = responder_assistente(
                relato,
                perfil
            )

            return jsonify({
                "resposta": resposta_final.replace("\n", "<br>"),
                "saldo": None,
                "pendencias": []
            })

        # 5. Dúvidas nutricionais
        if intencao == "duvida_nutricional":
            resposta_final = responder_assistente(
                relato,
                perfil,
                contexto_adicional=(
                    "O usuário está fazendo uma pergunta sobre nutrição. "
                    "Responda de forma educativa, sem inventar valores "
                    "nutricionais ou apresentar cálculos não realizados."
                )
            )

            return jsonify({
                "resposta": resposta_final.replace("\n", "<br>"),
                "saldo": None,
                "pendencias": []
            })

        # 6. Preparar alimentos para o cálculo
        # Uma substituição nunca deve registrar consumo.
        if (
            dados_extraidos.registrar_consumo
            and intencao != "substituicao_alimento"
        ):
            alimentos_para_registrar = (
                dados_extraidos.alimentos_consumidos
            )
        else:
            alimentos_para_registrar = []

        # 7. Calcular consumo e saldo nutricional
        calculo = calcular_saldo_macros(
            perfil,
            alimentos_para_registrar,
            dados_extraidos.intensidade_treino
        )

        # 8. Registro de consumo
        if intencao == "registro_consumo":

            contexto = (
                "O usuário relatou um novo consumo alimentar. "
                "Os dados abaixo foram retornados pelo módulo "
                "de cálculo nutricional. Explique o resultado "
                "sem sugerir uma nova refeição.\n\n"
                f"Resultado do cálculo: {calculo}"
            )

            resposta_final = responder_assistente(
                relato,
                perfil,
                contexto
            )

        # 9. Sugestão de refeição
        elif intencao == "sugestao_refeicao":

            resultado_proposta = propor_refeicao(
                perfil=perfil,
                dados_calculo=calculo,
                refeicao_alvo=dados_extraidos.proxima_refeicao_alvo,
                intensidade_treino=dados_extraidos.intensidade_treino,
                retornar_dados=True
            )

            resposta_final = resultado_proposta["resposta"]

            # Guarda a refeição estruturada para possíveis substituições.
            if resultado_proposta.get("refeicao") is not None:
                refeicoes_por_sessao[id_conversa] = (
                    resultado_proposta["refeicao"]
                )

        # 10. Substituição de alimento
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
                    )
                )

                resposta_final = resultado_substituicao["resposta"]

                # Atualiza a refeição armazenada somente quando
                # a função retornar uma nova estrutura de refeição.
                if resultado_substituicao.get("refeicao") is not None:
                    refeicoes_por_sessao[id_conversa] = (
                        resultado_substituicao["refeicao"]
                    )

        # 11. Outras situações
        else:
            resposta_final = responder_assistente(
                relato,
                perfil
            )

        # 12. Retornar resposta para a interface
        return jsonify({
            "resposta": resposta_final,
            "saldo": calculo["saldo_restante"],
            "pendencias": calculo.get("pendencias", [])
        })

    except Exception as e:
        print(f"Erro no chat web: {e}")

        return jsonify({
            "erro": "Ocorreu um erro ao processar sua mensagem."
        }), 500


if __name__ == "__main__":
    app.run(debug=True)
