import {
    ChangeEvent,
    ReactElement,
    useContext,
    useMemo,
    useRef,
} from 'react'
import { hasControlWork } from '../../controlWork'
import { fetchPost, formatDate } from '../../utils'
import {
    Graph,
    Lesson,
    Pk,
    Punct,
    Student,
} from '../../types'
import { useJournal } from '../../useJournal'
import { Button, GroupButton } from '../button/Button'
import { labels } from '../dnevnik/preview'
import { IconCheckedPage, IconWarning } from '../icon/Icon'
import { TaskEditor } from './TaskEditor'
import { LessonWork } from './LessonWork'
import { computeLessonYokes } from './lessonYokes'
import { Attachments } from './Attachments'
import {
    InputCheckbox,
    InputText,
    List,
} from './DialogFields'
import { InputDate } from './InputDate'
import { useConfirmation } from './Window98'
import {
    canonicalLabel,
    checklistHints,
    stepTitle,
    lessonChecklist,
} from './lessonChecklist'
import { LessonStakhans, LessonYokes } from './LessonResults'

import { PeppaDock } from '../navigation/Peppa'
import { MakeUp } from './Branch'
import { Universe } from './Universe'

export function DialogBigLesson(props: {
    students: Student[]
    lesson: Lesson
    nextControlWork?: Date
    afterControl?: boolean
    learn: boolean
    pane: string
    setPane: (value: string) => void
    actions: ReactElement
}) {
    const { setDock } = useContext(PeppaDock)
    const { allGraphs, setAllGraphs, setAllLessons } = useJournal()
    const { lesson, nextControlWork, afterControl } = props
    const { ask, confirmation } = useConfirmation()
    const { graphs_pk } = lesson.fields
    const pendingColumns = useRef(new Set<string>())
    const results = useMemo(() => computeLessonYokes(allGraphs, props.students, lesson),
        [allGraphs, props.students, lesson])

    const columns = useMemo(() => new Map(graphs_pk.map(pk => {
        const label = allGraphs[pk].label
        return [canonicalLabel(label), label]
    })), [allGraphs, graphs_pk])

    function updateFields(change: (fields: Lesson['fields']) => Partial<Lesson['fields']>) {
        setAllLessons(current => current.map(item =>
            item.pk === lesson.pk
                ? { ...item, fields: { ...item.fields, ...change(item.fields) } }
                : item,
        ))
    }

    async function lessonDateOnChange(value: string) {
        if (!value || value === lesson.fields.date.toISOString().split('T')[0]) return
        await fetchPost('update_lesson_date', { lesson_pk: lesson.pk, value })
        updateFields(() => ({ date: new Date(value) }))
    }

    function saveText(field: 'theme' | 'theme_fact' | 'transfer_reason' | 'description' | 'homework') {
        return async (event: ChangeEvent<HTMLTextAreaElement>) => {
            const value = event.currentTarget.value
            if (value === (lesson.fields[field] ?? '')) return
            await fetchPost(`update_lesson_${field}`, { lesson_pk: lesson.pk, value })
            updateFields(() => ({ [field]: value }))
        }
    }

    function toggleFlag(field: 'pick_notebooks' | 'change_notebooks' | 'first_lesson' | 'last_lesson') {
        return async () => {
            await fetchPost(`toggle_lesson_${field}`, { lesson_pk: lesson.pk })
            updateFields(fields => ({ [field]: !fields[field] }))
        }
    }

    async function toggleGraph(label: string) {
        if (pendingColumns.current.has(label)) return
        pendingColumns.current.add(label)
        const params = { lesson_pk: lesson.pk, graph_label: columns.get(label) ?? label }
        try {
            if (columns.has(label)) {
                const column = graphs_pk.find(pk => allGraphs[pk].label === params.graph_label)
                if (column) {
                    const graph = allGraphs[column]
                    const hasData = graph.note || graph.files_pk.length || Object.keys(graph.scores).length
                    if (hasData && !await ask(`Удалить графу «${graph.label}» вместе с данными?`)) return
                }
                const id = await fetchPost<Pk>('delete_lesson_graph', params)
                updateFields(fields => ({ graphs_pk: fields.graphs_pk.filter(pk => pk !== id) }))
                setAllGraphs(current => {
                    if (!(id in current)) return current
                    const next = { ...current }
                    delete next[id]
                    return next
                })
            } else {
                const graph = await fetchPost<Graph>('create_lesson_graph', params)
                setAllGraphs(current => ({ ...current, [graph.pk]: graph.fields }))
                updateFields(fields => ({ graphs_pk: [...fields.graphs_pk, graph.pk] }))
            }
        } finally {
            pendingColumns.current.delete(label)
        }
    }

    const checklist = lessonChecklist(lesson, columns.has('К/Р'))
    const hints = checklistHints(lesson, hasControlWork(allGraphs, lesson))
    const checked = new Set(lesson.fields.puncts.filter(punct => punct.checked).map(punct => stepTitle(punct.title)))

    const steps = [...checklist.start, ...checklist.main, ...checklist.summary, ...checklist.end]
        .map(title => ({ title, checked: checked.has(stepTitle(title)) }))

    function toggleStep(selected: string) {
        const value = !checked.has(stepTitle(selected))
        const puncts: Punct[] = lesson.fields.puncts.map(punct => stepTitle(punct.title) === stepTitle(selected)
            ? { ...punct, checked: value } : punct)
        if (!puncts.some(punct => stepTitle(punct.title) === stepTitle(selected))) puncts.push({ title: selected, checked: value })
        updateFields(() => ({ puncts }))
        fetchPost('update_lesson_puncts', { lesson_pk: lesson.pk, value: puncts }).catch(() =>
            updateFields(fields => fields.puncts === puncts ? { puncts: lesson.fields.puncts } : {}))
    }

    const info = <>
        {!props.learn && <MakeUp lesson={lesson} />}
        <InputDate
            defaultValue={lesson.fields.date.toISOString().split('T')[0]}
            onChange={lessonDateOnChange}
        />
        {nextControlWork && <div className="lesson-warning" role="status">
            <IconWarning />
            <div>На следующем занятии будет контрольная работа. Рекомендуется провести практическую работу</div>
            <time>{formatDate(nextControlWork)}</time>
        </div>}
        {afterControl && <div className="lesson-warning lesson-review" role="status">
            <IconCheckedPage />
            <div>Рекомендуется провести работу над ошибками</div>
        </div>}
        <div className="lesson-block">
            <InputText
                defaultValue={lesson.fields.theme_fact}
                placeholder="Фактическая тема"
                title={true}
                onBlur={saveText('theme_fact')}
            />
            <InputText placeholder="Тема по программе" defaultValue={lesson.fields.theme} onBlur={saveText('theme')} />
            <InputText placeholder="Причина переноса" defaultValue={lesson.fields.transfer_reason ?? ''}
                onBlur={saveText('transfer_reason')} />
        </div>
    </>
    const graphs = <GroupButton element={<>
            {labels.map(label =>
                <Button key={label}
                    text={label}
                    selected={columns.has(label)}
                    onClick={() => toggleGraph(label)}
                />,
            )}
        </>} />
    const description = <>
        <InputText rows={5} placeholder="Описание занятия" defaultValue={lesson.fields.description} onBlur={saveText('description')} />
    </>
    const materials = <>
        <div className="lesson-files">
            <Attachments kind="lesson" pk={lesson.pk} ids={lesson.fields.files_pk}
                update={change => updateFields(fields => ({ files_pk: change(fields.files_pk) }))} />
        </div>
    </>
    const homework = <>
        <InputText placeholder="Домашнее задание" defaultValue={lesson.fields.homework} onBlur={saveText('homework')} />
        <div className="lesson-files" role="group" aria-label="Файлы домашнего задания">
            <Attachments kind="homework" pk={lesson.pk} ids={lesson.fields.homework_files_pk ?? []}
                update={change => updateFields(fields => ({ homework_files_pk: change(fields.homework_files_pk ?? []) }))} />
        </div>
    </>
    const settings = <List element={<>
        <InputCheckbox
            text="Сдаем тетради"
            checked={lesson.fields.pick_notebooks}
            onClick={toggleFlag('pick_notebooks')}
        />
        <InputCheckbox
            text="Меняемся тетрадями"
            checked={lesson.fields.change_notebooks}
            onClick={toggleFlag('change_notebooks')}
        />
        <InputCheckbox
            text="Первое занятие"
            checked={lesson.fields.first_lesson}
            onClick={toggleFlag('first_lesson')}
        />
        <InputCheckbox
            text="Последнее занятие"
            checked={lesson.fields.last_lesson}
            onClick={toggleFlag('last_lesson')}
        />
    </>} />
    const work = <LessonWork lesson={lesson} students={props.students} />
    if (props.learn) return <>
        {confirmation}
        <div className="orbit-toolbar">
            {props.actions}
            <LessonStakhans puncts={steps} />
            <div className="orbit-tabs">
                {Object.entries({ journal: 'Журнал', map: 'Карта', files: 'Файлы', memo: 'Замечания' }).map(([id, name]) =>
                    <button className="button" key={id} aria-pressed={props.pane === id}
                        onClick={() => props.setPane(id)}>{name}</button>)}
            </div>
        </div>
        <TaskEditor lesson={lesson} students={props.students} learn route={(cards, add) =>
            <Universe students={props.students} lesson={lesson} steps={steps} hints={hints} toggle={toggleStep}
                {...{ info, graphs, description, homework, settings, cards, add }} />} />
        <aside className="orbit-points" aria-label="Баллы за занятие">
            <div className="orbit-caption">Баллы за занятие</div>
            <LessonYokes students={props.students} results={results} />
        </aside>
        <div className="orbit-side">
            <div className="orbit-dock" ref={setDock} />
            <aside className="orbit-files" aria-label="Файлы занятия">
                <div className="orbit-caption">Файлы занятия</div>
                <div className="report-scroll">{materials}</div>
            </aside>
            <aside className="orbit-memo" aria-label="Замечания">
                <div className="orbit-caption">Замечания</div>
                <div className="report-scroll">
                    {work}
                </div>
            </aside>
        </div>
    </>
    return <div className="lesson-editor">
        {confirmation}
        {props.actions}
        {info}
        {graphs}
        {description}
        {work}
        <TaskEditor lesson={lesson} students={props.students} learn={false} />
        {materials}
        {homework}
        {settings}
    </div>
}
