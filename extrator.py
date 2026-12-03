
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from typing import List, Optional, Literal
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate


load_dotenv()


# =========================
# ESTRUTURA DOS DADOS
# =========================

class AlimentoIngerido(BaseModel):
    nome: str = Field(
        description="Nome completo do alimento consumido."
    )

    quantidade_gramas: float = Field(
        description="Peso em gramas. Se utilizar medida caseira, coloque 0.0."
    )

    quantidade_unidade: float = Field(
        default=1.0,
        description="Quantidade da medida caseira."
    )

    medida_caseira: Optional[str] = Field(
        default=None,
        description="Medida caseira informada pelo usuário."
    )


class DadosExtraidos(BaseModel):
    intencao: Literal[
        "conversa",
        "registro_consumo",
        "sugestao_refeicao",
        "duvida_nutricional",
        "substituicao_alimento"
    ] = Field(
        description="Intenção principal da mensagem do usuário."
    )

    registrar_consumo: bool = Field(
        description="True somente quando houver um novo consumo alimentar."
    )

    alimentos_consumidos: List[AlimentoIngerido] = Field(
        default_factory=list,
        description="Alimentos do novo consumo relatado."
    )

    intensidade_treino: str = Field(
        description="Intensidade: nenhum, leve, moderado ou pesado."
    )

    proxima_refeicao_alvo: Optional[str] = Field(
        default=None,
        description="Refeição que o usuário deseja planejar agora."
    )

    alimento_a_substituir: Optional[str] = Field(
        default=None,
        description="Alimento da refeição atual que o usuário deseja retirar."
    )

    motivo_substituicao: Optional[str] = Field(
        default=None,
        description="Motivo: alergia, intolerância, preferência, indisponibilidade ou outro motivo informado."
    )

    @property
    def alimentos(self) -> List[AlimentoIngerido]:
        return self.alimentos_consumidos

    @property
    def refeicao_desejada(self) -> Optional[str]:
        return self.proxima_refeicao_alvo


# =========================
# CONFIGURAÇÃO DO LLM
# =========================

llm = ChatGroq(
    model="openai/gpt-oss-20b",
    temperature=0
)

llm_estruturado = llm.with_structured_output(DadosExtraidos)


# =========================
# PROMPT DE EXTRAÇÃO
# =========================

prompt_extracao = ChatPromptTemplate.from_messages([
    ("system", """
Você é o módulo de extração de dados de um assistente de nutrição esportiva.

Sua tarefa é interpretar a mensagem do usuário considerando também
o contexto da refeição atualmente armazenada.

CONTEXTO DA REFEIÇÃO ATUAL:
{contexto_refeicao}

CLASSIFICAÇÃO DE INTENÇÕES:

1. conversa:
- Cumprimentos, saudações, despedidas e conversas informais.
- Exemplos: "oi", "olá", "bom dia", "tudo bem?".
- Não acione funcionalidades nutricionais para essas mensagens.

2. registro_consumo:
- O usuário relata que consumiu alimentos que ainda não foram registrados.
- Exemplo: "Almocei 150g de frango e 100g de arroz".

3. sugestao_refeicao:
- O usuário pede uma sugestão, planejamento ou recomendação de refeição.
- Exemplo: "O que posso comer no jantar?".

4. duvida_nutricional:
- O usuário faz uma pergunta sobre alimentação, calorias, nutrientes ou nutrição.
- Exemplo: "Quantas proteínas tem um ovo?".

5. substituicao_alimento:
- O usuário solicita a troca de um alimento em uma refeição já proposta.
- Também classifique como substituição quando o usuário informar
  alergia, intolerância ou aversão a um alimento que está presente
  na refeição atualmente armazenada.
- Nesses casos, a intenção de substituir pode ser inferida mesmo
  sem o usuário escrever explicitamente "substitua".
- Exemplos:
  "Sou alérgico a brócolis, substitua."
  "Não gosto de batata-doce."
  "Não posso comer esse frango."
  "Troque o brócolis por outro vegetal."
  "Pode substituir esse alimento por outro semelhante?"

REGRAS IMPORTANTES:

- Não classifique automaticamente toda mensagem como uma solicitação nutricional.
- Uma saudação isolada deve ser classificada como "conversa".
- Não transforme cumprimentos em pedidos de sugestão de refeições.
- Se houver mais de uma intenção, priorize a ação nutricional explícita,
  sem ignorar um novo consumo relatado.
- Não invente informações que não estejam presentes na mensagem.
- Uma substituição não é um novo consumo alimentar.
- Para substituição, registrar_consumo deve ser false.
- Para substituição, alimentos_consumidos deve ser uma lista vazia.
- Não classifique pedidos de substituição como "sugestao_refeicao".
- O objetivo é modificar uma refeição existente, não criar outra do zero.

REGRAS PARA IDENTIFICAR NOVOS CONSUMOS:

- registrar_consumo = true somente quando o usuário informar alimentos
  que consumiu e que ainda não foram registrados.
- registrar_consumo = false quando o usuário fizer perguntas,
  pedir sugestões ou apenas mencionar refeições anteriores.
- Quando registrar_consumo = false, retorne alimentos_consumidos
  como uma lista vazia.
- Não interprete automaticamente toda mensagem como um novo registro alimentar.

REGRAS PARA IDENTIFICAÇÃO DOS ALIMENTOS:

- Preserve variedade, corte, preparo e presença ou ausência de pele.
- Não descarte informações específicas.
- Não invente características dos alimentos.
- Preserve preparos como grelhado, cozido, assado ou frito.
- Extraia somente alimentos pertencentes ao novo consumo relatado.

REGRAS PARA QUANTIDADES:

- Se o usuário informar peso em gramas ou mililitros,
  preencha quantidade_gramas.
- Se utilizar medida caseira, coloque 0.0 em quantidade_gramas
  e preencha quantidade_unidade e medida_caseira.
- Não invente quantidades.
- Quando não houver informação suficiente, utilize 0.0 em quantidade_gramas.

REGRAS PARA TREINO:

- Identifique a intensidade como 'nenhum', 'leve', 'moderado' ou 'pesado'.
- Considere a duração e o esforço descritos.
- Se não houver relato de treino, utilize 'nenhum'.

REGRAS PARA A PRÓXIMA REFEIÇÃO:

- Identifique a refeição explicitamente solicitada.
- Se nenhuma refeição for solicitada, utilize null.
- Uma saudação isolada nunca deve indicar uma refeição desejada.

REGRAS PARA SUBSTITUIÇÃO DE ALIMENTOS:

- Identifique o alimento que o usuário deseja retirar.
- Se o usuário mencionar alergia, intolerância ou preferência
  por um alimento presente na refeição atual, considere que deseja
  substituí-lo.
- Utilize o contexto da refeição para identificar o alimento,
  mas não invente qual alimento foi mencionado pelo usuário.
- Se o usuário disser apenas "não gosto desse alimento",
  verifique se o contexto permite identificar o alimento.
- Se houver mais de um alimento possível e não for possível
  determinar qual deles é o alvo, utilize null.
- Preencha motivo_substituicao com o motivo informado:
  alergia, intolerância, preferência, indisponibilidade ou outro.
- Não invente o motivo quando ele não for informado.
- Se o motivo não estiver claro, utilize null.
- Se a intenção não for substituição, utilize null nos dois campos.
- Não interprete a substituição como um novo consumo.

EXEMPLOS DE INTERPRETAÇÃO:

Contexto:
Almoço com arroz, feijão, frango e brócolis.

Mensagem:
"Sou alérgico a brócolis."

Resultado esperado:
- intencao: substituicao_alimento
- alimento_a_substituir: brócolis
- motivo_substituicao: alergia
- registrar_consumo: false
- alimentos_consumidos: []

Mensagem:
"Não gosto de brócolis."

Resultado esperado:
- intencao: substituicao_alimento
- alimento_a_substituir: brócolis
- motivo_substituicao: preferência
- registrar_consumo: false
- alimentos_consumidos: []

Mensagem:
"Oi, tudo bem?"

Resultado esperado:
- intencao: conversa
- registrar_consumo: false
- alimentos_consumidos: []

Para mensagens classificadas como "conversa", não extraia alimentos,
não registre consumo e não indique refeição desejada.
"""),

    ("user", """
Mensagem do usuário:
{mensagem_usuario}
""")
])


cadeia_extracao = prompt_extracao | llm_estruturado


# =========================
# FUNÇÃO DE EXTRAÇÃO
# =========================

def extrair_informacoes(
    mensagem: str,
    *args,
    refeicao_atual=None,
    **kwargs
) -> DadosExtraidos:

    if refeicao_atual:
        contexto_refeicao = str(refeicao_atual)
    else:
        contexto_refeicao = (
            "Nenhuma refeição anterior está armazenada nesta conversa."
        )

    resultado = cadeia_extracao.invoke({
        "mensagem_usuario": mensagem,
        "contexto_refeicao": contexto_refeicao
    })

    if isinstance(resultado, dict):
        resultado = DadosExtraidos(**resultado)

    return resultado


extrair_informacoes_relato = extrair_informacoes
