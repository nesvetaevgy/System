import { frozen } from '../../freeze'
import { useState } from 'react'
import { Cell, Lesson, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost } from '../../utils'
import { Label, matchRows, suggest, Work } from './csv'

interface Edit { value: string, selected: boolean }

export function Preview({ work, students, lesson, graph, label, setBusy, setDone }: {
    work: Work
    students: Student[]
    lesson: Lesson
    graph: number
    label: Label
    setBusy: (busy: boolean) => void
    setDone: (count: number) => void
}) {
    const { allGraphs, setAllGraphs } = useJournal()
    const [edits, setEdits] = useState<Record<number, Edit>>({})
    const [failed, setFailed] = useState(false)
    const column = allGraphs[graph]
    const rows = matchRows(work.rows, students).map((row, index) => {
        const pk = row.student?.pk
        const before = pk ? column.scores[pk]?.score ?? '' : ''
        const absent = pk && lesson.fields.graphs_pk.some(id => /^[НПБДО-]$/i.test(allGraphs[id]?.scores[pk]?.score ?? ''))
        const grade = suggest(row, label)
        const locked = row.student && frozen(row.student.fields, lesson.fields.class_pk, lesson.fields.date)
        const reason = locked ? 'Заморожен' : row.conflict || (absent ? 'Отметка о пропуске' : !grade ? 'Нет сданного результата' : '')
        const edit = edits[index] ?? { value: grade, selected: !before && !reason }
        const same = before === edit.value
        return { ...row, index, before, reason, same, ...edit }
    })
    const cells = rows.flatMap(row => row.student && row.selected && !row.reason && !row.same ?
        [{ student: row.student.pk, before: row.before, value: row.value, replace: !!row.before }] : [])

    async function save() {
        if (!cells.length) return
        setBusy(true)
        try {
            const scores = await fetchPost<Record<number, Cell>>('import_yandex', {
                lesson_pk: lesson.pk, date: lesson.fields.date.toISOString().slice(0, 10),
                group: lesson.fields.class_pk, subject: lesson.fields.subject_pk, graph, label: column.label, cells,
            })
            setAllGraphs(current => ({ ...current, [graph]: { ...current[graph],
                scores: { ...current[graph].scores, ...scores } } }))
            setDone(cells.length)
        } catch {
            setFailed(true)
        } finally { setBusy(false) }
    }

    return <>
        <div className="csv-preview">
            <table>
                <thead><tr><th>Ученик</th><th>Результат</th><th>Сейчас</th><th>Предложение</th><th>Записать</th></tr></thead>
                <tbody>{rows.map(({ index, name, status, raw, before, reason, same, selected, value, candidates, conflict }) =>
                    <tr key={index}>
                        <td>{name || 'Без имени'}{conflict && <small>{candidates.map(({ fields, pk }) =>
                            [fields.lastname, fields.firstname, fields.patronymic, '№' + pk].filter(Boolean).join(' ')).join(', ')}</small>}</td>
                        <td>{raw || '—'} · {status || '—'}</td>
                        <td>{before || '—'}</td>
                        <td>{reason || <select aria-label={'Предложение ' + name} value={value}
                            onChange={e => setEdits({ ...edits, [index]: { value: e.target.value, selected: !before && selected } })}>
                            {['2', '3', '4', '5'].map(grade => <option key={grade}>{grade}</option>)}
                        </select>}</td>
                        <td>{!reason && (same ? 'Уже стоит' : <label>
                            <input type="checkbox" aria-label={(before ? 'Заменить ' : 'Записать ') + name}
                                checked={selected} onChange={e => setEdits({ ...edits, [index]: { value, selected: e.target.checked } })} />
                            {before ? 'Заменить ' + before + ' на ' + value : 'Включить'}
                        </label>)}</td>
                    </tr>)}</tbody>
            </table>
        </div>
        {failed && <p role="alert">Обновите страницу и проверьте исходные оценки.</p>}
        <footer>
            <span>{lesson.fields.date.toLocaleDateString('ru-RU', { timeZone: 'UTC' })} · {column.label}</span>
            <button className="csv-save" disabled={!cells.length || failed} onClick={save}>
                Подтвердить импорт ({cells.length})
            </button>
        </footer>
    </>
}
