import { useState } from 'react'
import { LessonPenalty } from '../../types'
import { WorkPanel } from './LessonWork'
import { Window98 } from './Window98'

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

export function BranchDemo() {
    const [open, show] = useState(false)
    return <>
        <button className="button branch-open" onClick={() => show(true)}>⚑ Развилки · демо</button>
        {open && <Window98 title="Развилки · демо" cancel={() => show(false)}>
            <Scenario />
        </Window98>}
    </>
}

function Scenario() {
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
    function record(text: string) {
        log([...events, route[step] + ' · ' + text])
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
    return <div className="branch-demo report-scroll">
        <div>6Д · Математика · 10.10. Вымышленные данные. Без записи и отправки. Закрытие сбросит пример.</div>
        <div className="branch-route">
            {route.map((name, i) => <span key={name} aria-current={i === step ? 'step' : undefined}>
                {i <= step ? '●' : '○'} {name}</span>)}
        </div>
        {!end && <>
            <div className="branch-forks">
                {forks.map((title, i) => <button key={title} aria-pressed={i === fork}
                    disabled={(step > 0 && i < 2) || !active.length}
                    onClick={() => choose(i)}>{i < 2 ? 'Отмена · ' : ''}{title}</button>)}
            </div>
            {fork < 0 && <button onClick={() => {
                if (step === route.length - 1) return finish('Занятие завершено')
                if (step === 1) record('Оценка · ' + active[0].fields.firstname + ' — 5')
                move(step + 1)
            }} disabled={!active.length}>{['Продолжить занятие', 'Проверить работу и поставить 5 (демо)', 'К итогам', 'Завершить занятие'][step]}</button>}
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
        </>}
        <div className="orbit-caption">Предпросмотр журнала</div>
        <div aria-live="polite">
            {events.map((event, i) => <div key={i}>{event}</div>)}
            {end || (!active.length ? 'В классе никого не осталось' : 'Текущий узел · ' + route[step])}
        </div>
    </div>
}
