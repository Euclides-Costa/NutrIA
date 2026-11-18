# extrator.py
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from typing import List, Optional
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate

load_dotenv()

class AlimentoIngerido(BaseModel):
    nome: str = Field(description="Nome simples e direto do alimento (ex: 'arroz', 'feijao', 'peito de frango', 'banana')")
    quantidade_gramas: float = Field(description="Peso em gramas se informado explicitamente (ex: 150.0). Se o usuário usou medida caseira, coloque 0.0")
    quantidade_unidade: float = Field(default=1.0, description="Quantidade da medida caseira (ex: 2.0 para '2 colheres', 1.0 para '1 copo'). Padrão 1.0")
    medida_caseira: Optional[str] = Field(default=None, description="Medida caseira no singular se informada (ex: 'colher de sopa', 'copo', 'concha', 'fatia', 'unidade'). None se informou em gramas")

class DadosExtraidos(BaseModel):
    alimentos_consumidos: List[AlimentoIngerido] = Field(description="Lista de alimentos já ingeridos relatados pelo usuário")
    intensidade_treino: str = Field(description="Intensidade do treino relatado: 'nenhum', 'leve', 'moderado' ou 'pesado'")
    proxima_refeicao_alvo: Optional[str] = Field(description="Qual refeição o usuário quer planejar agora")

    @property
    def alimentos(self) -> List[AlimentoIngerido]:
        return self.alimentos_consumidos

    @property
    def refeicao_desejada(self) -> Optional[str]:
        return self.proxima_refeicao_alvo

llm = ChatGroq(model="openai/gpt-oss-20b", temperature=0)
llm_estruturado = llm.with_structured_output(DadosExtraidos)

prompt_extracao = ChatPromptTemplate.from_messages([
    ("system", """Você é o módulo de extração de dados de um assistente de nutrição esportiva.
    Extraia os alimentos consumidos, quantidades e treino relatado.
    Se o usuário disser apenas 'frango' no contexto de refeição, normalize o nome para 'frango, peito'.
    Se o usuário disser o peso em gramas/ml (ex: '200g de frango'), preencha 'quantidade_gramas' e deixe 'medida_caseira' como null.
    Se o usuário usar medida caseira (ex: '3 colheres de sopa de arroz', '1 banana'), coloque 0.0 em 'quantidade_gramas', preencha 'quantidade_unidade' e 'medida_caseira' (no singular)."""),
    ("user", "{mensagem_usuario}")
])

cadeia_extracao = prompt_extracao | llm_estruturado

def extrair_informacoes(mensagem: str, *args, **kwargs) -> DadosExtraidos:
    return cadeia_extracao.invoke({"mensagem_usuario": mensagem})

extrair_informacoes_relato = extrair_informacoes