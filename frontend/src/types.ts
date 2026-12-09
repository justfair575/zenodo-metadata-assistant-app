// Tipos partilhados com a API do backend (espelham os modelos Pydantic).
//
// Cada campo de metadados tem um valor SUGERIDO (IA/regras) e um valor
// CONFIRMADO (utilizador). Só o valor confirmado entra no Croissant.

export type ReviewStatus = "suggested" | "confirmed" | "rejected";
export type ReviewAction = "accept" | "edit" | "reject";

export type CreatorIdentity = {
  creator_type: "person" | "organization";
  name: string;
  orcid_id?: string | null;
  ror_id?: string | null;
};

export type RorValidation = {
  valid: boolean;
  exists: boolean;
  ror_id: string;
  ror_url: string;
  name: string;
};

export type OrcidValidation = {
  valid: boolean;
  exists: boolean;
  orcid_id: string;
  orcid_url: string;
  name: string;
};

export type MetadataField = {
  suggested_value: unknown;
  value: unknown;
  source: string | null;
  evidence: string | null;
  confidence: number;
  status: ReviewStatus;
};

export type MetadataFieldName =
    | "title"
    | "description"
    | "creators"
    | "license"
    | "date_published"
    | "keywords"
    | "dataset_type"
    | "machine_learning_task"
    | "data_modality"
    | "language"
    | "number_of_records";

export type Metadata = {
  title: MetadataField;
  description: MetadataField;
  creators: MetadataField;
  license: MetadataField;
  date_published: MetadataField;
  keywords: MetadataField;
  dataset_type: MetadataField;
  machine_learning_task: MetadataField;
  data_modality: MetadataField;
  language: MetadataField;
  number_of_records: MetadataField;
  splits: Record<string, unknown>;
  additional_information: MetadataField[];
  missing_information: string[];
};

export type DatasetCandidate = {
  path: string;
  size: number;
  extension: string;
  sha?: string;
  confidence: string;
};

export type Repository = {
  full_name: string;
  url: string;
  description: string | null;
  default_branch: string;
  selected_ref: string;
  commit_sha: string;
  license: string | null;
};

export type Inventory = {
  total_files: number;
  metadata_files_found: number;
  metadata_files_read: number;
  dataset_candidates_found: number;
  dataset_candidates_returned: number;
};

export type AnalysisResult = {
  repository: Repository;
  inventory: Inventory;
  dataset_candidates: DatasetCandidate[];
  warnings: string[];
};

export type DatasetInspection = {
  path: string;
  size: number;
  format: string;
  encoding: string;
  delimiter: string;
  sheet_name?: string;
  number_of_records: number;
  number_of_columns: number;
  columns: {
    name: string;
    inferred_type: string;
    missing_values: number;
  }[];
  sample_rows: Record<string, string>[];
  quality?: DatasetQuality;
};

export type DatasetQuality = {
  valid: boolean;
  errors: string[];
  warnings: string[];
};

export type ExtractionResult = {
  repository: Repository;
  inventory: Inventory;
  selected_dataset: DatasetInspection;
  metadata: Metadata;
  dataset_candidates: DatasetCandidate[];
  warnings: string[];
  quality?: DatasetQuality;
};

export type ConfirmationResult = {
  metadata: Metadata;
  confirmed: boolean;
  pending_fields: string[];
  rejected_fields: string[];
  can_generate_croissant: boolean;
};

export type CroissantResult = {
  filename: string;
  format: string;
  validated: boolean;
  repository: string;
  commit_sha: string;
  selected_dataset: string;
  metadata_verified?: boolean;
  croissant: Record<string, unknown>;
};

export type ZenodoResult = {
  id: number;
  doi?: string | null;
  url?: string | null;
};
