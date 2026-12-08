import { useState } from "react";

import { errorMessage, getJson } from "../api";
import type { CreatorIdentity, OrcidValidation, RorValidation } from "../types";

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
      const researcher = await getJson<OrcidValidation>(
          `/api/v1/orcid/validate/${encodeURIComponent(identifier)}`,
          "Não foi possível validar o ORCID iD.",
      );

      if (!researcher.valid || !researcher.exists || !researcher.name) {
        throw new Error("O ORCID iD não corresponde a um investigador com nome público.");
      }

      setCreators((previous) => {
        if (previous.some((item) => item.creator_type === "person")) return previous;
        return [
          ...previous,
          {
            creator_type: "person",
            name: researcher.name,
            orcid_id: researcher.orcid_id,
          },
        ];
      });
      setOrcidInput("");
      setMessage(`Investigador obtido do registo ORCID: ${researcher.name}.`);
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
