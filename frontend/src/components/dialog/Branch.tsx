import { createContext, useContext, useState } from 'react'
import { Lesson, LessonEvent, LessonPenalty, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost, formatDate } from '../../utils'
import { isCancelledLesson } from '../../participation'
import { schoolYear, selectYearLessons } from '../../journalSelectors'
import { frozen } from '../../freeze'
import { fullName } from './lessonYokes'
import { WorkPanel } from './LessonWork'

const labels: Record<string, string> = {
    cancel: 'Уважительная отмена', missed: 'Неуважительная отмена',
    taken: 'Отмена · классный руководитель', interrupt: 'Прервано', left: 'Уход с классным руководителем',
    warn: 'Устное предупреждение', remark: 'Замечание', memo: 'Докладная', director: 'Передача директору',
}

export function reminders(lessons: Lesson[], lesson: Lesson) {
    const { subject_pk, class_pk, date } = lesson.fields
    const year = selectYearLessons(lessons, subject_pk, class_pk, schoolYear(date))
    const result = []
    if (!isCancelledLesson(lesson)) {
        for (let i = year.findIndex(row => row.pk === lesson.pk) - 1; i >= 0; i--) {
            const row = year[i]
            if (!isCancelledLesson(row)) break
            if (row.fields.events?.some(e => ['taken', 'missed'].includes(e.kind))) result.push(row)
        }
    }
    return result
}

export const OpenLesson = createContext<(lesson: Lesson) => void>(() => {})

export function MakeUp({ lesson }: { lesson: Lesson }) {
    const { allLessons } = useJournal()
    const open = useContext(OpenLesson)
    return <>{reminders(allLessons, lesson).map(row => <div className="orbit-hint" key={row.pk}>
        Восполнить материал и выставить дополнительные оценки по фактической работе.
        <button className="button" onClick={() => open(row)}>
            Сорванное занятие · {formatDate(row.fields.date)} · №{row.pk}
        </button>
    </div>)}</>
}

export function Branch({ lesson, students, step, complete, task }: {
    lesson: Lesson, students: Student[], step: string, complete?: () => void, task?: string
}) {
    const { allGraphs, setAllLessons } = useJournal()
    const { fields } = lesson
    const events = fields.events ?? []
    const [fork, choose] = useState('')
    const [id, select] = useState(0)
    const [notes, edit] = useState<Record<number, string>>({})
    const [reason, explain] = useState('')
    const [adult, acknowledge] = useState(false)
    const [busy, saving] = useState(false)
    const [error, fail] = useState(false)
    const active = students.filter(s => !frozen(s.fields, fields.class_pk, fields.date) &&
        !events.some(e => e.student_id === s.pk && ['director', 'left'].includes(e.kind)))
    const history = events.filter(e => e.student_id === id)
    const stage = history.length
    const existing = fields.penalties?.find(e => !e.cancelled && e.student_id === id)
    const started = fields.puncts.some(p => p.checked) || events.some(e => e.kind === 'task') ||
        fields.graphs_pk.some(pk => Object.values(allGraphs[pk].scores).some(c => /^[1-5]$/.test(c.score)))
    const stopped = isCancelledLesson(lesson) || events.some(e => ['interrupt', 'cancel', 'missed', 'taken'].includes(e.kind))
    function reset() {
        choose('')
        select(0)
        explain('')
        edit({})
        acknowledge(false)
        fail(false)
    }
    async function save(kind: string, note = '') {
        saving(true)
        try {
            const { event, penalty, ...patch } = await fetchPost<{
                event: LessonEvent, penalty?: LessonPenalty, theme_fact?: string, description?: string
            }>('lesson_event', { lesson_pk: lesson.pk, version: events.length, kind, step, note, student_id: id || null, adult })
            setAllLessons(rows => rows.map(row => {
                if (row.pk !== lesson.pk) return row
                const penalties = row.fields.penalties ?? []
                return { ...row, fields: { ...row.fields, ...patch, events: [...events, event],
                    penalties: penalty && !penalties.some(p => p.pk === penalty.pk) ? [...penalties, penalty] : penalties } }
            }))
            reset()
        } catch { fail(true) } finally { saving(false) }
    }
    const reasonText = (existing?.note ?? notes[id] ?? '').trim()
    const taken = 'Классный руководитель забрал класс по уважительной причине'
    return <div className="branch">
        {events.filter(e => e.kind !== 'task').map((e, i) => {
            const pupil = students.find(s => s.pk === e.student_id)
            const penalty = fields.penalties?.find(p => p.pk === e.penalty_id && !p.cancelled && p.student_id === e.student_id)
            return <div className="orbit-hint" key={i}>✓ {e.step} · {labels[e.kind]}
                {pupil && ' · ' + fullName(pupil)}
                {e.kind === 'remark' ? (penalty ? ' · −1 Р/У · ' + penalty.note : ' · снято') : e.note && ' · ' + e.note}
            </div>
        })}
        {stopped ? <div className="orbit-hint">Ход занятия остановлен</div> :
        <fieldset className="branch-question" disabled={busy}>
            {!fork && <>
                <strong>Как продолжим занятие?</strong>
                {task ? <button onClick={() => save('task', task)}>Задание выполнено</button> :
                    complete ? <button onClick={complete}>Выполнено · {step}</button> : <span>Все пункты пройдены</span>}
                <div className="branch-forks">
                    {!started && <>
                        <button onClick={() => choose('missed')}>Отмена по неуважительной причине</button>
                        <button onClick={() => choose('cancel')}>Отмена по уважительной причине</button>
                    </>}
                    <button onClick={() => choose('teacher')}>Забирает классный руководитель</button>
                    <button disabled={!active.length} onClick={() => choose('discipline')}>Нарушение дисциплины</button>
                </div>
            </>}
            {['cancel', 'missed'].includes(fork) && <>
                <strong>{labels[fork]} · {formatDate(fields.date)}</strong>
                <input aria-label="Причина отмены" placeholder="Причина отмены" maxLength={110}
                    value={reason} onChange={e => explain(e.target.value)} />
                {fork === 'missed' && <span>Следующее занятие получит напоминание о восполнении.</span>}
                <button disabled={!reason.trim()} onClick={() => save(fork, reason)}>Подтвердить отмену</button>
            </>}
            {fork === 'teacher' && <>
                <strong>Кто уходит по уважительной причине?</strong>
                <select aria-label="Кто уходит" value={id} onChange={e => select(Number(e.target.value))}>
                    <option value={0}>Весь оставшийся класс</option>
                    {active.length > 1 && active.map(p => <option key={p.pk} value={p.pk}>{fullName(p)} №{p.pk}</option>)}
                </select>
                <button onClick={() => save(id ? 'left' : started ? 'interrupt' : 'taken', id ? '' : taken)}>
                    {id ? 'Подтвердить уход ученика' : started ? 'Прервать занятие' : 'Отменить и напомнить о восполнении'}
                </button>
            </>}
            {fork === 'discipline' && <>
                <strong>Кому требуется следующая мера?</strong>
                <WorkPanel students={active} entries={id ? [existing ?? { pk: id, student_id: id, note: '', cancelled: false }] : []}
                    blocked={new Set()} notes={notes} setNotes={edit}
                    change={(type, student) => { if (type === 'select') { select(student); acknowledge(false) } }}
                    branch={{ stages: { [id]: stage === 1 && !existing ? 1 : 0 }, action: () => <>
                        {stage === 0 && <button onClick={() => save('warn')}>Подтвердить устное предупреждение</button>}
                        {stage === 1 && <>
                            {existing && <span>Уже учтено в «Замечаниях». {existing.note || 'Заполните причину в окне замечаний.'}</span>}
                            <button disabled={!reasonText} onClick={() => save('remark', reasonText)}>
                                {existing ? 'Подтвердить имеющееся замечание' : 'Подтвердить замечание · −1 Р/У'}</button>
                        </>}
                        {stage === 2 && <>
                            <span>В «Замечаниях» отметьте «Включить в докладную» и сформируйте документ.</span>
                            <button disabled={!existing?.in_memo} onClick={() => save('memo')}>Подтверждаю составление докладной</button>
                        </>}
                        {stage === 3 && <>
                            <label className="memo-choice"><input type="checkbox" checked={adult} onChange={e => acknowledge(e.target.checked)} />
                                Школьные правила соблюдены, ученик передан ответственному взрослому для сопровождения к директору</label>
                            <button disabled={!adult} onClick={() => save('director')}>Подтвердить передачу</button>
                        </>}
                    </> }} />
            </>}
            {fork && <button onClick={reset}>Вернуться к узлу</button>}
            {error && <span role="alert">Не сохранено. Проверьте отмену, оценки и замечания. Обновите журнал перед повтором.</span>}
        </fieldset>}
    </div>
}
