import { frozen } from '../../freeze'
import { isControlLabel } from '../../controlWork'
import { memo } from 'react'
import { Change } from '../dnevnik/preview'
import { DialogBigConf, Graph, Pk, Student } from '../../types'
import { ScoreCell, ScoreCellProps } from './ScoreCell'

export interface ColumnActions {
    setDialog: (dialog: DialogBigConf) => void
    save: ScoreCellProps['save']
}

export const TableColumn = memo(function TableColumn({
    lessonPk, date, group, day, graphPk, graph, suggestion, students, setDialog, save, highlight,
}: ColumnActions & {
    lessonPk: Pk
    date: string
    group: Pk
    day: Date
    graphPk: Pk | null
    graph: Graph['fields']
    students: Student[]
    highlight: Set<Pk>
    suggestion?: Change
}) {
    const suggested = new Map(suggestion?.cells.map(cell => [cell.student, cell.value]))

    return <div className={`table-graph${graphPk ? '' : ' suggested-column'}`}
        data-control-column={isControlLabel(graph.label) || undefined}>
        <button type="button" className="table-graph_label"
            title={graphPk ? 'Открыть графу' : 'Предложенная графа. Введите оценку или создайте графу в занятии.'}
            onClick={() => setDialog(graphPk ? { type: 'updateGraph', lessonPk, graphPk } : { type: 'updateLesson', lessonPk })}>
            {graph.label}
        </button>
        <div className="table-scores">
            {students.map(({ pk, fields }) =>
                <ScoreCell key={pk}
                    lessonPk={lessonPk}
                    date={date}
                    graphPk={graphPk}
                    studentPk={pk}
                    paused={frozen(fields, group)}
                    locked={frozen(fields, group, day)}
                    waiting={highlight.has(pk)}
                    studentName={`${fields.lastname} ${fields.firstname}`}
                    label={graph.label}
                    hint={suggested.get(pk)}
                    cell={graph.scores[pk]}
                    save={save}
                />,
            )}
        </div>
    </div>
})
