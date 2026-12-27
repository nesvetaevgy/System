import { useEffect, useRef, useState } from 'react'
import { schoolYear, selectStudents } from '../../journalSelectors'
import { useJournal } from '../../useJournal'
import { finishEdits } from '../../utils'
import { parseWorks, Work } from './csv'
import { Download } from './Download'
import { Preview } from './Preview'
import './Import.css'

const title = 'Импорт из Яндекс Учебника (CSV)'
const labels = { 'Д/Р': 'Домашняя работа', 'П/Р': 'Практическая работа' }
type Label = keyof typeof labels
const workLabels = Object.keys(labels) as Label[]

interface Selection { group: number, subject: number, year: number }

export function YandexImport(props: Selection) {
    const [open, setOpen] = useState(false)
    return <>
        <button type="button" className="csv-trigger" title={title} aria-label={title}
            onClick={() => finishEdits().then(() => setOpen(true), () => undefined)}>
            <span>Яндекс Учебник · </span>CSV
        </button>
        {open && <ImportDialog {...props} close={() => setOpen(false)} />}
    </>
}

function ImportDialog(props: Selection & { close: () => void }) {
    const ref = useRef<HTMLDialogElement>(null)
    const { allStudents, allClasses, allSubjects, allLessons, allGraphs } = useJournal()
    const [subject, setSubject] = useState(props.subject)
    const [group, setGroup] = useState(props.group)
    const [works, setWorks] = useState<Work[]>([])
    const [index, setIndex] = useState(0)
    const [target, setTarget] = useState(0)
    const [label, setLabel] = useState<Label | ''>('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const [waiting, setWaiting] = useState(false)
    const [source, setSource] = useState('')
    const [done, setDone] = useState(0)
    useEffect(() => { ref.current?.showModal() }, [])

    const classes = allClasses.filter(c => allSubjects.find(s => s.pk === subject)?.fields.classes_pk.includes(c.pk))
    const work = works[index]
    const year = props.year
    const lessons = allLessons.filter(({ fields: f }) => f.class_pk === group && f.subject_pk === subject
        && schoolYear(f.date) === year).sort((a, b) => +b.fields.date - +a.fields.date || b.pk - a.pk)
    const lesson = lessons.find(l => l.pk === target) ?? lessons.find(l => +l.fields.date <= Date.now()
        && l.fields.graphs_pk.some(id => workLabels.some(key => allGraphs[id]?.label === key))) ?? lessons[0]
    const columns = (key: string) => lesson?.fields.graphs_pk.filter(pk => allGraphs[pk]?.label === key) ?? []
    const graph = label && columns(label).length === 1 ? columns(label)[0] : 0
    const students = selectStudents(allStudents, group, subject)
    const groupTitle = classes.find(c => c.pk === group)?.fields.title ?? ''
    const subjectTitle = allSubjects.find(s => s.pk === subject)?.fields.title ?? ''
    const filename = source.normalize('NFKC').toLowerCase()
    const sourceClass = filename.match(/(\d{1,2})\s*[«"“]?([а-яёa-z])[»"”]?\s*класс/i)
    const sourceSubject = filename.match(/класс\s*,\s*([^,]+),/i)?.[1]?.trim()
    const wrongClass = sourceClass && sourceClass[1] + sourceClass[2] !== groupTitle.toLowerCase().replace(/\s/g, '')
    const wrongSubject = sourceSubject && sourceSubject !== subjectTitle.trim().toLowerCase()
    const sameDay = lesson && work && lesson.fields.date.toISOString().slice(0, 10) === new Date(work.issued).toISOString().slice(0, 10)
    const missingRange = (filename.match(/\d{2}\.\d{2}\.\d{4}/g) ?? []).length !== 2

    function reset() {
        setTarget(0)
        setLabel('')
    }

    function receive(text: string, name: string) {
        setError('')
        setSource(name)
        setWorks([])
        try {
            const parsed = parseWorks(text, name, year)
            setIndex(parsed[1]?.issued === parsed[0].issued ? -1 : 0)
            setWorks(parsed)
        } catch (e) {
            setError(e instanceof Error ? e.message : 'Не удалось прочитать CSV.')
        }
    }

    async function load(file: File) {
        setBusy(true)
        setWorks([])
        try {
            if (file.size > 8 * 1024 * 1024) throw Error()
            receive(await file.text(), file.name)
        } catch {
            setError('Выберите CSV до 8 МБ в кодировке UTF-8.')
        } finally { setBusy(false) }
    }

    return <dialog className="csv-dialog" aria-label={title} ref={ref}
        onCancel={event => busy ? event.preventDefault() : props.close()}>
        <header><h2>{title}</h2><button disabled={busy} onClick={props.close}>Закрыть</button></header>
        {done ? <p role="status">Сохранено оценок: {done}. {label} · {lesson?.fields.date.toLocaleDateString('ru-RU', { timeZone: 'UTC' })}</p> :
        <fieldset disabled={busy}>
            <fieldset className="csv-fields" disabled={waiting}>
                    <label>Предмет<select value={subject} onChange={e => {
                        setSubject(+e.target.value); setGroup(0); reset()
                    }}>{allSubjects.map(s => <option key={s.pk} value={s.pk}>{s.fields.title}</option>)}</select></label>
                    <label>Класс<select value={group} onChange={e => { setGroup(+e.target.value); reset() }}>
                        <option value={0}>Выберите класс</option>
                        {classes.map(c => <option key={c.pk} value={c.pk}>{c.fields.title}</option>)}
                    </select></label>
                    <label>Занятие в журнале<select value={lesson?.pk ?? 0}
                        onChange={e => { setTarget(+e.target.value); setLabel('') }}>
                        {!lessons.length && <option value={0}>Нет занятий за {year}/{year + 1}</option>}
                        {lessons.map(l => <option key={l.pk} value={l.pk}>
                            {l.fields.date.toLocaleDateString('ru-RU', { timeZone: 'UTC' })} · {l.fields.theme_fact || l.fields.theme || '№' + l.pk}
                        </option>)}
                    </select></label>
                    <label>Графа<select value={label} onChange={e => setLabel(e.target.value as Label)}>
                        <option value="">Выберите графу</option>
                        {workLabels.map(key => <option key={key} value={key} disabled={columns(key).length !== 1}>
                            {labels[key]} ({key}){!columns(key).length ? ' — нет графы' : columns(key).length > 1 ? ' — дубль' : ''}
                        </option>)}
                    </select></label>
            </fieldset>
            <Download enabled={!!graph} load={receive} waiting={waiting} setWaiting={setWaiting}
                fail={message => { setError(message); setWorks([]) }} />
            <label>Или выберите CSV на компьютере
                <input type="file" disabled={waiting} accept=".csv,text/csv" onChange={event => {
                    const file = event.target.files?.[0]
                    if (file) load(file)
                    event.target.value = ''
                }} />
            </label>
            {error && <p role="alert">{error}</p>}
            {works.length > 0 && <>
                <label className="csv-work">Завершённая работа и дата выдачи<select value={index}
                    onChange={e => setIndex(+e.target.value)}>
                    {index < 0 && <option value={-1}>Одинаковое время выдачи — выберите работу</option>}
                    {works.map((item, i) => <option value={i} key={i}>
                        {new Date(item.issued).toLocaleString('ru-RU', { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' })} · {item.title}
                    </option>)}
                </select></label>
                {wrongClass || wrongSubject ? <p role="alert">
                    Класс или предмет в CSV не совпадает с выбором. Проверьте файл и настройки журнала.
                </p> : work && schoolYear(new Date(work.issued)) !== year ? <p role="alert">
                    Дата выдачи вне учебного года {year}/{year + 1}. Проверьте файл или выберите другой год в журнале.
                </p> : lesson && graph && label && work && <>
                    {(!sameDay || missingRange || !sourceClass || !sourceSubject) && <p role="alert">
                        {!sameDay && 'Дата выдачи отличается от даты занятия. '}
                        {missingRange && 'Проверьте год выдачи — в названии файла нет диапазона. '}
                        {(!sourceClass || !sourceSubject) && 'Проверьте класс и предмет — в имени файла недостаточно данных. '}
                        Выбрано: {groupTitle}, {subjectTitle}, {lesson.fields.date.toLocaleDateString('ru-RU', { timeZone: 'UTC' })}.
                    </p>}
                    <div className="csv-scale">«3» от 40% · «4» от 70% · «5» {label === 'Д/Р' ? 'только за 100%' : 'от 90%'}</div>
                    <Preview key={[index, lesson.pk, graph].join(':')}
                        {...{ work, lesson, graph, label, students, setBusy, setDone }} />
                </>}
            </>}
        </fieldset>}
    </dialog>
}
