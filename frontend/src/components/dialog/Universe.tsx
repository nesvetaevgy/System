import { ReactElement, useState } from 'react'
import { createPortal } from 'react-dom'
import { Lesson, Punct, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { formatDate } from '../../utils'
import { Branch, MakeUp } from './Branch'
import { isCancelledLesson } from '../../participation'
import './Universe.css'

interface Stop {
    id: string
    title: string
    content?: ReactElement
    checked?: boolean
    hint?: string
    symbol?: string
}

interface UniverseProps {
    students: Student[]
    lesson: Lesson
    steps: Punct[]
    hints: Record<string, string>
    toggle: (title: string) => void
    info: ReactElement
    graphs: ReactElement
    description: ReactElement
    homework: ReactElement
    settings: ReactElement
    cards: ReactElement[]
    add: ReactElement
}

// A winding course, with room for a label on either side of the centre.
const positions = [27, 61, 75, 43, 24, 55, 71, 37, 26, 63, 76, 49]
const point = (index: number) => positions[index % positions.length]

export function Universe(props: UniverseProps) {
    const { lesson, steps, hints, toggle } = props
    const { fields } = lesson
    const { allClasses, allSubjects } = useJournal()
    const [expanded, setExpanded] = useState<Record<string, boolean>>({})
    const title = document.getElementById('orbit-title')
    const summary = [
        allSubjects.find(row => row.pk === fields.subject_pk)?.fields.title,
        allClasses.find(row => row.pk === fields.class_pk)?.fields.title,
        formatDate(fields.date), fields.theme_fact || fields.theme,
    ].filter(Boolean).join(' · ')
    const next = steps.find(step => !step.checked)?.title
    const numbers = new Map(steps.map((step, index) => [step.title, index + 1]))
    const stops: Stop[] = [
        { id: 'info', title: 'Тема и дата', symbol: '☀', content: props.info },
        { id: 'settings', title: 'Организация', symbol: '⚑', content: props.settings },
    ]
    const done = new Set(fields.events?.filter(e => e.kind === 'task').map(e => e.note))
    const pending = next === 'Проводим занятие' ? fields.tasks.find(t => t.uuid && !done.has(t.uuid)) : undefined
    const halted = isCancelledLesson(lesson) || fields.events?.some(e => ['cancel', 'missed', 'taken', 'interrupt'].includes(e.kind))
    for (const step of steps) {
        if (!step.checked && (step.title !== next || halted)) continue
        stops.push({ ...step, id: step.title, hint: hints[step.title] })
        if (step.title === 'Отмечаем присутствие') {
            stops.push({ id: 'graphs', title: 'Графы журнала', symbol: '▦', content: props.graphs })
        }
        if (step.title === 'Проводим занятие') {
            stops.push(
                { id: 'description', title: 'Описание занятия', symbol: '≡', content: props.description },
            )
            props.cards.forEach((card, index) => {
                const task = fields.tasks[index]
                if (pending && !done.has(task.uuid) && pending !== task) return
                stops.push({ id: 'task-' + card.key, symbol: done.has(task.uuid) ? '✓' : '★', content: card,
                    title: 'Задание ' + (index + 1) + ' · ' + (task.text || 'Открыть') })
            })
            stops.push({ id: 'add', title: 'Задания', symbol: '+', content: props.add })
        }
        if (step.title === 'Задаём домашнее задание') {
            stops.push({ id: 'homework', title: 'ДЗ и файлы · ' + (fields.homework_files_pk?.length ?? 0),
                symbol: '⌂', content: props.homework })
        }
    }

    return <>
        {title && createPortal(<>
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
                <circle cx="12" cy="12" r="7" fill="#42ccff" stroke="white" />
                <ellipse cx="12" cy="12" rx="12" ry="3" transform="rotate(-32 12 12)" stroke="#ffed58" fill="none" strokeWidth="2" />
                <path d="M4 1v6M1 4h6" stroke="white" />
            </svg>
            Юниверс <span title={summary}>{summary}</span>
        </>, title)}
        <section className="orbit-map report-scroll" aria-label="Карта занятия">
            <MakeUp lesson={lesson} />
            {stops.map(({ id, title, checked, hint, content, symbol }, i) => {
                const x = point(i), end = point(i + 1)
                const open = !!content && !!expanded[id]
                return <div key={id} className="orbit-stop">
                    {i + 1 < stops.length && <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                        <path d={`M${x} 0 C${x} 60 ${end} 32 ${end} 100`} vectorEffect="non-scaling-stroke"
                            stroke={checked ? '#008080' : '#8398b9'} fill="none" strokeWidth="2" strokeDasharray="4 5" />
                    </svg>}
                    <button className="orbit-node" style={{ left: x + '%' }} title={hint || title}
                        disabled={!content && (!!halted || (id === next && !!pending))}
                        role={content ? undefined : 'checkbox'} aria-checked={checked}
                        aria-expanded={content ? open : undefined} aria-current={id === next ? 'step' : undefined}
                        onClick={() => content ? setExpanded(current => ({ ...current, [id]: !open })) : toggle(id)}>
                        <b aria-hidden="true">{symbol || (checked ? '✓' : id === next ? '▶' : numbers.get(id))}</b>
                        <span>{title}</span>
                    </button>
                    {hint && id === next && <div className="orbit-hint">{hint}</div>}
                    {open && <div className="lesson-editor orbit-detail">{content}</div>}
                </div>
            })}
            <Branch key={lesson.pk + '-' + next} lesson={lesson} students={props.students}
                step={next ?? 'Итоги'} task={pending?.uuid} complete={next ? () => toggle(next) : undefined} />
        </section>
    </>
}
