"""Skill names and aliases used to read skills out of postings and CVs without AI."""
import re
from functools import lru_cache

# "Canonical: alias, alias". Aliases are matched as whole words, ignoring case.
_RAW = """
Python; JavaScript: js, es6; TypeScript: ts; Java; Kotlin; Swift; Objective-C; C++: cpp; C#: c sharp, csharp; Golang: go lang
Rust; Ruby; PHP; Scala; Elixir; Dart; Perl; MATLAB; Solidity; Bash: shell scripting, shell script; PowerShell; SQL; HTML: html5; CSS: css3
React: reactjs, react.js; Next.js: nextjs, next js; Vue: vuejs, vue.js; Nuxt: nuxt.js; Angular: angularjs; Svelte: sveltekit; Redux; jQuery
Tailwind CSS: tailwind, tailwindcss; Bootstrap; Sass: scss; Webpack; Vite; Three.js: threejs, webgl; D3.js: d3; Storybook
Node.js: nodejs, node js, node; Express: expressjs, express.js; NestJS: nest.js; Django; Flask; FastAPI: fast api; Spring Boot: springboot, spring; Hibernate
Ruby on Rails: rails, ror; Laravel; ASP.NET: .net core, .net, dotnet, asp.net core; Gin; GraphQL; REST APIs: rest api, restful, rest apis, restful apis; gRPC; WebSockets: websocket
React Native; Flutter; Android; iOS; SwiftUI; Jetpack Compose; Electron
PostgreSQL: postgres, postgresql; MySQL; MongoDB: mongo; Redis; SQLite; Oracle: oracle db; SQL Server: mssql, ms sql; DynamoDB; Cassandra; Elasticsearch: elastic search, opensearch; Firebase: firestore; Supabase; Neo4j; ClickHouse; Prisma
AWS: amazon web services; Azure; GCP: google cloud, google cloud platform; Docker; Kubernetes: k8s; Terraform; Ansible; Helm; Jenkins; GitHub Actions; GitLab CI; CI/CD: cicd, ci cd, continuous integration; Linux: unix; Nginx; Serverless: aws lambda; CloudFormation; ArgoCD: argo cd; Prometheus; Grafana; Datadog; DevOps; SRE: site reliability
Git: github, gitlab; Jira; Figma; Postman; Agile: scrum
Microservices: microservice, micro services; System Design: distributed systems; Kafka: apache kafka; RabbitMQ; Event-Driven Architecture: event driven, event-driven; OOP: object oriented; Data Structures: dsa, algorithms; Design Patterns; OAuth: oauth2; JWT
Machine Learning: ml; Deep Learning; NLP: natural language processing; Computer Vision: opencv; LLMs: llm, large language models, large language model; Generative AI: genai, gen ai; RAG: retrieval augmented generation; LangChain; LangGraph; LlamaIndex: llama index; AI Agents: agentic ai, agentic; Prompt Engineering; Hugging Face: huggingface; PyTorch; TensorFlow; Keras; scikit-learn: sklearn, scikit learn; Pandas; NumPy; MLOps; MLflow; Vector Databases: vector database, vector db, pinecone, weaviate, pgvector; OpenAI API: openai
Data Engineering; ETL: elt, data pipelines; Apache Spark: spark, pyspark; Airflow: apache airflow; dbt; Snowflake; BigQuery; Databricks; Hadoop; Hive; Redshift; Data Warehousing: data warehouse; Data Modeling: data modelling
Data Analysis: data analytics; Power BI: powerbi; Tableau; Looker; Excel; Statistics; A/B Testing: ab testing; Data Visualization: data visualisation
Unit Testing: unit tests; Jest; Cypress; Playwright; Selenium; Pytest; JUnit; QA: quality assurance; Test Automation: automation testing; TDD
Cybersecurity: cyber security, information security; Penetration Testing: pentesting; SIEM; IAM
Product Management; Product Design; UX Design: user experience, ux; UI Design: ui/ux; User Research; Wireframing; Prototyping; Roadmapping: product roadmap
SEO; Content Marketing; Google Analytics; Salesforce; HubSpot; SAP; ServiceNow; WordPress; Shopify; Webflow
Blockchain: web3; Smart Contracts; Ethereum; Unity; Unreal Engine; Embedded Systems: embedded c, firmware; IoT; ROS; FPGA: verilog, vhdl
Project Management; Stakeholder Management; Technical Writing; Mentoring
"""

SKILLS: dict[str, list[str]] = {}
for item in re.split(r"[;\n]", _RAW):
    if item.strip():
        name, _, aliases = item.partition(":")
        SKILLS[name.strip()] = [a.strip() for a in aliases.split(",") if a.strip()]

_CANON = {a.lower(): name for name, aliases in SKILLS.items() for a in [name, *aliases]}


def canonical(name: str) -> str:
    return _CANON.get(name.strip().lower(), name.strip())


@lru_cache(maxsize=64)
def _pattern(extra: tuple[str, ...]):
    terms = sorted({*_CANON, *(e.lower() for e in extra if e.strip())}, key=len, reverse=True)
    body = "|".join(re.escape(t) for t in terms)
    return re.compile(rf"(?<![\w.+#-])(?:{body})(?![\w+#])(?!\.\w)", re.I)


# Short words that are also everyday English or job jargon; only count them when written like a skill.
_CASED = {"go": None, "ts": "TS", "js": "JS", "ml": "ML", "spark": "Spark", "express": "Express", "excel": "Excel",
          "spring": "Spring", "node": "Node", "rails": "Rails", "oracle": "Oracle", "swift": "Swift", "rust": "Rust",
          "hive": "Hive", "unity": "Unity", "ruby": "Ruby", "dart": "Dart", "helm": "Helm", "gin": "Gin", "react": "React",
          "agile": None, "elt": "ELT", "ux": "UX", "ros": "ROS", "rag": "RAG", "sap": "SAP", "iam": "IAM", "git": None}


def find_skills(text: str, extra: list[str] | tuple = ()) -> list[str]:
    """Skills mentioned in the text, most-mentioned first."""
    counts: dict[str, int] = {}
    first: dict[str, int] = {}
    for m in _pattern(tuple(sorted(extra))).finditer(text):
        word = m.group(0)
        want = _CASED.get(word.lower())
        if want and word not in (want, want.upper()):
            continue
        name = canonical(word)
        name = next((e for e in extra if e.lower() == name.lower()), name)
        counts[name] = counts.get(name, 0) + 1
        first.setdefault(name, m.start())
    return sorted(counts, key=lambda n: (-counts[n], first[n]))
