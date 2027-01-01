import { Add } from '../catalog/Catalog'
import { Dispatch, SetStateAction, useEffect, useMemo, useState } from 'react'
import { controlNeighbours, controlWarnings } from '../../controlWork'
import { selectYearLessons, selectStudents } from '../../journalSelectors'
import { DialogBigConf, Pk } from '../../types'
import { useJournal } from '../../useJournal'
import { OpenLesson } from '../dialog/Branch'
import { finishEdits } from '../../utils'
import { DialogBig } from '../dialog/BigDialog'
import Table from '../table/Table'
import './Desktop.css'

interface DesktopProps {
    year: number
    setYear: (year: number) => void
    subject: string
    period: string
    selectedSubjectPk: Pk
    selectedClassPk: Pk
    selectedQuarter: number
    setSelectedQuarter: (quarter: number) => void
    setSelectedClassPk: Dispatch<SetStateAction<Pk>>
}

export default function Desktop(props: DesktopProps) {
    const { selectedSubjectPk, selectedClassPk, selectedQuarter, period, year } = props
    const { allStudents, allLessons, allGraphs } = useJournal()
    const [dialog, setDialog] = useState<DialogBigConf>({ type: '' })

    const [running, setRunning] = useState<Pk>()
    const [pane, setPane] = useState('map')
    const students = useMemo(
        () => selectStudents(allStudents, selectedClassPk, selectedSubjectPk),
        [allStudents, selectedSubjectPk, selectedClassPk],
    )
    const yearLessons = useMemo(
        () => selectYearLessons(allLessons, selectedSubjectPk, selectedClassPk, year),
        [allLessons, selectedSubjectPk, selectedClassPk, year],
    )
    const lessons = useMemo(() => yearLessons.filter(({ fields }) =>
        period === 'q' + fields.quarter || period === 's' + Math.ceil(fields.quarter / 2),
    ), [yearLessons, period])
    const warnings = useMemo(() => controlWarnings(yearLessons, allGraphs), [yearLessons, allGraphs])

    useEffect(() => {
        setDialog(current => {
            if (current.graphPk && !allGraphs[current.graphPk]) return { type: '' }
            if (!current.lessonPk || lessons.some(lesson => lesson.pk === current.lessonPk)) return current
            const previous = allLessons.find(lesson => lesson.pk === current.lessonPk)
            const next = current.type === 'updateLesson' && lessons.find(lesson =>
                lesson.fields.date.getTime() === previous?.fields.date.getTime(),
            )
            return next ? { type: 'updateLesson', lessonPk: next.pk } : { type: '' }
        })
    }, [lessons, allLessons, allGraphs])

    useEffect(() => {
        setDialog({ type: '' })
    }, [selectedSubjectPk])

    const lesson = lessons.find(item => item.pk === dialog.lessonPk)

    const universe = !!lesson && running === lesson.pk && !dialog.graphPk
    useEffect(() => {
        if (!lesson || lesson.pk !== running) setRunning(undefined)
    }, [lesson, running])

    return <div id="desktop" data-universe={universe || undefined} data-pane={pane}>
        {students.length > 0 ? <Table
            only={universe ? lesson.pk : undefined}
            year={year}
            setYear={props.setYear}
            period={period}
            subject={props.subject}
            students={students}
            lessons={lessons}
            warnings={warnings}
            subjectPk={selectedSubjectPk}
            classPk={selectedClassPk}
            quarter={selectedQuarter}
            setDialog={setDialog}
        /> : <div className="empty" role="status">
            {!!selectedClassPk && <Add kind="student" />}
            <span>Нет учеников для выбранного предмета и класса.</span>
        </div>}
        {lesson && (!dialog.graphPk || allGraphs[dialog.graphPk]) && <OpenLesson.Provider value={async row => {
            try { await finishEdits() } catch { return }
            props.setSelectedQuarter(row.fields.quarter)
            setRunning(undefined)
            setDialog({ type: 'updateLesson', lessonPk: row.pk })
        }}><DialogBig
            learn={universe}
            pane={pane}
            setPane={setPane}
            toggleLearn={() => {
                setPane('map')
                if (universe && !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
                    document.getElementById('desktop')?.animate?.(
                        [{ transform: 'translateX(-100%)' }, { transform: 'translateX(0)' }],
                        { duration: 320, easing: 'ease-out' },
                    )
                }
                setRunning(universe ? undefined : lesson.pk)
            }}
            lesson={lesson}
            {...controlNeighbours(yearLessons, allGraphs, lesson.pk)}
            students={students}
            graphPk={dialog.graphPk}
            setSelectedClassPk={props.setSelectedClassPk}
            setDialog={next => setDialog(running && dialog.graphPk && !next.type
                ? { type: 'updateLesson', lessonPk: running } : next)}
        /></OpenLesson.Provider>}
    </div>
}
