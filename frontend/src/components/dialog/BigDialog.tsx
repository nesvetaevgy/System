import { finishEdits } from '../../utils'
import { hasControlWork, isControlLabel } from '../../controlWork'
import { createLesson } from '../../lessons'
import { DialogBigConf, Lesson, Pk, Student } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost } from '../../utils'
import { IconClose, IconCopyAll, IconDelete, IconSchool } from '../icon/Icon'
import { DialogBigGraph } from './GraphDialog'
import { DialogBigLesson } from './LessonDialog'
import './Dialog.css'
import { useConfirmation } from './Window98'

export function DialogBig({ learn, toggleLearn, pane, setPane, lesson, nextControlWork, afterControl, students, graphPk, setDialog, setSelectedClassPk }: {
    learn: boolean
    toggleLearn: () => void
    pane: string
    setPane: (value: string) => void
    lesson: Lesson
    nextControlWork?: Date
    afterControl?: boolean
    students: Student[]
    graphPk?: Pk
    setDialog: (dialog: DialogBigConf) => void
    setSelectedClassPk: (pk: Pk) => void
}) {
    async function switchScreen() {
        try { await finishEdits() } catch { return }
        toggleLearn()
    }
    const { ask, confirmation } = useConfirmation()
    const { allClasses, allSubjects, allGraphs, setAllLessons } = useJournal()
    const close = () => setDialog({ type: '' })

    async function copyLesson() {
        const title = prompt('Введите класс для копирования занятия')
        if (!title) return
        const target = allClasses.find(schoolClass => schoolClass.fields.title === title.trim())
        const subject = allSubjects.find(item => item.pk === lesson.fields.subject_pk)
        if (!target || !subject?.fields.classes_pk.includes(target.pk)) {
            window.alert('Класс не найден среди классов этого предмета.')
            return
        }
        const copy = await createLesson({
            subject_pk: lesson.fields.subject_pk,
            class_pk: target.pk,
            quarter: lesson.fields.quarter,
            copy_lesson_pk: lesson.pk,
        })
        setAllLessons(current => [...current, copy])
        setSelectedClassPk(target.pk)
        setDialog({ type: 'updateLesson', lessonPk: copy.pk })
    }

    async function removeLesson() {
        if (!await ask('Удалить занятие со всеми графами из журнала?')) return
        await fetchPost('delete_lesson', { pk: lesson.pk, lesson_pk: lesson.pk })
        close()
        setAllLessons(current => current.filter(item => item.pk !== lesson.pk))
    }

    const actions = <div id="dialog-big_navigation">
        {!graphPk && <>
            <button type="button" className="learn-toggle" aria-label="Режим обучения"
                title="Режим обучения" aria-pressed={learn} onClick={switchScreen}>
                <IconSchool selected={learn} />
            </button>
            <button type="button" aria-label="Копировать занятие" onClick={copyLesson}><IconCopyAll /></button>
            <button type="button" aria-label="Удалить занятие" onClick={removeLesson}><IconDelete /></button>
        </>}
        <button type="button" aria-label="Закрыть" onClick={close}><IconClose /></button>
    </div>
    const control = graphPk ? isControlLabel(allGraphs[graphPk]?.label) : hasControlWork(allGraphs, lesson)
    // Browsers also match :focus-visible on pointer-focused text fields.
    return <div id="dialog-big" data-control={control || undefined}
        onPointerDownCapture={({ target }) => {
            if (target instanceof HTMLElement && target.matches('textarea, input[type=text], .input-date')) {
                target.dataset.pointerFocus = ''
            }
        }}
        onBlurCapture={({ target }) => { delete target.dataset.pointerFocus }}>
        {confirmation}
        {graphPk
            ? <>{actions}<DialogBigGraph key={graphPk} lesson={lesson} graphPk={graphPk} /></>
            : <DialogBigLesson key={lesson.pk} lesson={lesson} students={students}
                nextControlWork={nextControlWork} afterControl={afterControl} learn={learn} pane={pane} setPane={setPane}
                actions={learn ? <button className="learn-toggle button" onClick={switchScreen}>← К редактору</button> : actions} />}
    </div>
}
