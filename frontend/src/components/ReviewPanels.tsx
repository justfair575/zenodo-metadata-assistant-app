import { FIELD_LABELS, REQUIRED_FIELDS } from "../constants";
import type { Metadata, MetadataFieldName } from "../types";
import { fieldLabel } from "../utils/metadata";

type ConfirmationStatusProps = {
  metadata: Metadata;
  pendingFields: MetadataFieldName[];
  rejectedFields: string[];
};

/** Quantos campos obrigatórios já estão confirmados e quais faltam resolver. */
export function ConfirmationStatusPanel({
  metadata,
  pendingFields,
  rejectedFields,
}: ConfirmationStatusProps) {
  return (
      <section className="panel missing-panel">
        <p className="eyebrow">ESTADO DA CONFIRMAÇÃO</p>

        <h2>Estado da confirmação</h2>

        <p>
          Campos obrigatórios confirmados:{" "}
          <strong>
            {REQUIRED_FIELDS.length - pendingFields.length}
            {" / "}
            {REQUIRED_FIELDS.length}
          </strong>
        </p>

        {pendingFields.length === 0 ? (
            <p className="status-found">
              Todos os campos obrigatórios estão confirmados.
            </p>
        ) : (
            <>
              <p>Ainda precisas de resolver os seguintes campos:</p>

              <ul>
                {pendingFields.map((field) => (
                    <li key={field}>
                      {FIELD_LABELS[field]}
                      {metadata[field].status === "rejected"
                          ? " — rejeitado"
                          : " — por confirmar"}
                    </li>
                ))}
              </ul>
            </>
        )}

        {rejectedFields.length > 0 && (
            <p>
              Campos rejeitados: {rejectedFields.map(fieldLabel).join(", ")}
            </p>
        )}
      </section>
  );
}

type GenerationProps = {
  formatSupported: boolean;
  canGenerate: boolean;
  loading: boolean;
  onGenerate: () => void;
};

/** Botão para gerar o Croissant (ativo só com os 7 campos confirmados). */
export function CroissantGenerationPanel({
  formatSupported,
  canGenerate,
  loading,
  onGenerate,
}: GenerationProps) {
  return (
      <section className="panel">
        <p className="eyebrow">GERAÇÃO DO CROISSANT</p>

        <h2>Gerar metadados Croissant</h2>

        {!formatSupported && (
            <p className="message warning" role="status">
              A inspeção e as sugestões estão disponíveis para este
              formato, mas a geração Croissant aceita CSV, TSV, XLSX e XLS.
            </p>
        )}

        <p className="hint">
          O documento só pode ser gerado depois de confirmares os sete
          campos obrigatórios. O backend volta a inspecionar o dataset e
          valida o JSON-LD com mlcroissant.
        </p>

        <button type="button" onClick={onGenerate} disabled={!canGenerate}>
          {loading ? "A gerar Croissant..." : "Gerar Croissant"}
        </button>

        {!canGenerate && (
            <p className="hint">
              Confirma os sete campos obrigatórios para ativar a geração.
            </p>
        )}
      </section>
  );
}
