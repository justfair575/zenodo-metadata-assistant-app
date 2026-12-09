// Cliente HTTP mínimo para a API do backend.

// Em desenvolvimento o proxy do Vite reencaminha /api para o backend local.
// Define VITE_API_URL apenas se o frontend e o backend estiverem em origens diferentes.
export const API_URL = import.meta.env.VITE_API_URL ?? "";

/** Erro de uma resposta HTTP não-2xx, com o código de estado. */
export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * Extrai uma mensagem legível do corpo de erro do FastAPI
 * (`detail` pode ser texto ou um objeto com `message`).
 */
export function getErrorMessage(data: unknown, fallback: string): string {
  if (typeof data !== "object" || data === null || !("detail" in data)) {
    return fallback;
  }

  const detail = data.detail;
  if (typeof detail === "string") return detail;

  if (
      typeof detail === "object" &&
      detail !== null &&
      "message" in detail &&
      typeof detail.message === "string"
  ) {
    const quality = "quality" in detail ? detail.quality : undefined;
    if (typeof quality === "object" && quality !== null) {
      const errors = "errors" in quality && Array.isArray(quality.errors)
          ? quality.errors.filter((item): item is string => typeof item === "string")
          : [];
      const warnings = "warnings" in quality && Array.isArray(quality.warnings)
          ? quality.warnings.filter((item): item is string => typeof item === "string")
          : [];
      return [detail.message, ...errors.map((item) => `Erro: ${item}`), ...warnings.map((item) => `Aviso: ${item}`)].join("\n");
    }

    const pending = "pending_fields" in detail ? detail.pending_fields : undefined;

    if (Array.isArray(pending) && pending.length > 0) {
      return `${detail.message} Campos pendentes: ${pending.join(", ")}.`;
    }

    return detail.message;
  }

  return fallback;
}

async function request<T>(
    path: string,
    init: RequestInit | undefined,
    fallbackMessage: string,
): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, init);
  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new ApiError(getErrorMessage(data, fallbackMessage), response.status);
  }

  return data as T;
}

/** POST com corpo JSON. Lança `ApiError` se a resposta não for 2xx. */
export function postJson<T>(
    path: string,
    body: unknown,
    fallbackMessage: string,
): Promise<T> {
  return request<T>(
      path,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      fallbackMessage,
  );
}

/** GET. Lança `ApiError` se a resposta não for 2xx. */
export function getJson<T>(path: string, fallbackMessage: string): Promise<T> {
  return request<T>(path, undefined, fallbackMessage);
}

/** Mensagem de um erro desconhecido capturado num `catch`. */
export function errorMessage(err: unknown, fallback = "Erro inesperado."): string {
  return err instanceof Error ? err.message : fallback;
}
