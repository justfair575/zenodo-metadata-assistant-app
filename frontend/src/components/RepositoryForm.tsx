import type { FormEvent } from "react";

type Props = {
  url: string;
  onUrlChange: (value: string) => void;
  gitRef: string;
  onRefChange: (value: string) => void;
  loading: boolean;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
};

/** Formulário inicial: URL do repositório GitHub e branch/tag/commit opcional. */
export function RepositoryForm({
  url,
  onUrlChange,
  gitRef,
  onRefChange,
  loading,
  onSubmit,
}: Props) {
  return (
      <section className="panel repository-panel">
        <div className="section-heading">
          <span className="section-icon" aria-hidden="true">↗</span>
          <div>
            <p className="eyebrow">COMEÇAR</p>
            <h2>Analisar um repositório</h2>
          </div>
        </div>
        <aside className="hint supported-formats" aria-label="Formatos de ficheiro suportados">
          <strong>Ficheiros que podes selecionar</strong>
          <p>CSV, TSV, JSON, JSONL, NDJSON, TXT, XLSX e XLS.</p>
          <p>Ficheiros noutros formatos podem ser detetados, mas não ficam disponíveis para seleção.</p>
        </aside>
        <form onSubmit={onSubmit}>
          <label htmlFor="repo-url">URL do repositório GitHub</label>

          <input
              id="repo-url"
              type="url"
              placeholder="https://github.com/owner/repo"
              value={url}
              onChange={(event) => onUrlChange(event.target.value)}
              required
          />

          <label htmlFor="repo-ref">Ramo, etiqueta ou confirmação (opcional)</label>

          <input
              id="repo-ref"
              type="text"
              placeholder="Ramo predefinido"
              value={gitRef}
              onChange={(event) => onRefChange(event.target.value)}
              maxLength={200}
          />

          <div className="form-footer">
            <p className="hint">
              Primeiro analisamos o repositório. Depois poderás escolher o
              dataset que pretendes utilizar.
            </p>

            <button type="submit" disabled={loading || !url.trim()}>
              {loading ? "A analisar..." : "Analisar repositório"}
            </button>
          </div>
        </form>
      </section>
  );
}
