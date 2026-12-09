#  NutrIA — Assistente Inteligente de Nutrição Esportiva

> ** Relatório Completo do Projeto:** [Acessar Relatório Final no Google Docs](https://docs.google.com/document/d/1w-WtlRZgjcohKmtpklZCop4WQvNcX_aMITdAmPju3JQ/edit?usp=sharing)

> ** Vídeo Completo do Projeto:** [Apresentação do projeto]([https://docs.google.com/document/d/1w-WtlRZgjcohKmtpklZCop4WQvNcX_aMITdAmPju3JQ/edit?usp=sharing](https://drive.google.com/file/d/1HzkK4_QuOoczWF75eXjDf5uDxvjliP4H/view?usp=drive_link))

**Disciplina:** Sistemas Multiagentes (2026.2) — IFPB Campus Campina Grande  
**Professor:** Igor Barbosa da Costa  
**Equipe:** Euclides Benício e Arthur Augusto  

---

##  Sobre o Projeto

O **NutrIA** é um assistente nutricional inteligente desenvolvido para adaptar planos alimentares às variações reais da rotina de praticantes de atividade física (como treinos mais intensos, refeições fora do planejado ou falta de ingredientes disponíveis).

Em vez de depender de formulários rígidos ou deixar que um modelo de linguagem (LLM) estime valores nutricionais por conta própria, o sistema combina **interpretação em linguagem natural** com **cálculos determinísticos auditáveis** baseados nas tabelas oficiais **TACO**, **POF/IBGE** e em um catálogo estruturado de suplementos.

### Principais Funcionalidades
* **Registro em Linguagem Natural:** Interpreta relatos livres com medidas exatas ou caseiras (ex.: *"2 ovos mexidos, 1 scoop de whey Growth chocolate e treino moderado"*).
* **Cálculo Auditável e Sem Alucinações:** Consulta bases nutricionais reais, converte medidas caseiras, sinaliza estimativas e solicita esclarecimentos diante de alimentos ambíguos.
* **Consulta de Saldo e Metas:** Informa o consumo acumulado e o saldo restante de calorias, proteínas, carboidratos e gorduras sem registrar consultas como consumo.
* **Sugestão e Substituição Dinâmica:** Propõe refeições completas ou opções rápidas compatíveis com o saldo restante e as restrições alimentares do usuário, permitindo trocar ingredientes em tempo real com recálculo automático.

---

##  Arquitetura da Solução

A aplicação segue uma arquitetura modular híbrida:

* **Interface Web (`templates/index.html`):** Chat interativo com painel lateral de metas diárias, onboarding de perfil e renderização estruturada de tabelas nutricionais.
* **Backend (`app.py`):** Servidor Flask responsável pela orquestração entre a interface, o controle de sessão e os módulos nutricionais.
* **Extrator (`extrator.py`):** Utiliza LLM via API da Groq com saídas estruturadas (Pydantic) para classificar intenções e extrair alimentos, quantidades, marcas e intensidade de treino.
* **Ferramentas Nutricionais (`ferramentas.py`, `busca_produtos.py`):** Realizam a conversão de medidas caseiras (POF), consultas à base TACO/catálogo de suplementos e cálculos matemáticos do saldo diário.
* **Propositor (`propositor.py`):** Gera sugestões e substituições de refeições validadas matematicamente contra o saldo restante e restrições cadastradas.
* **Persistência (`perfil_db.py`):** Banco de dados SQLite local para armazenar perfil antropométrico, objetivos, restrições e histórico diário.

---

##  Como Executar Localmente

### Pré-requisitos
* Python 3.10 ou superior
* Chave de API da [Groq](https://console.groq.com/)

### Passo a passo

1. **Clonar o repositório e acessar a pasta do projeto:**
   ```bash
   git clone <URL_DO_REPOSITORIO>
   cd NutrIA
   ```

2. **Criar e ativar o ambiente virtual:**
   ```bash
   python -m venv .venv

   # No Windows:
   .venv\Scripts\activate

   # No Linux/macOS:
   source .venv/bin/activate
   ```

3. **Instalar as dependências:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configurar as variáveis de ambiente:**
   Crie um arquivo `.env` na raiz do projeto com a sua chave da Groq:
   ```env
   GROQ_API_KEY=sua_chave_aqui
   ```

5. **Executar a aplicação:**
   ```bash
   python app.py
   ```
   Abra o navegador e acesse **`http://127.0.0.1:5000`**. Na primeira execução, o banco de dados SQLite e o catálogo de produtos são inicializados automaticamente.
