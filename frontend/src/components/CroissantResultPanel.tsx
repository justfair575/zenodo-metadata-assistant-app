import type { CroissantResult, ZenodoResult } from "../types";

type Props = {
  croissant: CroissantResult;
  zenodoResult: ZenodoResult | null;
  publishing: boolean;
  loading: boolean;
  onDownload: () => void;
  onPublish: () => void;
};

/** Croissant gerado: descarregar, publicar no Zenodo e pré-visualizar o JSON-LD. */
export function CroissantResultPanel({
  croissant,
  zenodoResult,
  publishing,
  loading,
  onDownload,
  onPublish,
}: Props) {
  return (
      <section className="panel">
        <p className="eyebrow">CROISSANT GERADO</p>

        <h2>Croissant gerado com sucesso</h2>

        <p className="status-found">Documento validado com mlcroissant.</p>

        <div className="details">
          <span>Ficheiro</span>
          <strong>{croissant.filename}</strong>

          <span>Formato</span>
          <strong>{croissant.format}</strong>

          <span>Repositório</span>
          <strong>{croissant.repository}</strong>

          <span>Conjunto de dados</span>
          <strong>{croissant.selected_dataset}</strong>

          <span>Validação</span>
          <strong>{croissant.validated ? "Aprovada" : "Não validado"}</strong>
        </div>

        <button type="button" onClick={onDownload} disabled={!croissant.validated}>
          Descarregar croissant.json
        </button>

        <h3>Enviar para o Zenodo</h3>

        <button
            type="button"
            onClick={onPublish}
            disabled={loading || publishing || !croissant.validated}
        >
          {publishing ? "A publicar..." : "Publicar no Zenodo"}
        </button>

        {zenodoResult && (
            <p className="status-found">
              Depósito publicado (ID {zenodoResult.id})
              {zenodoResult.doi ? ` · DOI ${zenodoResult.doi}` : ""}.{" "}
              {zenodoResult.url && (
                  <a href={zenodoResult.url} target="_blank" rel="noreferrer">
                    Abrir no Zenodo
                  </a>
              )}
            </p>
        )}

        <h3>Pré-visualização JSON-LD</h3>

        <pre className="croissant-preview">
          {JSON.stringify(croissant.croissant, null, 2)}
        </pre>
      </section>
  );
}
