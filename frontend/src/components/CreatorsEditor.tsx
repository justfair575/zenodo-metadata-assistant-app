import type { CreatorsController } from "../hooks/useCreators";

type Props = {
  controller: CreatorsController;
  /** Há uma operação global em curso (ex.: pedido ao backend). */
  loading: boolean;
  /** Este campo está a ser guardado. */
  fieldBusy: boolean;
};

/** Editor dos criadores: adicionar por ORCID (pessoa) ou ROR (organização). */
export function CreatorsEditor({ controller, loading, fieldBusy }: Props) {
  const {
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
    addResearcherByOrcid,
    addOrganizationByRor,
    removeCreator,
  } = controller;

  return (
      <div className="creators-editor">
        <label htmlFor="creator-orcid">Adicionar investigador através de ORCID iD</label>
        <div className="ror-entry">
          <input
              id="creator-orcid"
              type="text"
              value={orcidInput}
              onChange={(event) => setOrcidInput(event.target.value)}
              placeholder="Ex.: 0000-0002-1825-0097 ou URL ORCID"
              disabled={loading || orcidBusy || hasPerson}
          />
          <button
              type="button"
              className="button-primary"
              onClick={() => void addResearcherByOrcid()}
              disabled={loading || orcidBusy || !orcidInput.trim() || hasPerson}
          >
            {orcidBusy ? "À espera da autenticação..." : "Autenticar e confirmar"}
          </button>
        </div>
        <p className="editor-help">
          Será aberta uma janela ORCID para autenticação. O investigador só é
          confirmado se a conta autenticada corresponder ao ORCID iD introduzido.
        </p>

        <label htmlFor="creator-ror">Adicionar organização através de ROR ID</label>
        <div className="ror-entry">
          <input
              id="creator-ror"
              type="text"
              value={rorInput}
              onChange={(event) => setRorInput(event.target.value)}
              placeholder="Ex.: 01c27hj86 ou https://ror.org/01c27hj86"
              disabled={loading || rorBusy}
          />
          <button
              type="button"
              className="button-secondary"
              onClick={() => void addOrganizationByRor()}
              disabled={loading || rorBusy || !rorInput.trim()}
          >
            {rorBusy ? "A validar..." : "Validar e adicionar"}
          </button>
        </div>
        <p className="editor-help">
          A designação da organização é obtida automaticamente no registo ROR.
          A existência de um registo ROR não comprova autorização para representar
          essa organização.
        </p>

        {error && <p className="creator-feedback error">{error}</p>}
        {message && <p className="creator-feedback success">{message}</p>}

        {creators.length > 0 ? (
            <ul className="creator-list">
              {creators.map((creator, index) => (
                  <li key={`${creator.creator_type}-${creator.orcid_id || creator.ror_id}`}>
                    <div>
                      <strong>{creator.name}</strong>
                      <span>
                        {creator.creator_type === "person"
                            ? `Investigador · ORCID ${creator.orcid_id}`
                            : `Organização · ROR ${creator.ror_id}`}
                      </span>
                    </div>
                    <button
                        type="button"
                        className="button-quiet"
                        onClick={() => removeCreator(index)}
                        disabled={loading || fieldBusy}
                    >
                      Remover
                    </button>
                  </li>
              ))}
            </ul>
        ) : (
            <p className="creator-empty">Ainda não adicionaste investigadores ou organizações.</p>
        )}
      </div>
  );
}
