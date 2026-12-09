import json
import re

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
        description="Nome do alimento, incluindo variedade e preparo quando informado."
    )

    quantidade_gramas: float = Field(
        default=0.0,
        description=(
            "Quantidade em gramas, somente quando o usuário informar "
            "peso em gramas ou quando houver conversão já conhecida. "
            "Não converter mililitros diretamente para gramas."
        )
    )

    quantidade_unidade: float = Field(
        default=0.0,
        description=(
            "Valor numérico da quantidade na unidade original. "
            "Exemplos: 3 ovos = 3; 1 scoop = 1; 200 ml = 200."
        )
    )

    unidade_medida: Optional[str] = Field(
        default=None,
        description=(
            "Unidade original informada pelo usuário. "
            "Exemplos: g, kg, ml, l, unidade, scoop, colher de sopa, "
            "colher de chá, xícara, fatia, concha pequena ou porção."
        )
    )

    medida_caseira: Optional[str] = Field(
        default=None,
        description=(
            "Medida caseira completa que pode ser utilizada para conversão "
            "posterior. Exemplos: unidade, colher de sopa, xícara, fatia, concha pequena."
        )
    )

    marca: Optional[str] = None
    modelo: Optional[str] = None
    sabor: Optional[str] = None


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
        description="Alimentos pertencentes ao novo consumo relatado."
    )

    intensidade_treino: str = Field(
        default="nenhum",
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

    alimento_substituto: Optional[str] = Field(
        default=None,
        description="Alimento que o usuário deseja colocar no lugar, se informado."
    )

    motivo_substituicao: Optional[str] = Field(
        default=None,
        description="Motivo: alergia, intolerância, preferência, indisponibilidade ou outro."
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
    temperature=0,
    max_tokens=4096,
    reasoning_effort="low"
)


# =========================
# PROMPT DE EXTRAÇÃO
# =========================

prompt_extracao = ChatPromptTemplate.from_messages([
    ("system", """
Você é o módulo de interpretação de linguagem natural de um assistente
de nutrição esportiva.

Sua função é compreender o que o usuário realmente consumiu, identificar
quantidades e unidades e organizar os alimentos para posterior cálculo
nutricional.

Considere também o contexto da refeição atualmente armazenada.

CONTEXTO DA REFEIÇÃO ATUAL:
{contexto_refeicao}


CLASSIFICAÇÃO DE INTENÇÕES:

1. conversa:
- Cumprimentos, saudações, despedidas, confirmações e conversas informais.
- Exemplos: "oi", "olá", "bom dia", "tudo bem?", "fechou, vou seguir essa opção".

2. registro_consumo:
- O usuário relata alimentos que consumiu e que ainda não foram registrados.
- Exemplos: "Almocei arroz e frango".
- "Lanchei três ovos e uma banana".

3. sugestao_refeicao:
- O usuário pede uma sugestão, planejamento ou recomendação de refeição.
- Exemplo: "O que posso comer no jantar?".

4. duvida_nutricional:
- Perguntas sobre alimentação, calorias, nutrientes ou nutrição.
- Exemplo: "Quantas proteínas tem um ovo?".

5. substituicao_alimento:
- O usuário solicita a troca de um alimento em uma refeição já proposta.
- Também classifique assim quando informar alergia, intolerância ou
  aversão a um alimento presente na refeição atual.
- Exemplo: "Sou alérgico a brócolis".
- Exemplo: "Não gosto dessa batata-doce".
- Exemplo: "E se eu trocar o frango por atum?".


REGRAS GERAIS:

- Não classifique automaticamente toda mensagem como solicitação nutricional.
- Não invente informações que não estejam presentes na mensagem.
- Uma substituição não é um novo consumo alimentar.
- Para substituição, registrar_consumo deve ser false.
- Para substituição, alimentos_consumidos deve ser uma lista vazia.
- Não classifique pedidos de substituição como sugestao_refeicao.
- Se o usuário relatar um novo consumo, classifique como registro_consumo.
- Se registrar_consumo for false, alimentos_consumidos deve ser uma lista vazia.


INTERPRETAÇÃO DOS ALIMENTOS:

- Identifique todos os alimentos efetivamente consumidos.
- Preserve variedade, corte, preparo e presença ou ausência de pele.
- Preserve preparações como frito, cozido, assado e grelhado.
- Não transforme uma preparação em um alimento adicional quando seus
  ingredientes já tiverem sido informados.
- Diferencie o nome de uma preparação dos ingredientes que a compõem.
- Não descarte ingredientes mencionados pelo usuário.
- Não invente ingredientes que não foram informados.


PREPARAÇÕES COMPOSTAS:

O usuário pode relatar preparações que contenham vários ingredientes,
como shakes, vitaminas, sanduíches, saladas e receitas.

Nesses casos:

- Identifique separadamente cada ingrediente informado.
- Não registre a preparação inteira como outro alimento se seus ingredientes
  já estiverem discriminados.
- O volume ou peso final da preparação não deve ser somado novamente
  aos ingredientes.
- Se o usuário informar o volume final, não o utilize como quantidade
  de cada ingrediente.
- Preserve o contexto da preparação quando ele for importante.
- EXCEÇÃO OBRIGATÓRIA PARA CAFÉ COM LEITE: "café com leite" servido em
  xícara ou copo (ex.: "uma xícara de café com leite") deve ser mantido
  como UM ÚNICO alimento com nome "café com leite", preservando a quantidade
  e a medida (ex.: quantidade_unidade = 1, unidade_medida = "xícara",
  medida_caseira = "xícara"). Nunca separe "café com leite" em "café" e "leite".

Exemplo:

Mensagem:
"Lanchei um shake de 300 ml com um scoop de whey, duas bananas
e 200 ml de leite."

Interpretação:
- Whey: 1 scoop.
- Banana: 2 unidades.
- Leite: 200 ml.

Não adicionar "shake de 300 ml" como um quarto alimento.
Os 300 ml representam o volume final da preparação, não um ingrediente.


REGRAS PARA QUANTIDADES E UNIDADES:

1. Peso em gramas:
- Se o usuário informar 150 g de frango, utilize:
  quantidade_gramas = 150.
- quantidade_unidade = 0.
- unidade_medida = "g".

2. Peso em quilogramas:
- Preserve a quantidade original e a unidade "kg".
- Não converta para gramas nesta etapa.

3. Volume em mililitros:
- Para 200 ml de leite, utilize:
  quantidade_gramas = 0.
  quantidade_unidade = 200.
  unidade_medida = "ml".
- Nunca presuma que 200 ml equivalem a 200 g.

4. Unidades individuais:
- Para 3 ovos, utilize:
  quantidade_gramas = 0.
  quantidade_unidade = 3.
  unidade_medida = "unidade".
  medida_caseira = "unidade".

- Para 2 bananas, utilize:
  quantidade_gramas = 0.
  quantidade_unidade = 2.
  unidade_medida = "unidade".
  medida_caseira = "unidade".

5. Scoops e outras medidas:
- Para 1 scoop de whey:
  quantidade_gramas = 0.
  quantidade_unidade = 1.
  unidade_medida = "scoop".
  medida_caseira = "scoop".

- Para 2 fatias de pão integral:
  quantidade_gramas = 0.
  quantidade_unidade = 2.
  unidade_medida = "fatia".
  medida_caseira = "fatia".

- Para 1 xícara de café com leite:
  quantidade_gramas = 0.
  quantidade_unidade = 1.
  unidade_medida = "xícara".
  medida_caseira = "xícara".

- Para 2 colheres de sopa:
  quantidade_unidade = 2.
  unidade_medida = "colher de sopa".
  medida_caseira = "colher de sopa".

- Para 1 concha pequena:
  quantidade_unidade = 1.
  unidade_medida = "concha pequena".
  medida_caseira = "concha pequena".

- Preserve a unidade completa informada pelo usuário em ambos os campos.

6. Quantidade ausente:
- Se o usuário não informar quantidade, utilize:
  quantidade_gramas = 0.
  quantidade_unidade = 0.
  unidade_medida = null.
  medida_caseira = null.


REGRAS ADICIONAIS:

- Não invente pesos para ovos, frutas, scoops ou porções.
- Não presuma o tamanho de uma unidade.
- Não transforme automaticamente uma quantidade em gramas.
- Não confunda o número de ingredientes com o volume final da preparação.
- Se o usuário informar quantidade e unidade, não classifique a quantidade
  como indefinida.
- A conversão para gramas será realizada posteriormente pelo sistema Python.


REGRAS PARA TREINO:

- Identifique a intensidade como nenhum, leve, moderado ou pesado.
- Considere duração e esforço descritos.
- Se não houver relato de treino, utilize nenhum.


REGRAS PARA A PRÓXIMA REFEIÇÃO:

- Identifique a refeição explicitamente solicitada.
- Se nenhuma refeição for solicitada, utilize null.
- Uma saudação isolada nunca deve indicar uma refeição desejada.


REGRAS PARA SUBSTITUIÇÃO:

- Identifique o alimento que o usuário deseja retirar.
- Se o usuário indicar qual alimento quer colocar no lugar (ex.: "trocar frango por atum"),
  preencha alimento_substituto com esse alimento (ex.: "atum"). Caso contrário, utilize null.
- Utilize o contexto da refeição atual para identificar o alimento retirado.
- Se houver mais de um alimento possível e não for possível determinar
  o alvo, utilize null.
- Preencha motivo_substituicao com alergia, intolerância, preferência,
  indisponibilidade ou outro motivo informado.
- Não invente o motivo quando ele não for informado.
- Se a intenção não for substituição, utilize null nos três campos.


EXEMPLOS DE INTERPRETAÇÃO:


Exemplo 1:

Mensagem:
"Lanchei 3 ovos fritos."

Resultado:
- intencao: registro_consumo
- registrar_consumo: true
- alimento: ovo frito
- quantidade_gramas: 0
- quantidade_unidade: 3
- unidade_medida: unidade
- medida_caseira: unidade


Exemplo 2:

Mensagem:
"Comi 200 ml de leite integral."

Resultado:
- intencao: registro_consumo
- alimento: leite integral
- quantidade_gramas: 0
- quantidade_unidade: 200
- unidade_medida: ml


Exemplo 3:

Mensagem:
"Tomei um shake de 300 ml com um scoop de whey,
duas bananas e 200 ml de leite."

Resultado:
- intencao: registro_consumo
- alimentos:
  - whey: 1 scoop
  - banana: 2 unidades
  - leite: 200 ml

Não adicionar o shake como alimento separado.


Exemplo 4:

Mensagem:
"Tomei uma xícara de café com leite e comi 2 fatias de pão integral."

Resultado:
- intencao: registro_consumo
- registrar_consumo: true
- alimentos:
  - café com leite: quantidade_unidade = 1, unidade_medida = "xícara", medida_caseira = "xícara"
  - pão integral: quantidade_unidade = 2, unidade_medida = "fatia", medida_caseira = "fatia"


Exemplo 5:

Mensagem:
"Comi arroz, feijão e frango."

Resultado:
- intencao: registro_consumo
- registrar_consumo: true
- Identificar os três alimentos.
- Como nenhuma quantidade foi informada, utilizar quantidade zero.


Exemplo 6:

Mensagem:
"Sou alérgico a brócolis."

Contexto:
Almoço com arroz, feijão, frango e brócolis.

Resultado:
- intencao: substituicao_alimento
- alimento_a_substituir: brócolis
- alimento_substituto: null
- motivo_substituicao: alergia
- registrar_consumo: false
- alimentos_consumidos: []


Exemplo 7:

Mensagem:
"Oi, tudo bem?"

Resultado:
- intencao: conversa
- registrar_consumo: false
- alimentos_consumidos: []


IDENTIFICAÇÃO DE PRODUTOS INDUSTRIALIZADOS:

Quando o usuário mencionar um produto industrializado,
extraia também marca, modelo e sabor, quando informados.

Exemplo:
"whey da Growth Whey Protein Concentrado sabor chocolate"

Resultado:
nome = "whey"
marca = "Growth"
modelo = "Whey Protein Concentrado"
sabor = "chocolate"

Regras:
- Não confunda marca com modelo.
- Não invente marca, modelo ou sabor.
- Não considere apenas a marca suficiente para identificar
  um produto específico.
- Se o usuário disser somente "whey da Growth", preencha
  marca = "Growth" e deixe modelo e sabor nulos.
- Preserve a quantidade e a unidade originalmente informadas.


FORMATO DE SAÍDA:

Retorne exclusivamente um objeto JSON preenchido (NÃO retorne o schema com "$defs" ou "properties").
Sem Markdown, sem cercas de código e sem texto antes ou depois.

Preencha exatamente esta estrutura:
{{
  "intencao": "conversa | registro_consumo | sugestao_refeicao | duvida_nutricional | substituicao_alimento",
  "registrar_consumo": false,
  "alimentos_consumidos": [
    {{
      "nome": "nome do alimento",
      "quantidade_gramas": 0.0,
      "quantidade_unidade": 0.0,
      "unidade_medida": null,
      "medida_caseira": null,
      "marca": null,
      "modelo": null,
      "sabor": null
    }}
  ],
  "intensidade_treino": "nenhum",
  "proxima_refeicao_alvo": null,
  "alimento_a_substituir": null,
  "alimento_substituto": null,
  "motivo_substituicao": null
}}

Respeite os nomes dos campos, os tipos de dados e os valores permitidos.
Quando um campo opcional não tiver informação, utilize null.
Quando alimentos_consumidos estiver vazio, retorne [].


IMPORTANTE:

Sua responsabilidade é interpretar e estruturar corretamente a mensagem.
Não realize cálculos nutricionais.
Não consulte tabelas.
Não invente valores nutricionais.
Não faça perguntas ao usuário nesta etapa.

Retorne somente os dados estruturados solicitados.
"""),

    ("user", """
Mensagem do usuário:
{mensagem_usuario}
""")
])


# =========================
# CADEIA DE EXTRAÇÃO
# =========================

cadeia_extracao = prompt_extracao | llm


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

    resposta = cadeia_extracao.invoke({
        "mensagem_usuario": mensagem,
        "contexto_refeicao": contexto_refeicao
    })

    conteudo = resposta.content

    if isinstance(conteudo, list):
        partes = [
            bloco.get("text", "") if isinstance(bloco, dict) else str(bloco)
            for bloco in conteudo
        ]
        conteudo = "\n".join(partes)

    match = re.search(r"\{[\s\S]*\}", str(conteudo))

    if not match:
        raise ValueError(f"JSON não encontrado na resposta do extrator: {conteudo}")

    dados_dict = json.loads(match.group(0))
    return DadosExtraidos.model_validate(dados_dict)


extrair_informacoes_relato = extrair_informacoes