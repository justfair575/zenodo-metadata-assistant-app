import type { DatasetInspection, DatasetQuality } from "../types";

/** Resumo técnico do dataset inspecionado (formato, tamanho, colunas). */
export function DatasetInspectionPanel({ dataset, quality }: { dataset: DatasetInspection; quality?: DatasetQuality }) {
  return (
      <section className="panel">
        <p className="eyebrow">INSPEÇÃO DO CONJUNTO DE DADOS</p>

        <h2>Inspeção do dataset</h2>

        <p>
          <strong>Ficheiro:</strong> {dataset.path}
        </p>

        {quality && (
          <section className={`message ${quality.valid ? "success" : "error"}`} role="status">
            <h3>{quality.valid ? "Dataset válido para utilização" : "Dataset inválido para utilização"}</h3>
            <p>
              {quality.valid
                ? "A estrutura permite continuar o fluxo da aplicação."
                : "A aplicação bloqueia este dataset porque foram encontrados os problemas estruturais abaixo. Corrige-os no ficheiro e volta a analisá-lo."}
            </p>
            {quality.errors.length > 0 && (
              <>
                <strong>Erros que impedem a utilização</strong>
                <ul>{quality.errors.map((item, index) => <li key={`error-${index}`}>{item}</li>)}</ul>
              </>
            )}
            {quality.warnings.length > 0 && (
              <>
                <strong>Avisos de qualidade</strong>
                <ul>{quality.warnings.map((item, index) => <li key={`warning-${index}`}>{item}</li>)}</ul>
              </>
            )}
          </section>
        )}

        <div className="details">
          <span>Formato</span>
          <strong>{dataset.format}</strong>

          {dataset.sheet_name && <><span>Folha Excel</span><strong>{dataset.sheet_name}</strong></>}

          <span>Tamanho</span>
          <strong>{dataset.size.toLocaleString()} bytes</strong>

          <span>Codificação</span>
          <strong>{dataset.encoding}</strong>

          <span>Delimitador</span>
          <strong>{JSON.stringify(dataset.delimiter)}</strong>

          <span>Número de registos</span>
          <strong>{dataset.number_of_records}</strong>

          <span>Número de colunas</span>
          <strong>{dataset.number_of_columns}</strong>
        </div>

        <h3>Colunas identificadas</h3>

        <ul className="file-list">
          {dataset.columns.map((column) => (
              <li key={column.name}>
                <strong>{column.name}</strong>

                <span className="field-status">
                  {column.inferred_type} · {column.missing_values} valores em falta
                </span>
              </li>
          ))}
        </ul>
      </section>
  );
}
