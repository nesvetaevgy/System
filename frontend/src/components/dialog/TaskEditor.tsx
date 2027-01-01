import { ReactElement, useState } from 'react'
import { Lesson, Student, Task } from '../../types'
import { frozen } from '../../freeze'
import { useJournal } from '../../useJournal'
import { fetchPost } from '../../utils'
import { fullName, pointLabels } from './lessonYokes'
import { useConfirmation } from './Window98'

export function TaskEditor({ lesson, students, learn, route }: {
    lesson: Lesson
    students: Student[]
    learn: boolean
    route?: (cards: ReactElement[], add: ReactElement) => ReactElement
}) {
    const { setAllLessons, allFiles } = useJournal()
    const { tasks } = lesson.fields
    const active = students.filter(row => !frozen(row.fields, lesson.fields.class_pk, lesson.fields.date))
    const labelFor = (row: Student) => students.some(other => other.pk !== row.pk && fullName(other) === fullName(row))
        ? fullName(row) + ' №' + row.pk : fullName(row)
    const { ask, confirmation } = useConfirmation()

    function save(next: Task[]) {
        function replace(from: Task[], to: Task[]) {
            setAllLessons(current => current.map(item =>
                item.pk === lesson.pk && item.fields.tasks === from
                    ? { ...item, fields: { ...item.fields, tasks: to } }
                    : item))
        }
        replace(tasks, next)
        fetchPost('update_lesson_tasks', { lesson_pk: lesson.pk, value: next })
            .catch(() => replace(next, tasks))
    }

    const [student, choose] = useState(0)
    const [showExtra, show] = useState(false)
    const extra = tasks.find(t => t.optional)
    const required = tasks.filter(t => !t.optional)
    const selected = active.find(row => row.pk === student)
    const [target, selectTask] = useState('')
    const remaining = required.filter(t => !t.independent?.includes(student))
    const next = remaining.find(t => t.uuid === target) ?? remaining[0]
    const file = extra?.fileId && lesson.fields.files_pk.includes(extra.fileId) ? allFiles[extra.fileId]?.file : undefined
    const available = extra && (extra.text.trim() || file)

    function add(optional = false) {
        save([...required, {
            ...(optional ? { optional } : {}),
            uuid: crypto.randomUUID(), text: '', answer: '', student_fullname: '',
            yokes: { 'Р/У': '', 'ОТВ': '' },
        }, ...(extra ? [extra] : [])])
    }

    function move(index: number, offset: number) {
        const next = [...tasks]
        const [item] = next.splice(index, 1)
        next.splice(index + offset, 0, item)
        save(next)
    }

    const cards = tasks.map((task, index) => {
        if (task.optional) return <div key={task.uuid} className="task-card">
            <strong>Дополнительное задание</strong>
            <textarea className="input-text" placeholder="Дополнительное задание" defaultValue={task.text}
                onBlur={e => { if (e.target.value !== task.text) change({ text: e.target.value }) }} />
            <label>Файл из материалов занятия
                <select value={file ? task.fileId : ''} onChange={e => change({ fileId: Number(e.target.value) || undefined })}>
                    <option value="">Без файла</option>
                    {lesson.fields.files_pk.map(id => <option key={id} value={id}>{allFiles[id]?.file}</option>)}
                </select>
            </label>
            <button className="button" onClick={async () => {
                if (await ask('Удалить дополнительное задание? Файл останется в материалах занятия.')) save(required)
            }}>Удалить дополнительное задание</button>
        </div>
        const names = (task.student_fullname || '').split(',').map(name => name.trim()).filter(Boolean)
        const recipient = (name: string) => students.find(row => task.recipient_ids?.[name]
            ? row.pk === task.recipient_ids[name] : fullName(row) === name)
        const locked = (name: string) => {
            const row = recipient(name)
            return row && !active.includes(row)
        }
        function change(patch: Partial<Task>) {
            save(tasks.map(item => item === task ? { ...task, ...patch } : item))
        }
        return <div key={task.uuid || index} className="task-card">
            <div className="task-tools">
                <span>Задание {index + 1}</span>
                <button type="button" aria-label="Переместить вверх" disabled={!index}
                    onClick={() => move(index, -1)}>↑</button>
                <button type="button" aria-label="Переместить вниз" disabled={index === required.length - 1}
                    onClick={() => move(index, 1)}>↓</button>
                <button type="button" disabled={names.some(locked)} aria-label="Удалить задание" onClick={async () => {
                    if (await ask('Удалить задание?')) save(tasks.filter(item => item !== task))
                }}>×</button>
            </div>
            {(['text', 'answer'] as const).map(field =>
                <textarea key={field} className="input-text" rows={1}
                    placeholder={field === 'text' ? 'Задание' : 'Возможный ответ'}
                    defaultValue={task[field] || ''} onBlur={event => {
                        const value = event.currentTarget.value
                        if (value !== (task[field] || '')) change({ [field]: value })
                    }} />)}
            <div className="task-points">
                {pointLabels.map(label =>
                    <label key={label}>{label}
                        <input type="text" disabled={names.some(locked)} placeholder="+1" aria-label={`Баллы за ${label}`}
                            defaultValue={task.yokes?.[label] || ''}
                            onBlur={event => {
                                const input = event.currentTarget
                                const previous = task.yokes?.[label] || ''
                                const raw = input.value.trim().replace('−', '-')
                                if (raw && !/^[+-]?\d{1,3}$/.test(raw)) {
                                    input.value = previous
                                    window.alert('Введите целое число баллов, например +1 или −2.')
                                    return
                                }
                                const value = Number(raw) > 0 ? '+' + Number(raw) : raw
                                input.value = value
                                if (value !== previous) change({ yokes: { ...task.yokes, [label]: value } })
                            }} />
                    </label>)}
                {learn && <select aria-label="Начислить баллы ученику" value="" onChange={event => {
                    const name = event.target.value
                    const row = active.find(item => labelFor(item) === name)
                    if (row) change({ student_fullname: [...names, name].join(', '),
                        recipient_ids: { ...task.recipient_ids, [name]: row.pk } })
                }}>
                    <option value="">Выбрать ученика</option>
                    {active.map(student => <option key={student.pk} disabled={names.includes(labelFor(student)) ||
                        names.some(name => recipient(name)?.pk === student.pk)}>
                        {labelFor(student)}
                    </option>)}
                </select>}
            </div>
            {learn && names.length > 0 && <div className="task-recipients">
                {names.map(name => <button key={name} type="button" disabled={locked(name)} onClick={() =>
                    change({ student_fullname: names.filter(item => item !== name).join(', '),
                        recipient_ids: Object.fromEntries(Object.entries(task.recipient_ids ?? {}).filter(([key]) => key !== name)) })}>
                    {recipient(name) ? labelFor(recipient(name)!) : name} ×
                </button>)}
            </div>}
        </div>
    })
    const addButton = <button className="button task-add" type="button" onClick={() => add()}>+ Добавить задание</button>
    if (route) {
        const individual = <div className="task-card">
            {addButton}
            {!!required.length && <label>Быстрое самостоятельное выполнение задания
                <select value={selected?.pk ?? 0} onChange={e => { choose(Number(e.target.value)); selectTask(''); show(false) }}>
                    <option value={0}>Выберите ученика</option>
                    {active.map(row => <option key={row.pk} value={row.pk}>{labelFor(row)}</option>)}
                </select>
            </label>}
            {selected && (next ? <>
                {remaining.length > 1 && <label>Обязательное задание
                    <select value={next.uuid} onChange={e => selectTask(e.target.value)}>
                        {remaining.map(t => <option key={t.uuid} value={t.uuid}>№{required.indexOf(t) + 1} · {t.text}</option>)}
                    </select>
                </label>}
                <span>{next === required[0] ? 'Задание' : 'Следующее обязательное задание'} №{required.indexOf(next) + 1} · {next.text}</span>
                <button className="button" onClick={() => {
                    selectTask('')
                    save(tasks.map(t => t === next ? { ...t, independent: [...(t.independent ?? []), student] } : t))
                }}>Подтвердить выполнение</button>
            </> : <>
                <span>Обязательные задания выполнены</span>
                {available && <button className="button" onClick={() => show(!showExtra)}>Дополнительное задание</button>}
                {available && showExtra && <div>{extra?.text} {file && <a href={'/mediafiles/' + file.split('/').map(encodeURIComponent).join('/')}
                    target="_blank" rel="noreferrer">{file}</a>}</div>}
                <button className="button" onClick={() => choose(0)}>Завершить</button>
            </>)}
        </div>
        return <>{confirmation}{route(cards, individual)}</>
    }
    return <section className="lesson-tasks" aria-label="Задания">
        {confirmation}
        {cards}
        {addButton}
        {!extra && <button className="button" onClick={() => add(true)}>+ Дополнительное задание</button>}
    </section>
}
