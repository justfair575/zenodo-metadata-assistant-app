import type { DatasetInspection } from "../types";

/** Resumo técnico do dataset inspecionado (formato, tamanho, colunas). */
export function DatasetInspectionPanel({ dataset }: { dataset: DatasetInspection }) {
  return (
      <section className="panel">
        <p className="eyebrow">DATASET INSPECTION</p>

        <h2>Inspeção do dataset</h2>

        <p>
          <strong>Ficheiro:</strong> {dataset.path}
        </p>

        <div className="details">
          <span>Formato</span>
          <strong>{dataset.format}</strong>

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
