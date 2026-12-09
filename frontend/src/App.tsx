import { useState, type FormEvent } from "react";

import "./App.css";
import { errorMessage, postJson, ApiError } from "./api";
import { AnalysisPanel } from "./components/AnalysisPanel";
import { CroissantResultPanel } from "./components/CroissantResultPanel";
import { DatasetInspectionPanel } from "./components/DatasetInspectionPanel";
import { Hero, ServiceStatus, WorkflowNav } from "./components/Header";
import { MetadataFieldCard } from "./components/MetadataFieldCard";
import { RepositoryForm } from "./components/RepositoryForm";
import {
  ConfirmationStatusPanel,
  CroissantGenerationPanel,
} from "./components/ReviewPanels";
import { FIELD_LABELS, OPTIONAL_FIELDS, REQUIRED_FIELDS } from "./constants";
import { useCreators } from "./hooks/useCreators";
import { useOllamaStatus } from "./hooks/useOllamaStatus";
import type {
  AnalysisResult,
  ConfirmationResult,
  CroissantResult,
  ExtractionResult,
  MetadataFieldName,
  ReviewAction,
  ZenodoResult,
} from "./types";
import {
  defaultEditorInput,
  editorInputFromValue,
  hasIscteOrganization,
  isEmpty,
  languageNameToCode,
  parseFieldInput,
} from "./utils/metadata";

/**
 * Componente raiz: guarda o estado do fluxo e chama a API.
 *
 * Fluxo: repositório -> escolher dataset -> rever sugestões (campo a campo)
 * -> gerar Croissant -> descarregar ou publicar no Zenodo.
 * A apresentação está nos componentes de `./components`.
 */
function App() {
  // ----- Dados de cada etapa -----
  const [url, setUrl] = useState("");
  const [ref, setRef] = useState("");

  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [selectedDatasetPath, setSelectedDatasetPath] = useState("");

  const [extraction, setExtraction] = useState<ExtractionResult | null>(null);
  const [confirmation, setConfirmation] = useState<ConfirmationResult | null>(null);

  // Texto escrito pelo utilizador em cada editor (antes de confirmar).
  const [editingValues, setEditingValues] =
      useState<Partial<Record<MetadataFieldName, string>>>({});

  const [croissant, setCroissant] = useState<CroissantResult | null>(null);
  const [zenodoResult, setZenodoResult] = useState<ZenodoResult | null>(null);

  // ----- Feedback e estados de ocupação -----
  const [error, setError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [busyField, setBusyField] = useState<MetadataFieldName | null>(null);

  const creators = useCreators();
  const ollama = useOllamaStatus();

  // O pedido ao backend só inclui `ref` se o utilizador a preencheu.
  const repositoryRequest = () => ({
    url,
    ...(ref.trim() ? { ref: ref.trim() } : {}),
  });

  /** Apaga tudo o que depende do dataset/sugestões atuais. */
  function resetReviewState() {
    setExtraction(null);
    setConfirmation(null);
    setCroissant(null);
    setZenodoResult(null);
    setEditingValues({});
    creators.reset();
  }

  // ==========================================================
  // 1. ANALISAR REPOSITÓRIO
  // ==========================================================

  async function analyze(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setLoading(true);
    setError("");
    setSuccessMessage("");

    setAnalysis(null);
    setSelectedDatasetPath("");
    resetReviewState();

    try {
      const data = await postJson<AnalysisResult>(
          "/api/v1/analyze",
          repositoryRequest(),
          "Não foi possível analisar o repositório.",
      );

      setAnalysis(data);

      setSuccessMessage(
          data.dataset_candidates?.length > 0
              ? `Repositório analisado. Foram encontrados ${data.dataset_candidates.length} candidatos a datasets.`
              : "Repositório analisado, mas não foram encontrados datasets suportados.",
      );
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  // ==========================================================
  // 2. INSPECIONAR O DATASET E PEDIR SUGESTÕES À IA
  // ==========================================================

  async function extractDataset() {
    if (!selectedDatasetPath) {
      setError("Seleciona primeiro um dataset.");
      return;
    }

    if (!ollama.available || !ollama.modelInstalled) {
      setError("O Ollama ou o modelo configurado não estão disponíveis.");
      return;
    }

    setLoading(true);
    setError("");
    setSuccessMessage("");
    resetReviewState();

    try {
      const data = await postJson<ExtractionResult>(
          "/api/v1/extract-dataset",
          { ...repositoryRequest(), dataset_path: selectedDatasetPath },
          "Não foi possível extrair os metadados.",
      );

      setExtraction(data);
      setSuccessMessage("Dataset inspecionado. Revê agora as sugestões de metadados.");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  // ==========================================================
  // 3. REVER UM CAMPO (aceitar / editar / rejeitar)
  // ==========================================================

  async function reviewField(fieldName: MetadataFieldName, action: ReviewAction) {
    if (!extraction) return;

    const field = extraction.metadata[fieldName];
    let editedValue: unknown = undefined;

    if (action === "edit") {
      // Os criadores vêm da lista validada (ORCID/ROR), não de texto livre.
      editedValue = fieldName === "creators"
          ? creators.creators
          : parseFieldInput(
              fieldName,
              editingValues[fieldName] ?? defaultEditorInput(fieldName, field),
          );

      // A lista de tarefas ML pode ficar vazia; os restantes campos não.
      if (isEmpty(editedValue) && fieldName !== "machine_learning_task") {
        setError(`O campo "${FIELD_LABELS[fieldName]}" não pode ficar vazio.`);
        return;
      }
    }

    setBusyField(fieldName);
    setError("");
    setSuccessMessage("");

    try {
      const review = {
        action,
        ...(action === "edit" ? { value: editedValue } : {}),
      };

      // A IA sugere o idioma por nome ("Portuguese"), mas o backend valida
      // códigos ISO ("pt"): converte-se antes de aceitar a sugestão.
      const suggestedLanguage = extraction.metadata.language.suggested_value;
      const metadataForReview =
          fieldName === "language" && action === "accept"
              ? {
                ...extraction.metadata,
                language: {
                  ...extraction.metadata.language,
                  suggested_value: Array.isArray(suggestedLanguage)
                      ? suggestedLanguage.map((language) =>
                          typeof language === "string"
                              ? languageNameToCode(language)
                              : language,
                      )
                      : typeof suggestedLanguage === "string"
                          ? languageNameToCode(suggestedLanguage)
                          : suggestedLanguage,
                },
              }
              : extraction.metadata;

      let result: ConfirmationResult;

      try {
        result = await postJson<ConfirmationResult>(
            "/api/v1/metadata/confirm",
            { metadata: metadataForReview, reviews: { [fieldName]: review } },
            "Não foi possível guardar a revisão.",
        );
      } catch (err) {
        // Valor editado inválido (422): mantém-se o texto do utilizador no
        // cartão, como "por rever", para que o possa corrigir.
        if (action === "edit" && err instanceof ApiError && err.status === 422) {
          setExtraction((previous) =>
                  previous && {
                    ...previous,
                    metadata: {
                      ...previous.metadata,
                      [fieldName]: {
                        ...previous.metadata[fieldName],
                        value: editedValue,
                        status: "suggested",
                      },
                    },
                  },
          );
          setConfirmation(null);
          setCroissant(null);
        }
        throw err;
      }

      setExtraction((previous) =>
          previous && { ...previous, metadata: result.metadata },
      );
      setConfirmation(result);

      // O editor passa a mostrar o valor que o backend guardou.
      setEditingValues((previous) => ({
        ...previous,
        [fieldName]: editorInputFromValue(
            fieldName,
            result.metadata[fieldName].value,
        ),
      }));

      // Qualquer alteração invalida um Croissant gerado anteriormente.
      setCroissant(null);

      const label = FIELD_LABELS[fieldName];
      setSuccessMessage(
          action === "accept"
              ? `Sugestão de "${label}" confirmada.`
              : action === "edit"
                  ? `Campo "${label}" editado e confirmado.`
                  : `Campo "${label}" rejeitado. Terás de o preencher ou resolver antes de gerar Croissant.`,
      );
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyField(null);
    }
  }

  // ==========================================================
  // ESTADO DOS CAMPOS OBRIGATÓRIOS
  // ==========================================================

  const pendingFields: MetadataFieldName[] = extraction
      ? REQUIRED_FIELDS.filter((fieldName) => {
        const field = extraction.metadata[fieldName];
        return field.status !== "confirmed" || isEmpty(field.value);
      })
      : [...REQUIRED_FIELDS];

  // O Croissant Baker só suporta ficheiros tabulares.
  const croissantFormatSupported =
      extraction !== null &&
      [".csv", ".tsv", ".xlsx", ".xls"].includes(extraction.selected_dataset.format.toLowerCase());

  const canGenerateCroissant =
      extraction !== null &&
      croissantFormatSupported &&
      pendingFields.length === 0 &&
      !loading &&
      busyField === null;

  // ==========================================================
  // 4. GERAR CROISSANT
  // ==========================================================

  async function generateCroissant() {
    if (!extraction || pendingFields.length > 0) {
      setError("Confirma todos os campos obrigatórios antes de gerar Croissant.");
      return;
    }

    setLoading(true);
    setError("");
    setSuccessMessage("");
    setCroissant(null);
    setZenodoResult(null);

    try {
      const data = await postJson<CroissantResult>(
          "/api/v1/croissant/generate",
          {
            ...repositoryRequest(),
            dataset_path: selectedDatasetPath,
            metadata: extraction.metadata,
          },
          "Não foi possível gerar o Croissant.",
      );

      setCroissant(data);
      setSuccessMessage("Croissant gerado e validado com sucesso!");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  // ==========================================================
  // 5. PUBLICAR NO ZENODO (sandbox)
  // ==========================================================

  async function publishCroissant() {
    if (!croissant) return;

    setLoading(true);
    setPublishing(true);
    setError("");
    setZenodoResult(null);

    try {
      const data = await postJson<ZenodoResult>(
          "/api/v1/zenodo/publish",
          {
            croissant: croissant.croissant,
            title: extraction?.metadata.title.value || "Dataset",
            description:
                extraction?.metadata.description.value ||
                "Dataset with Croissant metadata.",
            iscte_affiliated: hasIscteOrganization(extraction?.metadata),
          },
          "Não foi possível publicar no Zenodo.",
      );

      setZenodoResult(data);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
      setPublishing(false);
    }
  }

  // ==========================================================
  // DESCARREGAR croissant.json
  // ==========================================================

  function downloadCroissant() {
    if (!croissant) return;

    const json = JSON.stringify(croissant.croissant, null, 2);
    const blob = new Blob([json], { type: "application/ld+json;charset=utf-8" });

    // Link temporário só para disparar o descarregamento no browser.
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = downloadUrl;
    link.download = croissant.filename || "croissant.json";

    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    URL.revokeObjectURL(downloadUrl);
  }

  // ==========================================================
  // INTERFACE
  // ==========================================================

  const renderField = (fieldName: MetadataFieldName, required = false) => {
    if (!extraction) return null;

    return (
        <MetadataFieldCard
            key={fieldName}
            fieldName={fieldName}
            field={extraction.metadata[fieldName]}
            required={required}
            editingValue={editingValues[fieldName]}
            onEditingChange={(value) =>
                setEditingValues((previous) => ({ ...previous, [fieldName]: value }))
            }
            onReview={(action) => void reviewField(fieldName, action)}
            creators={creators}
            busy={busyField === fieldName}
            loading={loading}
        />
    );
  };

  return (
      <main className="page">
        <Hero />

        <WorkflowNav
            analyzed={analysis !== null}
            extracted={extraction !== null}
            generated={croissant !== null}
        />

        <ServiceStatus status={ollama} />

        <RepositoryForm
            url={url}
            onUrlChange={setUrl}
            gitRef={ref}
            onRefChange={setRef}
            loading={loading}
            onSubmit={(event) => void analyze(event)}
        />

        {error && (
            <section className="message error">
              <p>{error}</p>
            </section>
        )}

        {successMessage && (
            <section className="message success">
              <p>{successMessage}</p>
            </section>
        )}

        {analysis && (
            <AnalysisPanel
                analysis={analysis}
                selectedDatasetPath={selectedDatasetPath}
                onSelectDataset={(path) => {
                  setSelectedDatasetPath(path);
                  // Mudar de dataset invalida tudo o que dependia do anterior.
                  setExtraction(null);
                  setConfirmation(null);
                  setCroissant(null);
                  setZenodoResult(null);
                }}
                onExtract={() => void extractDataset()}
                loading={loading}
                aiReady={Boolean(ollama.available && ollama.modelInstalled)}
            />
        )}

        {extraction && (
            <>
              <DatasetInspectionPanel dataset={extraction.selected_dataset} quality={extraction.quality} />

              <section className="panel">
                <p className="eyebrow">HUMAN REVIEW</p>

                <h2>Revisão dos metadados</h2>

                <p className="hint">
                  A IA apresenta sugestões, mas és tu quem decide quais os valores
                  que ficam confirmados. Podes aceitar, editar ou rejeitar cada
                  campo.
                </p>

                <p className="hint">
                  Os campos assinalados com * são obrigatórios para gerar o
                  Croissant nesta aplicação.
                </p>

                <div className="metadata-grid">
                  {REQUIRED_FIELDS.map((fieldName) => renderField(fieldName, true))}
                  {OPTIONAL_FIELDS.map((fieldName) => renderField(fieldName))}
                </div>
              </section>

              <ConfirmationStatusPanel
                  metadata={extraction.metadata}
                  pendingFields={pendingFields}
                  rejectedFields={confirmation?.rejected_fields ?? []}
              />

              <CroissantGenerationPanel
                  formatSupported={croissantFormatSupported}
                  canGenerate={canGenerateCroissant}
                  loading={loading}
                  onGenerate={() => void generateCroissant()}
              />
            </>
        )}

        {croissant && (
            <CroissantResultPanel
                croissant={croissant}
                zenodoResult={zenodoResult}
                publishing={publishing}
                loading={loading}
                onDownload={downloadCroissant}
                onPublish={() => void publishCroissant()}
            />
        )}
      </main>
  );
}

export default App;
