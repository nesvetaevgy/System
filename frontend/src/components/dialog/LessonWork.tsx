import { useMemo, useState } from 'react'
import { Lesson, LessonPenalty, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost } from '../../utils'
import { fullName } from './lessonYokes'
import { Memo } from './Memo'
import { memoDraft, defaultTemplate } from './memoDraft'

interface Row { student_pk: number, note: string }
const blank: Row = { student_pk: 0, note: '' }

export function LessonWork({ lesson, students }: {
    lesson: Lesson
    students: Student[]
}) {
    const { allSubjects, allClasses, setAllLessons } = useJournal()
    const [rows, setRows] = useState<Row[]>([])
    const [checked, setChecked] = useState<number[]>([])
    const [draft, setDraft] = useState<ReturnType<typeof memoDraft>>()
    const [loading, setLoading] = useState(false)
    const roster = useMemo(() => new Map(students.map(student => [student.pk, student])), [students])
    const options = useMemo(() => {
        const counts = new Map<string, number>()
        for (const student of students) {
            const name = fullName(student)
            counts.set(name, (counts.get(name) ?? 0) + 1)
        }
        return students.map(student => {
            const name = fullName(student)
            const extra = counts.get(name) === 1 ? '' : ' ' + (student.fields.patronymic || '№' + student.pk)
            return <option key={student.pk} value={student.pk}>{name + extra}</option>
        })
    }, [students])
    const entries = (lesson.fields.penalties ?? []).filter(entry => roster.has(entry.student_id))
    const selection = [
        ...entries.filter(entry => !entry.cancelled && checked.includes(entry.pk))
            .map(entry => ({ student_pk: entry.student_id, note: entry.note })),
        ...rows,
    ]
    const selected = students.filter(student => selection.some(row => row.student_pk === student.pk))

    function update(change: (items: LessonPenalty[]) => LessonPenalty[]) {
        setAllLessons(current => current.map(item => item.pk !== lesson.pk ? item :
            { ...item, fields: { ...item.fields, penalties: change(item.fields.penalties ?? []) } }))
    }

    async function confirm() {
        if (loading || !rows.length) return
        setLoading(true)
        try {
            const saved = await fetchPost<LessonPenalty[]>('change_penalty',
                { lesson_pk: lesson.pk, action: 'add_batch', rows })
            update(items => [...items, ...saved])
            setChecked(previous => [...previous, ...saved.map(entry => entry.pk)])
            setRows([])
        } catch {
            // fetchPost reports the error. Keep the unsubmitted rows for correction.
        } finally { setLoading(false) }
    }

    async function edit(entry: LessonPenalty, field: 'note' | 'cancelled', value: string | boolean) {
        if (entry[field] === value) return
        const action = field === 'note' ? 'note' : value ? 'cancel' : 'restore'
        update(items => items.map(item => item.pk === entry.pk ? { ...item, [field]: value } : item))
        try {
            await fetchPost('change_penalty', { lesson_pk: lesson.pk, student_pk: entry.student_id,
                action, entry_pk: entry.pk, value })
        } catch {
            update(items => items.map(item => item.pk === entry.pk && item[field] === value
                ? { ...item, [field]: entry[field] } : item))
        }
    }

    function preview() {
        const group = allClasses.find(item => item.pk === lesson.fields.class_pk)?.fields.title ?? ''
        const subject = allSubjects.find(item => item.pk === lesson.fields.subject_pk)?.fields.title ?? ''
        const notes = selection.flatMap(row => {
            const pupil = roster.get(row.student_pk)
            return pupil && row.note.trim() ? [(selected.length > 1 ? fullName(pupil) + ' — ' : '') + row.note.trim()] : []
        })
        setDraft(memoDraft(defaultTemplate, selected, group, subject, lesson.fields.date, notes))
    }

    return <section className="lesson-work" aria-label="Плохая работа на уроке">
        <div className="work-heading">Плохая работа на уроке</div>
        {[...rows, blank].map((row, index) => <div key={index} className="work-select">
            <select aria-label={'Ученик №' + (index + 1)} value={row.student_pk} disabled={loading}
                onChange={event => {
                    const id = Number(event.target.value)
                    const next = rows.slice()
                    if (id) next[index] = { student_pk: id, note: row.note }
                    else next.splice(index, 1)
                    setRows(next)
                }}>
                <option value={0}>{row.student_pk ? 'Убрать строку' : 'Выберите ученика'}</option>
                {options}
            </select>
            {(index === 0 || !!row.student_pk) && <textarea className="input-text" rows={1}
                aria-label={'Причина №' + (index + 1)} placeholder="Причина" maxLength={2000}
                disabled={!row.student_pk || loading} value={row.note}
                onChange={event => setRows(rows.map((item, i) => i === index
                    ? { ...item, note: event.target.value } : item))} />}
            {!!row.student_pk && <button className="button" type="button" aria-label={'Убрать строку №' + (index + 1)}
                disabled={loading} onClick={() => setRows(rows.filter((_, i) => i !== index))}>×</button>}
        </div>)}
        {!!entries.length && <div className="work-history">
                {entries.map((entry, index) => <div key={entry.pk} className="work-entry" data-cancelled={entry.cancelled}>
                    <label>
                        <input type="checkbox" title="Включить в докладную"
                            aria-label={'Включить в докладную: ' + fullName(roster.get(entry.student_id)!)} disabled={entry.cancelled || loading}
                            checked={!entry.cancelled && checked.includes(entry.pk)}
                            onChange={event => setChecked(event.target.checked
                                ? [...checked, entry.pk] : checked.filter(pk => pk !== entry.pk))} />
                        <span title={fullName(roster.get(entry.student_id)!)}>{fullName(roster.get(entry.student_id)!)}</span>
                    </label>
                    <textarea key={entry.note} rows={1} className="input-text" maxLength={2000}
                        aria-label={'Примечание №' + (index + 1)} placeholder="Причина"
                        defaultValue={entry.note} disabled={entry.cancelled || loading}
                        onBlur={event => edit(entry, 'note', event.currentTarget.value)} />
                    <button type="button" className="button" disabled={loading}
                        aria-label={entry.cancelled ? 'Вернуть начисление' : 'Отменить начисление'}
                        title={entry.cancelled ? 'Вернуть начисление' : 'Отменить начисление'}
                        onClick={() => edit(entry, 'cancelled', !entry.cancelled)}>
                        {entry.cancelled ? '↷' : '↶'}
                    </button>
                </div>)}
        </div>}
        <div className="work-memo">
            {!!rows.length && <button type="button" className="button selected" disabled={loading}
                title="По −1 за каждую выбранную строку" onClick={confirm}>Подтвердить −1</button>}
            <button type="button" className="button" disabled={loading || !selected.length}
                onClick={preview}>Написать докладную</button>
        </div>
        {draft && <Memo initial={draft} close={() => setDraft(undefined)} />}
    </section>
}
