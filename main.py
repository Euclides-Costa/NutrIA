
# main.py
import os
from dotenv import load_dotenv
from perfil_db import init_db, obter_perfil_usuario, criar_perfil
from extrator import extrair_informacoes_relato
from ferramentas import calcular_saldo_macros
from propositor import propor_refeicao

load_dotenv()


def onboarding_usuario():
    print("\n📝 --- Criando seu Perfil Nutricional ---")
    nome = input("Qual o seu nome? ")
    idade = int(input("Qual sua idade? "))
    peso = float(input("Qual o seu peso (kg)? ex: 70.5: "))
    altura = float(input("Qual a sua altura (cm)? ex: 173: "))
    objetivo = input("Objetivo (emagrecer, manter, ganhar): ").strip().lower()

    restricoes_input = input(
        "Alguma restrição alimentar? (Separe por vírgula ou aperte Enter se nenhuma): "
    )
    restricoes = [
        r.strip() for r in restricoes_input.split(',')
    ] if restricoes_input else []

    print("\n⚙️ Calculando suas metas basais e salvando no banco de dados...")
    user_id = criar_perfil(nome, idade, peso, altura, objetivo, restricoes)

    print(f"✅ Perfil criado com sucesso! (Seu ID de usuário é {user_id})\n")
    return user_id


def chat_nutria():
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        print("Erro: Chave GROQ_API_KEY não encontrada no .env")
        return

    init_db()

    print("=====================================================")
    print("🤖 NutrIA - Seu Assistente de Nutrição Esportiva")
    print("=====================================================")

    perfil = obter_perfil_usuario(1)

    if not perfil:
        onboarding_usuario()
        perfil = obter_perfil_usuario(1)
    else:
        print(f"✅ Perfil carregado: Bem-vindo(a) de volta, {perfil['nome']}!")
        print(f"🎯 Metas Diárias: {perfil['metas_diarias']}")
        print(f"📊 Já consumido hoje: {perfil['historico_consumido_hoje']}")

    print(
        "\nComandos: digite 'resumo' para ver o consumo do dia "
        "ou 'sair' para encerrar.\n"
    )

    while True:
        perfil = obter_perfil_usuario(1)

        relato = input("Você: ").strip()

        if relato.lower() in ['sair', 'exit', 'quit']:
            print(f"NutrIA: Bom treino, {perfil['nome']}! Até a próxima.")
            break

        if relato.lower() == 'resumo':
            print("\n📊 --- Resumo de Hoje ---")
            print(f"Meta Base: {perfil['metas_diarias']}")
            print(f"Consumido até agora: {perfil['historico_consumido_hoje']}\n")
            continue

        if not relato:
            continue

        print("\n[NutrIA está pensando...]")

        try:
            print(" ⚙️ Extraindo alimentos e intensidade do treino...")

            dados_extraidos = extrair_informacoes_relato(relato, api_key)

            print(" 🧮 Consultando base nutricional e atualizando memória diária...")

            # Só registra alimentos quando a mensagem representa
            # um novo consumo alimentar.
            if dados_extraidos.registrar_consumo:
                alimentos_para_registrar = dados_extraidos.alimentos_consumidos
            else:
                alimentos_para_registrar = []

            calculo = calcular_saldo_macros(
                perfil,
                alimentos_para_registrar,
                dados_extraidos.intensidade_treino
            )

            # Verifica se existem alimentos que precisam de esclarecimento
            if calculo["pendencias"]:
                print("\n⚠️ Preciso esclarecer algumas informações:")

                for pendencia in calculo["pendencias"]:
                    print(
                        f"- {pendencia['alimento']}: "
                        f"{pendencia['motivo']}"
                    )

                print(
                    "\nEsses alimentos não foram contabilizados "
                    "no cálculo dos macros."
                )

                print(
                    "Por enquanto, a sugestão será baseada apenas "
                    "nos alimentos identificados.\n"
                )

            print(" 🍽️ Montando sugestão de refeição ajustada...\n")

            resposta_final = propor_refeicao(
                perfil=perfil,
                dados_calculo=calculo,
                refeicao_alvo=dados_extraidos.proxima_refeicao_alvo,
                intensidade_treino=dados_extraidos.intensidade_treino
            )

            print("=====================================================")
            print("NutrIA:\n")
            print(resposta_final)
            print("=====================================================")

            print(
                f"(Debug) Total consumido hoje: "
                f"{calculo['consumo_acumulado']}"
            )
            print(
                f"(Debug) Saldo restante: "
                f"{calculo['saldo_restante']}\n"
            )

        except Exception as e:
            print(f"\n❌ Ocorreu um erro no processamento: {e}")


if __name__ == "__main__":
    chat_nutria()
