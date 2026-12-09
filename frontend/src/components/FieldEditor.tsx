import { DATASET_TYPE_OPTIONS, DATA_MODALITY_OPTIONS, FIELD_LABELS, LANGUAGE_CODE_NAMES } from "../constants";
import type { MetadataFieldName } from "../types";
import { getLocalDate } from "../utils/metadata";

type Props = {
  fieldName: MetadataFieldName;
  inputValue: string;
  onChange: (value: string) => void;
  disabled: boolean;
  /** Código do idioma atual (só usado no campo "language"). */
  languageValue: string;
};

/** Editor genérico: <select> (idioma), <input type="date"> ou <textarea>. */
export function FieldEditor({
  fieldName,
  inputValue,
  onChange,
  disabled,
  languageValue,
}: Props) {
  const id = `editor-${fieldName}`;
  const enumOptions = fieldName === "dataset_type"
      ? DATASET_TYPE_OPTIONS
      : fieldName === "data_modality"
          ? DATA_MODALITY_OPTIONS
          : null;
  const enumValue = enumOptions?.some((option) => option === inputValue) ? inputValue : "";

  return (
      <>
        <label htmlFor={id}>
          {fieldName === "keywords"
              ? "Editar palavras-chave (uma por linha)"
              : "Editar valor"}
        </label>

        {enumOptions ? (
            <select
                id={id}
                className="field-editor"
                value={enumValue}
                onChange={(event) => onChange(event.target.value)}
                disabled={disabled}
            >
              <option value="">Escolhe uma opção...</option>
              {enumOptions.map((option) => (
                  <option key={option} value={option}>{option}</option>
              ))}
            </select>
        ) : fieldName === "language" ? (
            <select
                id={id}
                className="field-editor"
                value={inputValue}
                onChange={(event) => onChange(event.target.value)}
                disabled={disabled}
            >
              <option value="">Seleciona um idioma...</option>
              {/* Mantém visível um código fora da lista (ex.: "pt-BR"). */}
              {languageValue &&
                  !Object.prototype.hasOwnProperty.call(
                      LANGUAGE_CODE_NAMES,
                      languageValue,
                  ) && <option value={languageValue}>{languageValue}</option>}
              {Object.entries(LANGUAGE_CODE_NAMES).map(([code, language]) => (
                  <option key={code} value={code}>
                    {language}
                  </option>
              ))}
            </select>
        ) : fieldName === "date_published" ? (
            <input
                id={id}
                className="field-editor date-editor"
                type="date"
                max={getLocalDate()}
                value={inputValue}
                onChange={(event) => onChange(event.target.value)}
                disabled={disabled}
            />
        ) : (
            <textarea
                id={id}
                className="field-editor"
                rows={fieldName === "description" ? 5 : 3}
                value={inputValue}
                onChange={(event) => onChange(event.target.value)}
                placeholder={`Introduz ${FIELD_LABELS[fieldName].toLowerCase()}`}
                disabled={disabled}
            />
        )}
      </>
  );
}
