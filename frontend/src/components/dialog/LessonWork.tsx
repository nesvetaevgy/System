import { frozen } from '../../freeze'
import { useMemo, useState } from 'react'
import { Lesson, LessonPenalty, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchGet, fetchPost, finishEdits } from '../../utils'
import { fullName } from './lessonYokes'
import { Memo } from './Memo'
import { memoDraft, defaultTemplate, Template } from './memoDraft'

export function LessonWork({ lesson, students }: {
    lesson: Lesson
    students: Student[]
}) {
    const { allSubjects, allClasses, setAllLessons } = useJournal()
    const [notes, setNotes] = useState<Record<number, string>>({})
    const [error, setError] = useState('')
    const [draft, setDraft] = useState<ReturnType<typeof memoDraft>>()
    const [loading, setLoading] = useState(false)
    const roster = useMemo(() => new Map(students.map(student => [student.pk, student])), [students])
    const blocked = new Set(students.filter(row => frozen(row.fields, lesson.fields.class_pk, lesson.fields.date))
        .map(row => row.pk))
    const entries = (lesson.fields.penalties ?? []).filter(e => !e.cancelled && roster.has(e.student_id))
    const chosen = new Set(entries.map(e => e.student_id))

    async function change(action: string, student_pk: number, entry_pk?: number, value?: number | string) {
        if (action !== 'note') setLoading(true)
        setError('')
        try {
            const saved = await fetchPost<LessonPenalty>('change_penalty',
                { lesson_pk: lesson.pk, action, student_pk, entry_pk, value })
            setAllLessons(current => current.map(item => {
                if (item.pk !== lesson.pk) return item
                const old = item.fields.penalties ?? []
                const penalties = old.some(e => e.pk === saved.pk)
                    ? old.map(e => e.pk === saved.pk ? saved : e) : [...old, saved]
                return { ...item, fields: { ...item.fields, penalties } }
            }))
        } catch {
            setError('Не удалось сохранить изменение. Повторите попытку.')
        } finally {
            if (action !== 'note') setLoading(false)
        }
    }

    async function preview() {
        setLoading(true)
        setError('')
        try {
            await finishEdits()
            const profile = await fetchGet<Template>('memo_profile')
            if (!profile.teacher || !profile.school || !profile.director || !profile.signature) throw Error()
            const group = allClasses.find(item => item.pk === lesson.fields.class_pk)?.fields.title ?? ''
            const subject = allSubjects.find(item => item.pk === lesson.fields.subject_pk)?.fields.title ?? ''
            const reasons = entries.flatMap(e => {
                const reason = (notes[e.pk] ?? e.note).trim()
                return reason ? [fullName(roster.get(e.student_id)!) + ' — ' + reason] : []
            })
            setDraft(memoDraft({ ...defaultTemplate, ...profile }, Array.from(chosen, id => roster.get(id)!),
                group, subject, lesson.fields.date, reasons))
        } catch {
            setError('Не удалось загрузить реквизиты докладной.')
        } finally { setLoading(false) }
    }

    return <section className="lesson-work" aria-label="Плохая работа на уроке">
        <div className="work-heading">Плохая работа на уроке</div>
        {[...entries, ...(students.some(row => !blocked.has(row.pk) && !chosen.has(row.pk)) ? [undefined] : [])].map((entry, index) =>
            <div key={entry?.pk ?? 'new'} className="work-select">
                <select aria-label={'Ученик №' + (index + 1)} value={entry?.student_id ?? 0} disabled={loading || (!!entry && blocked.has(entry.student_id))}
                    onChange={event => {
                        const id = Number(event.target.value)
                        if (entry) change('replace', entry.student_id, entry.pk, id)
                        else change('select', id)
                    }}>
                    <option disabled value={0}>Выберите ученика</option>
                    {students.map(student => <option key={student.pk} value={student.pk}
                        disabled={blocked.has(student.pk) || (chosen.has(student.pk) && student.pk !== entry?.student_id)}>
                        {fullName(student)}{students.some(other => other.pk !== student.pk &&
                            fullName(other) === fullName(student)) ? ' №' + student.pk : ''}
                    </option>)}
                </select>
                {entry && <>
                    <textarea rows={1} className="input-text" maxLength={2000}
                        aria-label={'Причина №' + (index + 1)} placeholder="Причина"
                        value={notes[entry.pk] ?? entry.note} disabled={loading || (!!entry && blocked.has(entry.student_id))}
                        onChange={event => setNotes({ ...notes, [entry.pk]: event.target.value })}
                        onBlur={event => {
                            const value = event.currentTarget.value
                            if (value !== entry.note) change('note', entry.student_id, entry.pk, value)
                        }} />
                    <button type="button" className="button" disabled={loading || (!!entry && blocked.has(entry.student_id))}
                        aria-label={'Удалить строку №' + (index + 1)}
                        onClick={() => change('cancel', entry.student_id, entry.pk)}>×</button>
                </>}
            </div>)}
        {error && <p role="alert">{error}</p>}
        <div className="work-memo">
            <button type="button" className="button" disabled={loading || !entries.length}
                onClick={preview}>Написать докладную</button>
        </div>
        {draft && <Memo initial={draft} close={() => setDraft(undefined)} />}
    </section>
}
