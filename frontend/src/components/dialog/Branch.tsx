import { createContext, useContext, useLayoutEffect, useRef, useState } from 'react'
import { Lesson, LessonEvent, LessonPenalty, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost, formatDate } from '../../utils'
import { isCancelledLesson } from '../../participation'
import { schoolYear, selectYearLessons } from '../../journalSelectors'
import { frozen } from '../../freeze'
import { fullName } from './lessonYokes'
import { revealOnMap } from './mapScroll'
import { stepTitle } from './lessonChecklist'
import { WorkPanel } from './LessonWork'

const labels: Record<string, string> = {
    cancel: 'Отмена по уважительной причине', missed: 'Отмена по неуважительной причине', new_remark: 'Замечание',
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
    const records = fields.events ?? []
    const events = records.filter(e => !e.kind.startsWith('undo_'))
    const [undo, ask] = useState<number>()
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
    const panel = useRef<HTMLDivElement>(null)
    const mounted = useRef(false)
    useLayoutEffect(() => {
        if (mounted.current) {
            const selector = undo !== undefined ? '[data-confirm]' : stopped ? '.orbit-hint:last-child' : '.branch-question'
            revealOnMap(panel.current?.querySelector(selector))
        }
        mounted.current = true
    }, [fork, id, undo, stopped])

    function reset() {
        ask(undefined)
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
            const { event, penalty, undone, cancelled, ...patch } = await fetchPost<{
                event?: LessonEvent, penalty?: LessonPenalty, undone?: number, cancelled?: number,
                theme_fact?: string, description?: string
            }>('lesson_event', { lesson_pk: lesson.pk, version: 2 * records.length - events.length,
                kind, step, note, student_id: id || null, adult, target: undo, confirmed: kind === 'undo' })
            setAllLessons(rows => rows.map(row => {
                if (row.pk !== lesson.pk) return row
                let penalties = row.fields.penalties ?? []
                if (penalty && !penalties.some(p => p.pk === penalty.pk)) penalties = [...penalties, penalty]
                if (cancelled) penalties = penalties.map(p => p.pk === cancelled ? { ...p, cancelled: true } : p)
                const updated = event ? [...records, event] : records.map(e =>
                    e.pk === undone ? { ...e, kind: 'undo_' + e.kind } : e)
                return { ...row, fields: { ...row.fields, ...patch, events: updated, penalties } }
            }))
            reset()
        } catch { fail(true) } finally { saving(false) }
    }
    const reasonText = (existing?.note ?? notes[id] ?? '').trim()
    return <div ref={panel} className="branch">
        {records.map(e => {
            const pupil = students.find(s => s.pk === e.student_id)
            const penalty = fields.penalties?.find(p => p.pk === e.penalty_id && !p.cancelled && p.student_id === e.student_id)
            const reverted = e.kind.startsWith('undo_')
            const kind = e.kind.replace(/^undo_/, '')
            const remark = kind === 'remark' || kind === 'new_remark'
            const dependent = e.student_id && events.some(other => other.student_id === e.student_id && other.pk > e.pk)
            const removeMinus = kind === 'new_remark' && penalty && !penalty.in_memo && penalty.note === e.note
            if (kind === 'task' || (reverted && !['director', 'memo'].includes(kind) && !(remark && penalty))) return null
            return <div className="orbit-hint" key={e.pk} data-confirm={undo === e.pk || undefined}>
                {reverted ? 'Запись отменена' : '✓'} · {stepTitle(e.step)} · {labels[kind]}
                {pupil && ' · ' + fullName(pupil)}
                {remark ? (penalty ? ' · −1 Р/У · ' + penalty.note : ' · снято') : e.note && ' · ' + e.note}
                {reverted ? <div>Документы и фактические действия сохранены</div> :
                    dependent ? <div>Сначала отмените последующее решение по этому ученику</div> :
                    undo === e.pk ? <>
                        <div>Отменить запись? Документы и действия вне журнала останутся в силе.
                            {remark && penalty && (removeMinus ? ' Связанный минус будет снят.' : ' Замечание и минус сохранятся.')}
                            {['missed', 'taken'].includes(kind) && ' Напоминание будет снято.'}</div>
                        <button disabled={busy} onClick={() => save('undo')}>Подтвердить отмену решения</button>
                        <button disabled={busy} onClick={reset}>Оставить</button>
                    </> : <button disabled={busy} onClick={() => { reset(); ask(e.pk) }}>Отменить решение</button>}
            </div>
        })}
        {error && <span role="alert">Не сохранено. Проверьте отмену, оценки и замечания. Обновите журнал перед повтором.</span>}
        {undo === undefined && (stopped ? <div className="orbit-hint">Ход занятия остановлен</div> :
        <fieldset className="branch-question" disabled={busy}>
            {!fork && <>
                <strong>Как продолжим занятие?</strong>
                {task || complete ? <button className="branch-done" onClick={task ? () => save('task', task) : complete}>
                    Выполнено
                </button> : <span>Все пункты пройдены</span>}
                <div className="branch-forks">
                    {!started && <>
                        <button onClick={() => choose('cancel')}>Отмена по уважительной причине</button>
                        <button onClick={() => choose('missed')}>Отмена по неуважительной причине</button>
                    </>}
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
        </fieldset>)}
    </div>
}
