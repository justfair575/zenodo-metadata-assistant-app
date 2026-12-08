import { MACHINE_LEARNING_TASKS, type MachineLearningTask } from "../constants";
import { normalizeTaskSelection } from "../utils/metadata";

type Props = {
  /** Texto do editor: lista JSON das tarefas selecionadas (ex.: '["Regression"]'). */
  inputValue: string;
  onChange: (value: string) => void;
  disabled: boolean;
};

/** Caixas de seleção para as tarefas de Machine Learning (uma ou mais). */
export function TaskEditor({ inputValue, onChange, disabled }: Props) {
  // O texto do editor pode estar malformado; nesse caso não há seleção.
  let selectedTasks: MachineLearningTask[] = [];
  try {
    selectedTasks = normalizeTaskSelection(inputValue ? JSON.parse(inputValue) : []);
  } catch {
    selectedTasks = [];
  }

  return (
      <div className="task-editor">
        <span className="task-editor-title">Seleciona uma ou mais tarefas</span>
        <p className="editor-help">
          A IA sugere no máximo uma tarefa principal. Podes selecionar
          outras tarefas se também forem adequadas ao dataset. Se não
          selecionares nenhuma, confirma a lista vazia ou rejeita a sugestão.
        </p>
        <div className="task-checkbox-list">
          {MACHINE_LEARNING_TASKS.map((task) => (
              <label className="task-checkbox" key={task.value}>
                <input
                    type="checkbox"
                    checked={selectedTasks.includes(task.value)}
                    disabled={disabled}
                    onChange={(event) => {
                      const nextTasks = event.target.checked
                          ? [...selectedTasks, task.value]
                          : selectedTasks.filter((item) => item !== task.value);
                      onChange(JSON.stringify(nextTasks));
                    }}
                />
                <span>{task.label}</span>
              </label>
          ))}
        </div>
      </div>
  );
}
