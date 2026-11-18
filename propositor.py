# propositor.py
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

load_dotenv()

# reasoning_effort="low" evita que o modelo gaste tokens internos sem gerar texto final
llm = ChatGroq(
    model="openai/gpt-oss-120b",
    temperature=0.4,
    max_tokens=1500,
    reasoning_effort="low"
)

prompt_proposta = ChatPromptTemplate.from_messages([
    ("system", """Você é o NutrIA, um nutricionista esportivo prático, direto e baseado em evidências (Tabela TACO).
    Seu objetivo é sugerir uma opção de refeição para o momento solicitado pelo usuário, ajustada ao saldo restante de macronutrientes do dia.

    Regras obrigatórias:
    - Respeite rigorosamente o perfil, objetivo e restrições alimentares do usuário.
    - Distribua uma fração coerente do saldo restante para a refeição solicitada (não tente zerar o dia inteiro em um único lanche se ainda houver jantar/ceia).
    - Informe as quantidades exatas em gramas ou medidas caseiras e os macronutrientes estimados de cada item.
    - Seja claro, motivador e objetivo, usando Markdown limpo (listas ou tabela compacta)."""),
    ("user", """Perfil do Usuário: {perfil}
    Refeição solicitada agora: {refeicao_alvo}
    Intensidade do treino hoje: {intensidade_treino}
    Consumo acumulado hoje até agora: {consumo_acumulado}
    Saldo restante para o dia: {saldo_restante}

    Monte a sugestão ideal para essa refeição.""")
])

cadeia_proposta = prompt_proposta | llm | StrOutputParser()

def gerar_sugestao_refeicao(perfil: dict, dados_calculo: dict, refeicao_alvo: str = None, intensidade_treino: str = "nenhum", *args, **kwargs) -> str:
    refeicao = refeicao_alvo if refeicao_alvo else "próxima refeição"
    
    resposta = cadeia_proposta.invoke({
        "perfil": str(perfil),
        "refeicao_alvo": refeicao,
        "intensidade_treino": intensidade_treino,
        "consumo_acumulado": str(dados_calculo.get("consumo_acumulado", {})),
        "saldo_restante": str(dados_calculo.get("saldo_restante", {}))
    })
    
    # Fallback de segurança caso venha vazio
    if not resposta or not resposta.strip():
        saldo = dados_calculo.get("saldo_restante", {})
        return f"Saldo disponível para hoje: {saldo.get('calorias', 0):.0f} kcal ({saldo.get('proteinas_g', 0):.0f}g P | {saldo.get('carboidratos_g', 0):.0f}g C | {saldo.get('gorduras_g', 0):.0f}g G). Sugiro um lanche equilibrado com fonte de proteína magra e carboidrato complexo."
        
    return resposta

def propor_refeicao(*args, **kwargs) -> str:
    # Suporta chamadas tanto com (perfil, dados_calculo, ...) quanto com argumentos nomeados
    perfil = kwargs.get("perfil") or (args[0] if len(args) > 0 else {})
    segundo_arg = kwargs.get("dados_calculo") or kwargs.get("saldo_restante") or (args[1] if len(args) > 1 else {})
    
    # Se o main.py passou o dicionário de saldo diretamente (sem o wrapper dados_calculo)
    if isinstance(segundo_arg, dict) and "saldo_restante" not in segundo_arg:
        dados_calculo = {"saldo_restante": segundo_arg, "consumo_acumulado": {}}
    else:
        dados_calculo = segundo_arg

    refeicao_alvo = kwargs.get("refeicao_alvo") or kwargs.get("refeicao") or (args[2] if len(args) > 2 else None)
    intensidade = kwargs.get("intensidade_treino") or (args[3] if len(args) > 3 else "moderado")

    return gerar_sugestao_refeicao(perfil, dados_calculo, refeicao_alvo, intensidade)