// Funções puras de conversão entre os valores da API e os campos da interface.

import {
  FIELD_LABELS,
  LANGUAGE_CODE_NAMES,
  MACHINE_LEARNING_TASKS,
  type MachineLearningTask,
} from "../constants";
import type {
  CreatorIdentity,
  Metadata,
  MetadataField,
  MetadataFieldName,
} from "../types";

/** Valor "vazio": null, texto em branco, lista ou objeto sem chaves. */
export function isEmpty(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  if (typeof value === "string") return value.trim().length === 0;
  if (Array.isArray(value)) return value.length === 0;
  if (typeof value === "object") return Object.keys(value).length === 0;
  return false;
}

// ----------------------------------------------------------
// Tarefas de Machine Learning
// ----------------------------------------------------------

/** Filtra apenas as tarefas canónicas, na ordem em que são apresentadas. */
export function normalizeTaskSelection(value: unknown): MachineLearningTask[] {
  const values = Array.isArray(value) ? value : typeof value === "string" ? [value] : [];
  return MACHINE_LEARNING_TASKS
      .filter((task) => values.includes(task.value))
      .map((task) => task.value);
}

function displayTaskSelection(value: unknown): string {
  const selected = normalizeTaskSelection(value);
  if (!selected.length) return "Não identificada";
  return selected.map((item) =>
      MACHINE_LEARNING_TASKS.find((task) => task.value === item)?.label || item,
  ).join(", ");
}

// ----------------------------------------------------------
// Idiomas
// ----------------------------------------------------------

/** "Portuguese" -> "pt". Se não for um nome conhecido, devolve o texto em minúsculas. */
export function languageNameToCode(value: string): string {
  const normalizedLowerCase = value.trim().toLowerCase();
  const matchingCode = Object.entries(LANGUAGE_CODE_NAMES).find(
      ([, name]) => name.toLowerCase() === normalizedLowerCase,
  )?.[0];

  return matchingCode || normalizedLowerCase;
}

/** Valor do <select> de idioma (o primeiro idioma, como código). */
export function languageToSelectValue(value: unknown): string {
  const rawValue = Array.isArray(value) ? value[0] : value;
  return typeof rawValue === "string" ? languageNameToCode(rawValue) : "";
}

// ----------------------------------------------------------
// Apresentação e edição
// ----------------------------------------------------------

/** Texto mostrado ao utilizador para um valor sugerido/confirmado. */
export function displayValue(value: unknown, fieldName?: MetadataFieldName): string {
  if (isEmpty(value)) return "Não identificado";

  if (fieldName === "machine_learning_task") return displayTaskSelection(value);

  if (Array.isArray(value)) {
    if (value.some((item) => item !== null && typeof item === "object")) {
      return JSON.stringify(value, null, 2);
    }
    return value.map((item) => String(item)).join(", ");
  }

  if (typeof value === "object") return JSON.stringify(value, null, 2);

  return String(value);
}

/** Converte o valor da API no texto inicial do editor do campo. */
export function fieldToInput(fieldName: MetadataFieldName, value: unknown): string {
  if (isEmpty(value)) return "";

  if (fieldName === "creators") return JSON.stringify(value, null, 2);

  if (fieldName === "keywords" && Array.isArray(value)) {
    return value.map((item) => String(item)).join("\n");
  }

  if (fieldName === "machine_learning_task") {
    return JSON.stringify(normalizeTaskSelection(value));
  }

  // O <input type="date"> só aceita AAAA-MM-DD.
  if (fieldName === "date_published" && typeof value === "string") {
    return value.slice(0, 10);
  }

  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

/**
 * Converte o texto do editor no valor enviado à API.
 * (Os criadores não passam por aqui: vêm da lista validada por ORCID/ROR.)
 */
export function parseFieldInput(fieldName: MetadataFieldName, input: string): unknown {
  if (fieldName === "keywords") {
    return input
        .split("\n")
        .map((item) => item.trim())
        .filter(Boolean);
  }

  if (fieldName === "machine_learning_task") {
    if (!input.trim()) return [];
    try {
      return normalizeTaskSelection(JSON.parse(input));
    } catch {
      return normalizeTaskSelection(input);
    }
  }

  return input.trim();
}

/**
 * Valor que o utilizador está a ver no cartão: o confirmado ou, se ainda
 * não existir, a sugestão.
 */
export function currentFieldValue(field: MetadataField): unknown {
  return field.status === "confirmed" || !isEmpty(field.value)
      ? field.value
      : field.suggested_value;
}

/** Converte um valor da API no texto do editor (o idioma usa o código ISO). */
export function editorInputFromValue(
    fieldName: MetadataFieldName,
    value: unknown,
): string {
  return fieldName === "language"
      ? languageToSelectValue(value)
      : fieldToInput(fieldName, value);
}

/** Texto inicial do editor de um campo (antes de o utilizador escrever). */
export function defaultEditorInput(
    fieldName: MetadataFieldName,
    field: MetadataField,
): string {
  return editorInputFromValue(fieldName, currentFieldValue(field));
}

/** Data local de hoje (AAAA-MM-DD), para limitar o <input type="date">. */
export function getLocalDate(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

/** Nome do campo para mensagens de erro. */
export function fieldLabel(fieldName: string): string {
  return FIELD_LABELS[fieldName as MetadataFieldName] || fieldName;
}

/** O depósito Zenodo associa-se à comunidade ISCTE se houver uma organização ISCTE. */
export function hasIscteOrganization(metadata: Metadata | undefined): boolean {
  const creators = metadata?.creators.value;
  return (
      Array.isArray(creators) &&
      creators.some(
          (creator: CreatorIdentity) =>
              creator.creator_type === "organization" && /iscte/i.test(creator.name),
      )
  );
}
