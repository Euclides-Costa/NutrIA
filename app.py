# app.py
import os
from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv

# Importa os módulos que você já criou
from perfil_db import init_db, obter_perfil_usuario, criar_perfil
from extrator import extrair_informacoes_relato
from ferramentas import calcular_saldo_macros
from propositor import propor_refeicao

load_dotenv()

app = Flask(__name__)
api_key = os.getenv("GROQ_API_KEY")

@app.route("/")
def index():
    init_db()
    perfil = obter_perfil_usuario(1)
    # Se o perfil 1 não existir, avisa o HTML para mostrar a tela de cadastro
    precisa_onboarding = True if not perfil else False
    return render_template("index.html", precisa_onboarding=precisa_onboarding, perfil=perfil)

@app.route("/api/onboarding", methods=["POST"])
def onboarding():
    dados = request.json
    restricoes = [r.strip() for r in dados.get("restricoes", "").split(",")] if dados.get("restricoes") else []
    
    criar_perfil(
        nome=dados["nome"],
        idade=int(dados["idade"]),
        peso=float(dados["peso"]),
        altura=float(dados["altura"]),
        objetivo=dados["objetivo"],
        restricoes=restricoes
    )
    return jsonify({"status": "sucesso"})


@app.route("/api/chat", methods=["POST"])
def chat():
    dados = request.json
    relato = dados.get("mensagem", "").strip()
    perfil = obter_perfil_usuario(1)

    if not perfil:
        return jsonify({"erro": "Perfil de usuário não encontrado."}), 400

    if not relato:
        return jsonify({"erro": "Digite uma mensagem."}), 400

    try:
        # 1. Extrair informações do relato
        dados_extraidos = extrair_informacoes_relato(relato, api_key)

        # 2. Identificar se a mensagem deve registrar consumo
        if dados_extraidos.registrar_consumo:
            alimentos_para_registrar = dados_extraidos.alimentos_consumidos
        else:
            alimentos_para_registrar = []

        # 3. Calcular consumo e saldo nutricional
        calculo = calcular_saldo_macros(
            perfil,
            alimentos_para_registrar,
            dados_extraidos.intensidade_treino
        )

        # 4. Gerar a refeição usando o agente atual
        resposta_final = propor_refeicao(
            perfil=perfil,
            dados_calculo=calculo,
            refeicao_alvo=dados_extraidos.proxima_refeicao_alvo,
            intensidade_treino=dados_extraidos.intensidade_treino
        )

        # 5. Converter quebras de linha para a exibição atual do chat
        resposta_html = resposta_final.replace("\n", "<br>")

        return jsonify({
            "resposta": resposta_html,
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