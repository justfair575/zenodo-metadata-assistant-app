import { useState } from "react";

import { API_URL, errorMessage, getJson } from "../api";
import type { CreatorIdentity, RorValidation } from "../types";

/**
 * Estado e ações da lista de criadores (investigadores via ORCID e
 * organizações via ROR).
 *
 * Os nomes nunca são escritos pelo utilizador: vêm sempre dos registos
 * públicos ORCID/ROR através do backend.
 */
export function useCreators() {
  const [creators, setCreators] = useState<CreatorIdentity[]>([]);
  const [orcidInput, setOrcidInput] = useState("");
  const [orcidBusy, setOrcidBusy] = useState(false);
  const [rorInput, setRorInput] = useState("");
  const [rorBusy, setRorBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  // Nesta versão só é permitido um investigador (várias organizações são OK).
  const hasPerson = creators.some((item) => item.creator_type === "person");

  /** Limpa tudo (nova análise de repositório ou novo dataset). */
  function reset() {
    setCreators([]);
    setOrcidInput("");
    setRorInput("");
    setMessage("");
    setError("");
  }

  async function addResearcherByOrcid() {
    const identifier = orcidInput.trim();
    if (!identifier) {
      setError("Introduz um ORCID iD ou URL ORCID.");
      return;
    }

    setOrcidBusy(true);
    setError("");
    setMessage("");

    try {
      const popup = window.open(`${API_URL}/api/v1/orcid/authorize`, "orcid-authentication", "popup,width=600,height=720");
      if (!popup) throw new Error("Permite janelas pop-up para autenticar com a ORCID.");

      const creator = await new Promise<CreatorIdentity>((resolve, reject) => {
        let settled = false;
        let closeCheck = 0;
        const finish = (error?: Error, result?: CreatorIdentity) => {
          if (settled) return;
          settled = true;
          window.removeEventListener("message", onMessage);
          window.clearInterval(closeCheck);
          if (error) reject(error);
          else if (result) resolve(result);
        };
        const onMessage = (event: MessageEvent) => {
          const data = event.data;
          if (event.origin !== window.location.origin || data?.source !== "zenodo-metadata-orcid") return;
          if (data.status === "error") finish(new Error(data.message || "Autenticação ORCID cancelada."));
          else if (data.creator) finish(undefined, data.creator as CreatorIdentity);
          else finish(new Error("A ORCID não devolveu a identidade autenticada."));
        };
        window.addEventListener("message", onMessage);
        closeCheck = window.setInterval(() => {
          if (popup.closed) finish(new Error("A janela de autenticação ORCID foi fechada."));
        }, 500);
      });
      const normalize = (value: string) => value.trim().replace(/^https?:\/\/(www\.)?orcid\.org\//i, "").replace(/\s/g, "");
      if (normalize(creator.orcid_id || "").toUpperCase() !== normalize(identifier).toUpperCase()) {
        throw new Error("O ORCID autenticado não corresponde ao ID introduzido.");
      }
      if (!creator.name || !creator.orcid_id) throw new Error("A ORCID não devolveu uma identidade válida.");

      setCreators((previous) => previous.some((item) => item.creator_type === "person") ? previous : [...previous, creator]);
      setOrcidInput("");
      setMessage(`ORCID autenticado e confirmado: ${creator.name}.`);
    } catch (err) {
      setError(errorMessage(err, "Erro ao validar o investigador."));
    } finally {
      setOrcidBusy(false);
    }
  }

  async function addOrganizationByRor() {
    const identifier = rorInput.trim();
    if (!identifier) {
      setError("Introduz um ROR ID ou URL ROR.");
      return;
    }

    setRorBusy(true);
    setError("");
    setMessage("");

    try {
      const organization = await getJson<RorValidation>(
          `/api/v1/ror/validate/${encodeURIComponent(identifier)}`,
          "Não foi possível validar o ROR ID.",
      );

      if (!organization.valid || !organization.exists || !organization.name) {
        throw new Error("O ROR ID não corresponde a uma organização válida.");
      }

      setCreators((previous) => {
        const alreadyAdded = previous.some(
            (item) =>
                item.creator_type === "organization" &&
                item.ror_id === organization.ror_id,
        );
        if (alreadyAdded) return previous;
        return [
          ...previous,
          {
            creator_type: "organization",
            name: organization.name,
            ror_id: organization.ror_id,
          },
        ];
      });
      setRorInput("");
      setMessage(`Organização adicionada a partir do registo ROR: ${organization.name}.`);
    } catch (err) {
      setError(errorMessage(err, "Erro ao validar a organização."));
    } finally {
      setRorBusy(false);
    }
  }

  function removeCreator(index: number) {
    const removed = creators[index];
    setCreators((previous) => previous.filter((_, itemIndex) => itemIndex !== index));

    if (removed?.creator_type === "person") setOrcidInput("");
  }

  return {
    creators,
    hasPerson,
    orcidInput,
    setOrcidInput,
    orcidBusy,
    rorInput,
    setRorInput,
    rorBusy,
    message,
    error,
    reset,
    addResearcherByOrcid,
    addOrganizationByRor,
    removeCreator,
  };
}

export type CreatorsController = ReturnType<typeof useCreators>;
