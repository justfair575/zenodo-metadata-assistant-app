import type { AnalysisResult } from "../types";

type Props = {
  analysis: AnalysisResult;
  selectedDatasetPath: string;
  onSelectDataset: (path: string) => void;
  onExtract: () => void;
  loading: boolean;
  /** Ollama disponível e modelo instalado. */
  aiReady: boolean;
};

/** Resultado da análise do repositório + seleção do dataset a inspecionar. */
export function AnalysisPanel({
  analysis,
  selectedDatasetPath,
  onSelectDataset,
  onExtract,
  loading,
  aiReady,
}: Props) {
  const { repository, inventory } = analysis;

  return (
      <>
        <section className="panel">
          <p className="eyebrow">ANÁLISE DO REPOSITÓRIO</p>

          <h2>Repositório analisado</h2>

          <div className="details">
            <span>Repositório</span>
            <strong>{repository.full_name}</strong>

            <span>URL</span>
            <strong>
              <a href={repository.url} target="_blank" rel="noreferrer">
                {repository.url}
              </a>
            </strong>

            <span>Branch / referência</span>
            <strong>{repository.selected_ref}</strong>

            <span>Commit</span>
            <strong className="hash">{repository.commit_sha}</strong>

            <span>Licença do repositório</span>
            <strong>{repository.license || "Não identificada"}</strong>
          </div>

          <div className="stats">
            <div className="stat">
              <strong>{inventory.total_files}</strong>
              <span>Ficheiros analisados</span>
            </div>

            <div className="stat">
              <strong>{inventory.metadata_files_read}</strong>
              <span>Ficheiros de metadados lidos</span>
            </div>

            <div className="stat">
              <strong>{inventory.dataset_candidates_found}</strong>
              <span>Datasets candidatos</span>
            </div>
          </div>

          {analysis.dataset_candidates.length > 0 ? (
              <>
                <h3>Selecionar conjunto de dados</h3>

                <label htmlFor="dataset-select">Conjunto de dados a inspecionar</label>

                <select
                    id="dataset-select"
                    value={selectedDatasetPath}
                    onChange={(event) => onSelectDataset(event.target.value)}
                    disabled={loading}
                >
                  <option value="">Seleciona um ficheiro...</option>

                  {analysis.dataset_candidates.map((file) => (
                      <option key={file.path} value={file.path}>
                        {file.path} — {file.extension} — {file.size.toLocaleString()} bytes
                      </option>
                  ))}
                </select>

                {selectedDatasetPath && (
                    <div className="form-footer">
                      <p className="hint">O ficheiro será inspecionado antes da extração.</p>

                      <button
                          type="button"
                          onClick={onExtract}
                          disabled={loading || !aiReady}
                      >
                        {loading
                            ? "A inspecionar e extrair..."
                            : "Inspecionar e extrair metadados"}
                      </button>
                    </div>
                )}

                {!aiReady && (
                    <p className="hint">
                      É necessário ter o Ollama e o modelo configurado
                      disponíveis para extrair metadados.
                    </p>
                )}
              </>
          ) : (
              <p className="hint">
                Não foram encontrados ficheiros suportados para inspeção.
              </p>
          )}
        </section>

        {analysis.warnings.length > 0 && (
            <section className="message warning">
              <h2>Avisos da análise</h2>

              <ul>
                {analysis.warnings.map((warning, index) => (
                    <li key={index}>{warning}</li>
                ))}
              </ul>
            </section>
        )}
      </>
  );
}
