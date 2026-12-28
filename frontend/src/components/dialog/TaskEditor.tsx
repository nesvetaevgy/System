import { Lesson, Student, Task } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost } from '../../utils'
import { fullName, pointLabels } from './lessonYokes'
import { useConfirmation } from './Window98'

export function TaskEditor({ lesson, students, learn }: {
    lesson: Lesson
    students: Student[]
    learn: boolean
}) {
    const { setAllLessons } = useJournal()
    const { tasks } = lesson.fields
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

    function add() {
        save([...tasks, {
            uuid: crypto.randomUUID(), text: '', answer: '', student_fullname: '',
            yokes: { 'Р/У': '', 'ОТВ': '' },
        }])
    }

    function move(index: number, offset: number) {
        const next = [...tasks]
        const [item] = next.splice(index, 1)
        next.splice(index + offset, 0, item)
        save(next)
    }

    return <section className="lesson-tasks" aria-label="Задания">
        {confirmation}
        {tasks.map((task, index) => {
            const names = (task.student_fullname || '').split(',').map(name => name.trim()).filter(Boolean)
            function change(patch: Partial<Task>) {
                save(tasks.map(item => item === task ? { ...task, ...patch } : item))
            }
            return <div key={task.uuid || index} className="task-card">
                <div className="task-tools">
                    <span>Задание {index + 1}</span>
                    <button type="button" aria-label="Переместить вверх" disabled={!index}
                        onClick={() => move(index, -1)}>↑</button>
                    <button type="button" aria-label="Переместить вниз" disabled={index === tasks.length - 1}
                        onClick={() => move(index, 1)}>↓</button>
                    <button type="button" aria-label="Удалить задание" onClick={async () => {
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
                            <input type="text" placeholder="+1" aria-label={`Баллы за ${label}`}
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
                        if (name) change({ student_fullname: [...names, name].join(', ') })
                    }}>
                        <option value="">Выбрать ученика</option>
                        {students.map(student => <option key={student.pk} disabled={names.includes(fullName(student))}>
                            {fullName(student)}
                        </option>)}
                    </select>}
                </div>
                {learn && names.length > 0 && <div className="task-recipients">
                    {names.map(name => <button key={name} type="button" onClick={() =>
                        change({ student_fullname: names.filter(item => item !== name).join(', ') })}>
                        {name} ×
                    </button>)}
                </div>}
            </div>
        })}
        <button className="task-add" type="button" onClick={add}>+ Добавить задание</button>
    </section>
}
