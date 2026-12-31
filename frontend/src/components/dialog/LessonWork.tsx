import { frozen } from '../../freeze'
import { useLayoutEffect, useMemo, useRef, useState } from 'react'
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
    const section = useRef<HTMLElement>(null)
    const focusRow = useRef<number | null>(null)
    useLayoutEffect(() => {
        if (loading || focusRow.current === null) return
        if (document.activeElement === document.body) {
            section.current?.querySelectorAll('select')[focusRow.current]?.focus({ preventScroll: true })
        }
        focusRow.current = null
    }, [loading, lesson.fields.penalties])
    const roster = useMemo(() => new Map(students.map(student => [student.pk, student])), [students])
    const blocked = new Set(students.filter(row => frozen(row.fields, lesson.fields.class_pk, lesson.fields.date))
        .map(row => row.pk))
    const entries = (lesson.fields.penalties ?? []).filter(e => !e.cancelled && roster.has(e.student_id))

    const selected = entries.filter(entry => entry.in_memo)

    async function change(action: string, student_pk: number, entry_pk?: number, value?: number | string | boolean) {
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
            const pupils = Array.from(new Set(selected.map(e => e.student_id)), id => roster.get(id)!)
            const reasons = pupils.map(pupil => selected.filter(e => e.student_id === pupil.pk)
                .map(e => (notes[e.pk] ?? e.note).trim()).filter(Boolean).join('\n'))
            setDraft(memoDraft({ ...defaultTemplate, ...profile }, pupils,
                group, subject, lesson.fields.date, reasons))
        } catch {
            setError('Не удалось загрузить реквизиты докладной.')
        } finally { setLoading(false) }
    }

    return <WorkPanel {...{ students, entries, blocked, loading, change, notes, setNotes, section, focusRow }}>
        {error && <p role="alert">{error}</p>}
        <div className="work-memo">
            <button type="button" className="button" disabled={loading || !selected.length}
                onClick={preview}>Написать докладную</button>
        </div>
        {draft && <Memo lessonPk={lesson.pk} initial={draft} close={() => setDraft(undefined)} />}
    </WorkPanel>
}

export function WorkPanel({ students, entries, blocked, loading, change, notes, setNotes, section, focusRow, children, branch }: {
    students: Student[]
    entries: LessonPenalty[]
    blocked: Set<number>
    loading?: boolean
    change: (action: string, id: number, pk?: number, value?: number | string | boolean) => void
    notes: Record<number, string>
    setNotes: (notes: Record<number, string>) => void
    section?: React.Ref<HTMLElement>
    focusRow?: { current: number | null }
    children?: React.ReactNode
    branch?: { stages: Record<number, number>, action: (entry: LessonPenalty) => React.ReactNode }
}) {
    const chosen = new Set(entries.map(e => e.student_id))
    return <section className="lesson-work" ref={section} aria-label="Замечания">
        <div className="work-heading">Замечания</div>
        {[...entries, ...((!branch || !entries.length) && students.some(row => !blocked.has(row.pk) && !chosen.has(row.pk)) ? [undefined] : [])].map((entry, index) =>
            <div key={entry?.pk ?? 'new'} className="work-select">
                <select aria-label={'Ученик №' + (index + 1)} value={entry?.student_id ?? 0} disabled={loading || (!!entry && (blocked.has(entry.student_id) || !!branch))}
                    onChange={event => {
                        if (focusRow) focusRow.current = index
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
                    {(!branch || branch.stages[entry.student_id] === 1) && <textarea rows={1} className="input-text" maxLength={2000}
                        aria-label={'Причина №' + (index + 1)} placeholder="Причина"
                        value={notes[entry.pk] ?? entry.note} disabled={loading || (!!entry && blocked.has(entry.student_id))}
                        onChange={event => setNotes({ ...notes, [entry.pk]: event.target.value })}
                        onBlur={event => {
                            const value = event.currentTarget.value
                            if (value !== entry.note) change('note', entry.student_id, entry.pk, value)
                        }} />}
                    {!branch && <button type="button" className="button" disabled={loading || (!!entry && blocked.has(entry.student_id))}
                        aria-label={'Удалить строку №' + (index + 1)}
                        onClick={() => change('cancel', entry.student_id, entry.pk)}>×</button>}
                    {(!branch || branch.stages[entry.student_id] === 2) && <label className="memo-choice">
                        <input type="checkbox" checked={!!entry.in_memo}
                            disabled={loading || blocked.has(entry.student_id)}
                            onChange={event => change('memo', entry.student_id, entry.pk, event.target.checked)} />
                        Включить в докладную
                    </label>}
                    {branch?.action(entry)}
                </>}
            </div>)}
        {children}
    </section>
}
