import type { MetadataFieldName } from "./types";

// Campos que o utilizador TEM de confirmar antes de gerar o Croissant.
// Tem de coincidir com REQUIRED_FIELDS em backend/app/metadata_schema.py.
export const REQUIRED_FIELDS: MetadataFieldName[] = [
  "title",
  "description",
  "creators",
  "license",
  "date_published",
  "dataset_type",
  "data_modality",
];

// Campos opcionais, pela ordem em que aparecem na interface.
export const OPTIONAL_FIELDS: MetadataFieldName[] = [
  "keywords",
  "machine_learning_task",
  "language",
  "number_of_records",
];

// `value` é o valor canónico enviado ao backend; `label` é o texto mostrado.
export const MACHINE_LEARNING_TASKS = [
  { value: "Binary classification", label: "Classificação binária" },
  { value: "Multiclass classification", label: "Classificação multiclasse" },
  { value: "Text classification", label: "Classificação de texto" },
  { value: "Image classification", label: "Classificação de imagens" },
  { value: "Regression", label: "Regressão" },
  { value: "Clustering", label: "Agrupamento (clustering)" },
  { value: "Anomaly detection", label: "Deteção de anomalias" },
  { value: "Ranking", label: "Ranking" },
  { value: "Recommendation", label: "Recomendação" },
  { value: "Forecasting", label: "Previsão (forecasting)" },
  { value: "Object detection", label: "Deteção de objetos" },
] as const;

export type MachineLearningTask =
    typeof MACHINE_LEARNING_TASKS[number]["value"];

export const FIELD_LABELS: Record<MetadataFieldName, string> = {
  title: "Título",
  description: "Descrição",
  creators: "Criadores",
  license: "Licença",
  date_published: "Data de publicação",
  keywords: "Palavras-chave",
  dataset_type: "Tipo de dataset",
  machine_learning_task: "Tarefa de Machine Learning",
  data_modality: "Modalidade dos dados",
  language: "Idioma",
  number_of_records: "Número de registos",
};

export const DATASET_TYPE_OPTIONS = [
  "Tabular", "Textual", "Semi-structured", "Time Series", "Log-based", "Hierarchical", "Graph-based",
] as const;

export const DATA_MODALITY_OPTIONS = [
  "Tabular", "Textual", "Semiestruturada", "Imagem", "Áudio", "Vídeo", "Séries temporais", "Geoespacial", "Multimodal",
] as const;

// Código ISO 639-1 -> nome do idioma. O backend valida CÓDIGOS, enquanto a IA
// sugere NOMES completos: a interface converte entre os dois.
export const LANGUAGE_CODE_NAMES: Record<string, string> = {
  ar: "Arabic",
  bg: "Bulgarian",
  zh: "Chinese",
  hr: "Croatian",
  cs: "Czech",
  da: "Danish",
  nl: "Dutch",
  en: "English",
  et: "Estonian",
  fi: "Finnish",
  fr: "French",
  de: "German",
  el: "Greek",
  he: "Hebrew",
  hi: "Hindi",
  hu: "Hungarian",
  id: "Indonesian",
  it: "Italian",
  ja: "Japanese",
  ko: "Korean",
  no: "Norwegian",
  pl: "Polish",
  pt: "Portuguese",
  ro: "Romanian",
  ru: "Russian",
  sr: "Serbian",
  sk: "Slovak",
  sl: "Slovenian",
  es: "Spanish",
  sv: "Swedish",
  th: "Thai",
  tr: "Turkish",
  uk: "Ukrainian",
  vi: "Vietnamese",
};
