import { FIELD_LABELS } from "../constants";
import type { CreatorsController } from "../hooks/useCreators";
import type { MetadataField, MetadataFieldName, ReviewAction } from "../types";
import {
  currentFieldValue,
  defaultEditorInput,
  displayValue,
  isEmpty,
  languageToSelectValue,
} from "../utils/metadata";
import { CreatorsEditor } from "./CreatorsEditor";
import { FieldEditor } from "./FieldEditor";
import { TaskEditor } from "./TaskEditor";

type Props = {
  fieldName: MetadataFieldName;
  field: MetadataField;
  required?: boolean;
  /** Texto que o utilizador já escreveu no editor (se não escreveu, `undefined`). */
  editingValue: string | undefined;
  onEditingChange: (value: string) => void;
  onReview: (action: ReviewAction) => void;
  creators: CreatorsController;
  /** Este campo está a ser guardado. */
  busy: boolean;
  /** Há uma operação global em curso. */
  loading: boolean;
};

const STATUS_LABELS = {
  confirmed: "Confirmado pelo utilizador",
  rejected: "Rejeitado",
  suggested: "Por rever",
} as const;

const STATUS_CLASSES = {
  confirmed: "status-found",
  rejected: "status-missing",
  suggested: "status-pending",
} as const;

/** Cartão de revisão de um campo: sugestão, evidência, editor e ações. */
export function MetadataFieldCard({
  fieldName,
  field,
  required = false,
  editingValue,
  onEditingChange,
  onReview,
  creators,
  busy,
  loading,
}: Props) {
  const hasSuggestion = !isEmpty(field.suggested_value);
  const shownValue = currentFieldValue(field);
  const inputValue = editingValue ?? defaultEditorInput(fieldName, field);
  const disabled = busy || loading;

  // Os criadores só se aceitam depois de validados por ORCID/ROR (editor próprio).
  const canAcceptSuggestion =
      fieldName !== "creators" && hasSuggestion && field.status !== "confirmed";

  return (
      <article className={`metadata-card ${field.status}`}>
        <div className="metadata-card-top">
          <div>
            <p className="card-kicker">
              {required ? "CAMPO OBRIGATÓRIO" : "CAMPO OPCIONAL"}
            </p>

            <h3>
              {FIELD_LABELS[fieldName]}
              {required ? <span className="required-mark"> *</span> : ""}
            </h3>
          </div>

          <span className={`status-pill ${STATUS_CLASSES[field.status]}`}>
            {STATUS_LABELS[field.status]}
          </span>
        </div>

        <div className="suggestion-panel">
          <span className="value-label">
            {field.status === "confirmed" ? "Valor confirmado" : "Sugestão atual"}
          </span>

          <p className="field-value">{displayValue(shownValue, fieldName)}</p>
        </div>

        {field.source && (
            <div className="evidence-block">
              <span className="value-label">Fonte</span>
              <p className="field-source">{field.source}</p>
            </div>
        )}

        {field.evidence && (
            <details className="evidence-details" open={fieldName === "license"}>
              <summary>Consultar evidência</summary>
              <p>{field.evidence}</p>
            </details>
        )}

        {hasSuggestion && (
            <div className="confidence-row">
              <span>Confiança estimada pela IA</span>
              <strong>{(field.confidence * 100).toFixed(0)}%</strong>
            </div>
        )}

        <div className="editor-block">
          {fieldName === "creators" ? (
              <CreatorsEditor controller={creators} loading={loading} fieldBusy={busy} />
          ) : fieldName === "machine_learning_task" ? (
              <TaskEditor
                  inputValue={inputValue}
                  onChange={onEditingChange}
                  disabled={disabled}
              />
          ) : (
              <FieldEditor
                  fieldName={fieldName}
                  inputValue={inputValue}
                  onChange={onEditingChange}
                  disabled={disabled}
                  languageValue={languageToSelectValue(shownValue)}
              />
          )}
        </div>

        <div className="field-actions">
          <button
              className="button-primary"
              type="button"
              onClick={() => onReview("accept")}
              disabled={disabled || !canAcceptSuggestion}
          >
            {busy ? "A guardar..." : "Aceitar sugestão"}
          </button>

          <button
              className="button-secondary"
              type="button"
              onClick={() => onReview("edit")}
              disabled={disabled}
          >
            Confirmar edição
          </button>

          <button
              className="button-quiet"
              type="button"
              onClick={() => onReview("reject")}
              disabled={disabled || field.status === "rejected"}
          >
            Rejeitar
          </button>
        </div>
      </article>
  );
}
