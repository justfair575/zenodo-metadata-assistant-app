import { useEffect, useState } from "react";

import { API_URL } from "../api";

export type OllamaStatus = {
  /** `null` enquanto a verificação está a decorrer. */
  available: boolean | null;
  modelInstalled: boolean | null;
  configuredModel: string;
};

/** Consulta o backend uma vez para saber se o Ollama e o modelo estão prontos. */
export function useOllamaStatus(): OllamaStatus {
  const [status, setStatus] = useState<OllamaStatus>({
    available: null,
    modelInstalled: null,
    configuredModel: "Ollama",
  });

  useEffect(() => {
    // Evita atualizar o estado se o componente for desmontado entretanto.
    let cancelled = false;

    fetch(`${API_URL}/api/v1/ollama-status`)
        .then((response) => response.json())
        .then((data) => {
          if (cancelled) return;
          setStatus((previous) => ({
            available: data.available,
            modelInstalled: data.model_installed,
            configuredModel: data.configured_model || previous.configuredModel,
          }));
        })
        .catch(() => {
          if (cancelled) return;
          setStatus((previous) => ({
            ...previous,
            available: false,
            modelInstalled: false,
          }));
        });

    return () => {
      cancelled = true;
    };
  }, []);

  return status;
}
