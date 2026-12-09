import type { OllamaStatus } from "../hooks/useOllamaStatus";

type WorkflowProps = {
  analyzed: boolean;
  extracted: boolean;
  generated: boolean;
};

/** Cabeçalho com o título da aplicação. */
export function Hero() {
  return (
      <header className="hero">
        <p className="eyebrow">CURADORIA DE CONJUNTOS DE DADOS · CROISSANT</p>

        <h1>Zenodo Metadata Assistant</h1>

        <p className="subtitle">
          Transforma repositórios GitHub em metadados estruturados para
          conjuntos de dados de aprendizagem automática.
        </p>
      </header>
  );
}

/** Indicador das 3 etapas: repositório -> revisão -> exportação. */
export function WorkflowNav({ analyzed, extracted, generated }: WorkflowProps) {
  return (
      <nav className="workflow" aria-label="Etapas do processo">
        <div className="workflow-step is-current" aria-current="step">
          <span className="workflow-number">01</span>
          <span><strong>Repositório</strong><small>Introduz e analisa</small></span>
        </div>
        <span className={`workflow-connector${analyzed ? " is-complete" : ""}`} aria-hidden="true" />
        <div className={`workflow-step${analyzed ? " is-current" : ""}${extracted ? " is-complete" : ""}`}>
          <span className="workflow-number">02</span>
        <span><strong>Conjunto de dados e revisão</strong><small>Escolhe e confirma</small></span>
        </div>
        <span className={`workflow-connector${generated ? " is-complete" : ""}`} aria-hidden="true" />
        <div className={`workflow-step${generated ? " is-current" : ""}`}>
          <span className="workflow-number">03</span>
        <span><strong>Exportação</strong><small>Cria o Croissant</small></span>
        </div>
      </nav>
  );
}

/** Estado do serviço Ollama e do modelo configurado. */
export function ServiceStatus({ status }: { status: OllamaStatus }) {
  const { available, modelInstalled, configuredModel } = status;

  return (
      <section className="status-panel" aria-label="Estado dos serviços de IA">
        <div className={available === false ? "service-offline" : "service-online"}>
          <span className="service-indicator" aria-hidden="true" />
          <span className="status-label">Ollama</span>

          <strong>
            {available === null
                ? "A verificar..."
                : available
                    ? "Disponível"
                    : "Indisponível"}
          </strong>
        </div>

        <div className={modelInstalled === false ? "service-offline" : "service-online"}>
          <span className="service-indicator" aria-hidden="true" />
          <span className="status-label">{configuredModel}</span>

          <strong>
            {modelInstalled === null
                ? "A verificar..."
                : modelInstalled
                    ? "Instalado"
                    : "Não instalado"}
          </strong>
        </div>
      </section>
  );
}
