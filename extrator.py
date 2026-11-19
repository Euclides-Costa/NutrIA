
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from typing import List, Optional
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate

load_dotenv()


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
    registrar_consumo: bool = Field(
        description=(
            "True quando o usuário relata um consumo alimentar "
            "ainda não registrado. False para perguntas, sugestões "
            "ou referências a refeições já registradas."
        )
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

    @property
    def alimentos(self) -> List[AlimentoIngerido]:
        return self.alimentos_consumidos

    @property
    def refeicao_desejada(self) -> Optional[str]:
        return self.proxima_refeicao_alvo


llm = ChatGroq(
    model="openai/gpt-oss-20b",
    temperature=0
)

llm_estruturado = llm.with_structured_output(DadosExtraidos)


prompt_extracao = ChatPromptTemplate.from_messages([
    ("system", """Você é o módulo de extração de dados de um assistente de nutrição esportiva.

Sua tarefa é identificar:
1. Se existe um novo consumo alimentar a registrar.
2. Quais alimentos fazem parte desse novo consumo.
3. A intensidade do treino relatado.
4. A próxima refeição desejada.

REGRAS PARA IDENTIFICAR NOVOS CONSUMOS:

- registrar_consumo = true somente quando o usuário informar alimentos que consumiu e que ainda não foram registrados.
- registrar_consumo = false quando o usuário fizer perguntas, pedir sugestões ou apenas mencionar refeições anteriores.
- Se o usuário perguntar o que deve comer no jantar, NÃO registre os alimentos mencionados anteriormente.
- Se o usuário perguntar sobre os macros de uma refeição já registrada, NÃO registre novamente.
- Se o usuário apenas mencionar um alimento como exemplo ou hipótese, NÃO registre.
- Quando registrar_consumo = false, retorne alimentos_consumidos como uma lista vazia.
- Não interprete automaticamente toda mensagem como um novo registro alimentar.

REGRAS PARA IDENTIFICAÇÃO DOS ALIMENTOS:

- Preserve variedade, corte, preparo e presença ou ausência de pele.
- Não descarte informações específicas. Exemplo: mantenha 'feijão carioca' em vez de retornar apenas 'feijão'.
- Não invente características. Se o usuário disser apenas 'frango', não presuma que seja peito.
- Preserve preparos como grelhado, cozido, assado ou frito.
- Utilize nomes claros e completos para facilitar a correspondência com a Tabela TACO.
- Extraia somente alimentos pertencentes ao novo consumo relatado.

REGRAS PARA QUANTIDADES:

- Se o usuário informar peso em gramas ou mililitros, preencha quantidade_gramas.
- Se utilizar medida caseira, coloque 0.0 em quantidade_gramas e preencha quantidade_unidade e medida_caseira.
- Não invente quantidades.
- Quando não houver informação suficiente, utilize 0.0 em quantidade_gramas.

REGRAS PARA TREINO:

- Identifique a intensidade como 'nenhum', 'leve', 'moderado' ou 'pesado'.
- Considere a duração e o esforço descritos.
- Se não houver relato de treino, utilize 'nenhum'.

REGRAS PARA A PRÓXIMA REFEIÇÃO:

- Identifique a refeição explicitamente solicitada.
- Exemplo: 'quero uma sugestão para o jantar' significa 'jantar'.
- Se nenhuma refeição for solicitada, utilize null.

Não invente informações que não estejam presentes na mensagem."""),

    ("user", "{mensagem_usuario}")
])


cadeia_extracao = prompt_extracao | llm_estruturado


def extrair_informacoes(
    mensagem: str,
    *args,
    **kwargs
) -> DadosExtraidos:

    resultado = cadeia_extracao.invoke({
        "mensagem_usuario": mensagem
    })

    if isinstance(resultado, dict):
        resultado = DadosExtraidos(**resultado)

    return resultado


extrair_informacoes_relato = extrair_informacoes
