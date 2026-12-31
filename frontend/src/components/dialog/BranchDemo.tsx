import { useLayoutEffect, useRef, useState } from 'react'
import { LessonPenalty } from '../../types'
import { WorkPanel } from './LessonWork'

const pupils = ['Астра', 'Вега', 'Лира'].map((firstname, pk) => ({
    pk: pk + 1, fields: { firstname, lastname: 'Демо', class_pk: 1, subjects_pk: [1] },
}))
const route = ['Начало', 'Практика', 'Проверка', 'Итоги']
const forks = ['Уважительная причина', 'Неуважительная причина', 'Классный руководитель', 'Дисциплина']
const schedule = [
    { date: '12.10', group: 1, subject: 1, cancelled: true },
    { date: '13.10', group: 2, subject: 1 },
    { date: '14.10', group: 1, subject: 2 },
    { date: '15.10', group: 1, subject: 1 },
]
const next = schedule.find(slot => !slot.cancelled && slot.group === 1 && slot.subject === 1)
const sanctions = ['Устное предупреждение', 'Замечание · −1 Р/У', 'Докладная', 'Передача директору']

type MapProps = { point: (index: number) => number }

export function BranchDemo({ point }: MapProps) {
    const [round, reset] = useState(0)
    return <div className="branch-demo">
        <div className="branch-info">Демо карты · 6Д · Математика · 10.10<br />
            На карте данные вымышленные. Боковые окна работают с журналом.</div>
        <Scenario key={round} point={point} reset={() => reset(round + 1)} />
    </div>
}

function Scenario({ point, reset }: MapProps & { reset: () => void }) {
    const current = useRef<HTMLDivElement>(null)
    const [step, move] = useState(0)
    const [fork, choose] = useState(-1)
    const [reason, explain] = useState('')
    const [events, log] = useState<string[]>([])
    const [end, finish] = useState('')
    const [away, leave] = useState<number[]>([])
    const [entries, update] = useState<LessonPenalty[]>([])
    const [notes, edit] = useState<Record<number, string>>({})
    const [stages, advance] = useState<Record<number, number>>({})
    const [adult, acknowledge] = useState<Record<number, boolean>>({})
    const active = pupils.filter(p => !away.includes(p.pk))
    useLayoutEffect(() => {
        if (events.length || fork >= 0) current.current?.scrollIntoView({ block: 'nearest' })
    }, [events, fork, entries.length])
    function record(text?: string) {
        log([...events, text ? route[step] + ' · ' + text : route[step]])
        choose(-1)
        explain('')
    }
    function cancel(text: string, reminder: boolean) {
        record('Отмена · ' + text)
        finish(reminder && next
            ? '12.10 отменено. Уведомление на ' + next.date + ' · 6Д, математика. Восполнить материал сорванного занятия и выставить дополнительные оценки по фактической работе.'
            : 'Отменено')
    }
    function action(entry: LessonPenalty) {
        const id = entry.student_id
        const stage = stages[id]
        const note = notes[id]?.trim()
        if (stage === 4 || away.includes(id)) return <span>Ученик покинул занятие</span>
        return <>
            {stage >= 2 && <span>−1 Р/У · {note}</span>}
            {stage === 3 && <label className="memo-choice"><input type="checkbox" checked={!!adult[id]}
                onChange={e => acknowledge({ ...adult, [id]: e.target.checked })} />
                Школьные правила соблюдены, ученик передан ответственному взрослому для сопровождения к директору</label>}
            <button disabled={(stage === 1 && !note) || (stage === 2 && !entry.in_memo) || (stage === 3 && !adult[id])}
                onClick={() => {
                    advance({ ...stages, [id]: stage + 1 })
                    if (stage === 3) leave([...away, id])
                    record(pupils[id - 1].fields.firstname + ' · ' + sanctions[stage] +
                        (stage === 1 || stage === 2 ? ' · ' + note : ''))
                }}>Подтвердить · {sanctions[stage]}</button>
        </>
    }
    const questions = ['Как начнём занятие?', 'Работа выполнена?', 'Проверка завершена?', 'Подвести итоги?']
    const answers = ['Продолжить занятие', 'Проверить работу и поставить 5 (демо)', 'К итогам', 'Завершить занятие']
    const prompts = ['Почему отменяем занятие?', 'Почему отменяем занятие?', 'Кто уходит?', 'Кому требуется предупреждение или следующая мера?']
    return <>
        {events.map((event, i) => <div key={i} className="orbit-stop">
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                <path d={`M${point(i)} 0 C${point(i)} 60 ${point(i + 1)} 32 ${point(i + 1)} 100`}
                    stroke="teal" fill="none" strokeWidth="2" strokeDasharray="4 5" vectorEffect="non-scaling-stroke" />
            </svg>
            <div className="orbit-node" style={{ left: point(i) + '%' }}>
                <b>✓</b><span>{event}</span>
            </div>
        </div>)}
        <div className="orbit-stop" ref={current}>
            <div className="orbit-node" aria-current="step" style={{ left: point(events.length) + '%' }}>
                <b>{end ? '⚑' : '?'}</b><span>{route[step]}</span>
            </div>
            <div className="branch-question" aria-live="polite">
            {end || (!active.length ? 'В классе никого не осталось' : <>
            <strong>{fork < 0 ? questions[step] : prompts[fork]}</strong>
            {fork < 0 && <>
                <button onClick={() => {
                    record(step === 1 ? 'Оценка · ' + active[0].fields.firstname + ' — 5' : undefined)
                    if (step === route.length - 1) finish('Занятие завершено')
                    else move(step + 1)
                }}>{answers[step]}</button>
                <div className="branch-forks">
                    {forks.map((title, i) => (step === 0 || i >= 2) &&
                        <button key={title} onClick={() => choose(i)}>{i < 2 ? 'Отмена · ' : ''}{title}</button>)}
                </div>
            </>}
            {(fork === 0 || fork === 1) && <>
                <input placeholder="Причина отмены" aria-label="Причина отмены" value={reason} onChange={e => explain(e.target.value)} />
                <button disabled={!reason.trim()} onClick={() => cancel(reason.trim(), fork === 1)}>Показать отмену</button>
            </>}
            {fork === 2 && <>
                <div>Уважительная причина · без взысканий</div>
                {active.length > 1 && active.map(p => <button key={p.pk} onClick={() => {
                    leave([...away, p.pk])
                    record('Уходит с классным руководителем · ' + p.fields.firstname)
                }}>Уходит только {p.fields.firstname}</button>)}
                <button onClick={() => {
                    if (!step) return cancel('Классный руководитель забрал класс по уважительной причине', true)
                    record('Классный руководитель забрал класс по уважительной причине')
                    finish('Прервано · выполненная часть сохранена')
                }}>{step ? 'Все уходят · прервать' : 'Все уходят · урок сорван'}</button>
            </>}
            {fork === 3 && <WorkPanel students={pupils} entries={entries} blocked={new Set(away)}
                notes={notes} setNotes={edit} demo={{ stages, action }}
                change={(type, id, pk, value) => {
                    if (type === 'select') {
                        advance({ ...stages, [id]: 0 })
                        update([...entries, { student_id: id, pk: id, cancelled: false, note: '' }])
                    }
                    if (type === 'memo') update(entries.map(row => row.pk === pk ? { ...row, in_memo: !!value } : row))
                }} />}
            {fork >= 0 && <button onClick={() => choose(-1)}>Вернуться к узлу</button>}
            </>)}
            <button className="branch-reset" onClick={reset}>Начать демо заново</button>
            </div>
        </div>
    </>
}
