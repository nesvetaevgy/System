import { unfinished } from '../dialog/lessonChecklist'
import { Add, useCatalogMenu } from '../catalog/Catalog'
import { frozen } from '../../freeze'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { averages } from '../../averages'
import { hasControlWork } from '../../controlWork'
import { schoolYear } from '../../journalSelectors'
import { createLesson } from '../../lessons'
import { participation } from '../../participation'
import { applyScores, ScoreUpdate } from '../../scores'
import { Lesson, Pk, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost, formatDate, isToday } from '../../utils'
import { useDiary } from '../dnevnik/Dnevnik'
import { ColumnActions, TableColumn } from './TableColumn'
import './Table.css'

interface TableProps extends Omit<ColumnActions, 'save'> {
    only?: Pk
    year: number
    setYear: (year: number) => void
    period: string
    subject: string
    students: Student[]
    lessons: Lesson[]
    warnings: ReadonlyMap<Pk, Date>
    subjectPk: Pk
    classPk: Pk
    quarter: number
}

function useCurrentDay() {
    const [day, setDay] = useState(() => new Date())
    useEffect(() => {
        const midnight = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1)
        const timer = window.setTimeout(() => setDay(new Date()), midnight.getTime() - Date.now())
        return () => window.clearTimeout(timer)
    }, [day])
    return day
}

export default function Table({
    only, year, setYear, period, subject, students, lessons, warnings, subjectPk, classPk, quarter, setDialog,
}: TableProps) {
    const { allGraphs, setAllGraphs, setAllLessons } = useJournal()
    const { hints, handled, createColumn, applying, pending, checked } = useDiary()
    const displayed = useMemo(() => pending.length
        ? [...lessons, ...pending].sort((a, b) => a.fields.date.getTime() - b.fields.date.getTime())
        : lessons, [lessons, pending])
    const ref = useRef<HTMLDivElement>(null)

    const priorScroll = useRef<number | undefined>(undefined)
    useLayoutEffect(() => {
        const table = ref.current
        if (!table) return
        if (only) {
            table.scrollLeft = 0
        } else if (priorScroll.current !== undefined) {
            table.scrollLeft = priorScroll.current
            priorScroll.current = undefined
        }
    }, [only])

    const [creating, setCreating] = useState(false)
    const semester = period.startsWith('s')
    const periodTitle = semester ? 'семестр' : 'четверть'
    const menu = useCatalogMenu()
    const paused = useMemo(() => new Set(students.filter(row => frozen(row.fields, classPk))
        .map(row => row.pk)), [students, classPk])
    const means = useMemo(() => averages(lessons, allGraphs, students), [lessons, allGraphs, students])
    const day = useCurrentDay()
    const highlight = useMemo(
        () => participation(lessons, allGraphs, students.filter(row => !paused.has(row.pk)), subject, day),
        [lessons, allGraphs, students, subject, paused, day],
    )

    useEffect(() => {
        if (ref.current) ref.current.scrollLeft = ref.current.scrollWidth
    }, [subjectPk, classPk, year, period, lessons.length])

    useEffect(() => {
        const table = ref.current
        const latest = Array.from(checked).reverse().find(pk => pending.some(item => item.pk === pk))
        const first = table?.querySelector<HTMLElement>(latest
            ? `[data-proposal="${latest}"] .table-lesson_date` : '.suggestion')
        if (!table || !first || table.contains(document.activeElement)) return
        const pinned = table.querySelector('#table_students')?.clientWidth ?? 0
        const summary = table.querySelector<HTMLElement>('.averages')?.offsetWidth ?? 0
        const rect = first.getBoundingClientRect()
        const bounds = table.getBoundingClientRect()
        const header = table.querySelector('.students-heading')?.clientHeight ?? 0
        if (!latest && (rect.top < bounds.top + header || rect.bottom > bounds.bottom)) {
            table.scrollTop += rect.top - bounds.top - header - 1
        }
        const offset = rect.left - bounds.left
        if (offset < pinned || offset + first.offsetWidth > table.clientWidth - summary) {
            table.scrollLeft += offset - pinned - 24
        }
    }, [hints, classPk, year, period, subjectPk, pending, checked])

    async function addLesson() {
        setCreating(true)
        try {
            const lessonQuarter = semester
                ? lessons[lessons.length - 1]?.fields.quarter ?? (period === 's1' ? 1 : 3)
                : quarter
            const lesson = await createLesson({ subject_pk: subjectPk, class_pk: classPk, quarter: lessonQuarter })
            setAllLessons(current => [...current, lesson])
            setYear(schoolYear(lesson.fields.date))
            setDialog({ type: 'updateLesson', lessonPk: lesson.pk })
        } finally {
            setCreating(false)
        }
    }

    const save = useCallback(async (
        lessonPk: Pk,
        pk: Pk | null,
        label: string,
        studentPk: Pk,
        value: string,
        suggested: boolean,
    ) => {
        const graphPk = pk ?? await createColumn(lessonPk, label)
        const changes = await fetchPost<ScoreUpdate[]>('update_score_score', {
            lesson_pk: lessonPk,
            graph_pk: graphPk,
            student_pk: studentPk,
            value,
        })
        setAllGraphs(current => applyScores(current, changes))
        const applied = changes.some(change => change.graph_pk === graphPk)
        if (suggested && applied) handled(lessonPk, label, studentPk)
        return applied
    }, [setAllGraphs, createColumn, handled])

    const visible = only ? lessons.filter(row => row.pk === only) : displayed
    const stripeRows = students.map(({ pk }) => <div key={pk} aria-hidden="true" className="tail-row" data-student={pk} data-frozen={paused.has(pk) || undefined}
        data-wait={highlight.has(pk) || undefined} />)

    return <section className="sheet" inert={applying}>
        {only && <div className="orbit-caption">Журнал</div>}
        <div id="table" ref={ref} onScroll={event => {
            if (!only) priorScroll.current = event.currentTarget.scrollLeft
        }} onContextMenu={event => {
            const row = (event.target as HTMLElement).closest<HTMLElement>('[data-student]')
            if (row) menu(event, 'student', Number(row.dataset.student))
        }}>
            <div id="table_students">
                <div className="students-heading"><span>№</span>Фамилия и имя{!only && <Add kind="student" />}</div>
                {students.map(({ pk, fields }, index) =>
                    <div key={pk} className="table-student" data-student={pk} data-frozen={paused.has(pk) || undefined}
                        onClick={event => menu(event, 'student', pk)} data-wait={highlight.has(pk) || undefined}>
                        <div className="table-student_number">{index + 1}</div>
                        <div className="table-student_fullname"
                            title={`${fields.lastname} ${fields.firstname}${highlight.has(pk) ? ' · Пора спросить на уроке' : ''}`}>
                            {fields.lastname} {fields.firstname}
                        </div>
                    </div>,
                )}
            </div>
            <div id="table_lessons">
                {visible.map(lesson => {
                    const { pk, fields } = lesson
                    const warning = warnings.get(pk)
                    const proposed = pk < 0
                    return <div className={`table-lesson${proposed ? ' pending-lesson' : isToday(fields.date) ? ' today' : ''}`}
                        key={pk} data-control={hasControlWork(allGraphs, lesson) || undefined}
                        data-proposal={proposed ? pk : undefined}>
                        <button type="button" className="table-lesson_date" data-unfinished={(!proposed && unfinished(lesson as Lesson, allGraphs)) || undefined}
                            disabled={proposed}
                            title={warning ? `Контрольная работа · ${formatDate(warning)}` : undefined}
                            onClick={() => setDialog({ type: 'updateLesson', lessonPk: pk })}>
                            {only ? <span>{formatDate(fields.date)}</span> : formatDate(fields.date)}
                        </button>
                        <div className="table-graphs" inert={proposed}>
                            {!fields.graphs_pk.length && !hints.get(pk)?.length &&
                                <div className="empty-lesson-rows">{stripeRows}</div>}
                            {fields.graphs_pk.map(graphPk =>
                                <TableColumn key={graphPk}
                                    lessonPk={pk}
                                    date={formatDate(fields.date)} group={classPk} day={fields.date}
                                    graphPk={graphPk}
                                    graph={allGraphs[graphPk]}
                                    highlight={highlight}
                                    suggestion={hints.get(pk)?.find(column => column.graph === graphPk)}
                                    students={students}
                                    save={save}
                                    setDialog={setDialog}
                                />,
                            )}
                            {!only && hints.get(pk)?.filter(column => !column.graph).map(change =>
                                <TableColumn key={`new:${change.label}`}
                                    lessonPk={pk}
                                    date={formatDate(fields.date)} group={classPk} day={fields.date}
                                    graphPk={null}
                                    highlight={highlight}
                                    graph={{ label: change.label, scores: {}, files_pk: [], note: '' }}
                                    suggestion={change}
                                    students={students}
                                    save={save}
                                    setDialog={setDialog}
                                />,
                            )}
                        </div>
                    </div>
                })}
            </div>
            {!only && <><div className="table-tail">
                <div className="next-lesson">
                    <button type="button" id="table_add" disabled={creating} onClick={addLesson}
                        title="Добавить занятие" aria-label="Добавить занятие">
                        <svg aria-hidden="true" width="14" height="14" viewBox="0 0 18 18">
                            <path d="M9 3v12M3 9h12" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                        </svg>
                    </button>
                </div>
                {stripeRows}
            </div>
            {!displayed.length && <div className="no-lessons">{semester ? 'В этом семестре' : 'В этой четверти'} пока нет занятий.</div>}
            <div className="averages" aria-label="Средневзвешенный балл">
                <div className="mean-heading" title={`Средневзвешенный балл за ${periodTitle}`}>Средний</div>
                {students.map(student => {
                    const mean = means.get(student.pk)
                    return <div key={student.pk} className="mean" data-student={student.pk}
                        data-frozen={paused.has(student.pk) || undefined} data-wait={highlight.has(student.pk) || undefined}>
                        <span className={mean?.tone}>{mean?.text}</span>
                    </div>
                })}
            </div></>}
        </div>
        <footer className="sheet-status">
            <span>Всего: {students.length}, активных: {students.length - paused.size}</span>
            {!only && <span>Уроков — {lessons.length}</span>}
        </footer>
    </section>
}
