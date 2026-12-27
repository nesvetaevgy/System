import { Dispatch, SetStateAction, useEffect, useMemo, useState } from 'react'
import { selectLessons, selectStudents } from '../../journalSelectors'
import { DialogBigConf, Pk } from '../../types'
import { useJournal } from '../../useJournal'
import { DialogBig } from '../dialog/Dialog'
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
    setSelectedClassPk: Dispatch<SetStateAction<Pk>>
}

export default function Desktop(props: DesktopProps) {
    const { selectedSubjectPk, selectedClassPk, selectedQuarter, period, year } = props
    const { allStudents, allLessons } = useJournal()
    const [dialog, setDialog] = useState<DialogBigConf>({ type: '' })

    const students = useMemo(
        () => selectStudents(allStudents, selectedClassPk, selectedSubjectPk),
        [allStudents, selectedSubjectPk, selectedClassPk],
    )
    const lessons = useMemo(
        () => selectLessons(allLessons, selectedSubjectPk, selectedClassPk, period, year),
        [allLessons, selectedSubjectPk, selectedClassPk, period, year],
    )

    useEffect(() => {
        setDialog(current => {
            if (!current.lessonPk || lessons.some(lesson => lesson.pk === current.lessonPk)) return current
            const previous = allLessons.find(lesson => lesson.pk === current.lessonPk)
            const next = current.type === 'updateLesson' && lessons.find(lesson =>
                lesson.fields.date.getTime() === previous?.fields.date.getTime(),
            )
            return next ? { type: 'updateLesson', lessonPk: next.pk } : { type: '' }
        })
    }, [lessons, allLessons])

    useEffect(() => {
        setDialog({ type: '' })
    }, [selectedSubjectPk])

    const lesson = lessons.find(item => item.pk === dialog.lessonPk)

    return <div id="desktop">
        {students.length > 0 ? <Table
            year={year}
            setYear={props.setYear}
            period={period}
            subject={props.subject}
            students={students}
            lessons={lessons}
            subjectPk={selectedSubjectPk}
            classPk={selectedClassPk}
            quarter={selectedQuarter}
            setDialog={setDialog}
        /> : <div className="empty" role="status">
            <span>Нет учеников для выбранного предмета и класса.</span>
        </div>}
        {lesson && <DialogBig
            lesson={lesson}
            students={students}
            graphPk={dialog.graphPk}
            setSelectedClassPk={props.setSelectedClassPk}
            setDialog={setDialog}
        />}
    </div>
}
