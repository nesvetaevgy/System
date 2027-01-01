import { ReactElement, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Lesson, Punct, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { formatDate } from '../../utils'
import { revealOnMap } from './mapScroll'
import { stepTitle } from './lessonChecklist'
import { Branch, MakeUp } from './Branch'
import { halted as stopped } from './lessonChecklist'
import './Universe.css'
import { PaperStart } from './Papers'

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
    const { allClasses, allSubjects, scanner } = useJournal()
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
    const pending = next === 'Проводим занятие' ? fields.tasks.find(t => !t.optional && t.uuid && !done.has(t.uuid)) : undefined
    const halted = stopped(lesson)
    const map = useRef<HTMLElement>(null)
    const opening = useRef<string | undefined>(undefined)
    const current = pending ? 'task-' + pending.uuid : next
    useLayoutEffect(() => {
        const area = map.current
        const target = opening.current || current
        opening.current = undefined
        if (!area || !target || halted) return
        const node = Array.from(area.querySelectorAll<HTMLElement>('.orbit-stop')).find(el => el.dataset.stop === target)
        revealOnMap(node, target === current ? area.querySelector('.branch-question') : null)
    }, [current, halted, expanded])

    for (const step of steps) {
        if (!step.checked && (step.title !== next || halted)) continue
        const title = stepTitle(step.title)
        const detail = title === 'Проводим занятие' ? { content: props.description, symbol: '≡' }
            : scanner && step.title === 'Выставляем оценки' ? { content: <PaperStart lesson={lesson} keepOpen={() => setExpanded(prev => ({ ...prev, [step.title]: true }))} />, symbol: '▤' }
            : title === 'Задаем д/з' ? { content: props.homework, symbol: '⌂' } : {}
        stops.push({ ...step, ...detail, title, id: step.title, hint: hints[step.title] })
        if (step.title === 'Отмечаем присутствие') {
            stops.push({ id: 'graphs', title: 'Графы журнала', symbol: '▦', content: props.graphs })
        }
        if (step.title === 'Проводим занятие') {
            props.cards.forEach((card, index) => {
                const task = fields.tasks[index]
                if (task.optional) return
                if (pending && !done.has(task.uuid) && pending !== task) return
                stops.push({ id: 'task-' + card.key, symbol: done.has(task.uuid) ? '✓' : '★', content: card,
                    title: 'Задание ' + (index + 1) + ' · ' + (task.text || 'Открыть') })
            })
            stops.push({ id: 'add', title: 'Задания', symbol: '+', content: props.add })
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
        <section ref={map} className="orbit-map report-scroll" aria-label="Карта занятия">
            <MakeUp lesson={lesson} />
            {stops.map(({ id, title, checked, hint, content, symbol }, i) => {
                const x = point(i), end = point(i + 1)
                const merged = !!content && checked !== undefined
                const open = !!content && (expanded[id] ?? (merged && id === next))
                return <div key={id} className="orbit-stop" data-stop={id}>
                    {i + 1 < stops.length && <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                        <path d={`M${x} 0 C${x} 60 ${end} 32 ${end} 100`} vectorEffect="non-scaling-stroke"
                            stroke={checked ? '#008080' : '#8398b9'} fill="none" strokeWidth="2" strokeDasharray="4 5" />
                    </svg>}
                    <button className="orbit-node" data-merged={merged || undefined} style={{ left: x + '%' }} title={hint || title}
                        disabled={!content && (!!halted || (id === next && !!pending))}
                        role={content ? undefined : 'checkbox'} aria-checked={content ? undefined : checked}
                        aria-expanded={content ? open : undefined} aria-current={id === next ? 'step' : undefined}
                        onClick={() => {
                            if (!content) return toggle(id)
                            opening.current = id
                            setExpanded(state => ({ ...state, [id]: !open }))
                        }}>
                        <b aria-hidden="true">{symbol || (checked ? '✓' : id === next ? '▶' : numbers.get(id))}</b>
                        <span>{merged && checked && <span aria-hidden="true">✓ </span>}{title}</span>
                    </button>
                    {hint && id === next && <div className="orbit-hint">{hint}</div>}
                    {open && <div className="lesson-editor orbit-detail">
                        {content}
                        {merged && checked && !halted && <button className="button" onClick={() => toggle(id)}>Снять выполнение</button>}
                    </div>}
                </div>
            })}
            <Branch key={lesson.pk + '-' + next} lesson={lesson} students={props.students}
                step={next ?? 'Итоги'} task={pending?.uuid} complete={next ? () => toggle(next) : undefined} />
        </section>
    </>
}
