import { unfinished } from '../dialog/lessonChecklist'
import { useJournal } from '../../useJournal'
import { Dispatch, SetStateAction, useRef, useMemo, useSyncExternalStore } from 'react'
import { Class, Pk, Subject } from '../../types'
import { Button, GroupButton } from '../button/Button'
import Dnevnik from '../dnevnik/Dnevnik'
import { YandexImport } from '../yandex/Import'
import { csrfToken, isLocal } from '../../session'
import { finishEdits } from '../../utils'
import { Add, useCatalogMenu } from '../catalog/Catalog'
import './Navigation.css'
import Backups from './Backups'
import Materials from './Materials'
import Reports from './Reports'
import Peppa from './Peppa'

const compact = window.matchMedia?.('(max-width: 960px)')

function subscribe(onChange: () => void) {
    compact?.addEventListener('change', onChange)
    return () => compact?.removeEventListener('change', onChange)
}

function Logout() {
    return <form action="/logout/" method="post" onSubmit={async event => {
        event.preventDefault()
        const form = event.currentTarget
        // Blurring a score may have just queued an update.
        await finishEdits().catch(() => undefined)
        form.submit()
    }}>
        <input type="hidden" name="csrfmiddlewaretoken" value={csrfToken()} />
        <button type="submit" className="logout" title="Выйти из журнала" aria-label="Выйти из журнала">
            <span aria-hidden="true">×</span>
        </button>
    </form>
}

const QUARTERS = [1, 2, 3, 4]

interface NavigationProps {
    period: string
    year: number
    years: number[]
    setYear: (year: number) => void
    allSubjects: Subject[]
    selectedSubjectPk: Pk
    setSelectedSubjectPk: Dispatch<SetStateAction<Pk>>
    allClasses: Class[]
    selectedClassPk: Pk
    setSelectedClassPk: Dispatch<SetStateAction<Pk>>
    selectedQuarter: number
    setSelectedQuarter: Dispatch<SetStateAction<number>>
}

function Options({ items, selected, select, pending, kind }: {
    pending: Set<Pk>
    kind: 'subject' | 'class'
    items: (Class | Subject)[]
    selected: Pk
    select: (id: Pk) => void
}) {
    const menu = useCatalogMenu()
    return <GroupButton element={items.map(({ pk, fields }) =>
        <Button key={pk} unfinished={pending.has(pk)} text={fields.title} onContextMenu={event => menu(event, kind, pk)} selected={pk === selected} onClick={() => select(pk)} />,
    )} />
}

export default function Navigation(props: NavigationProps) {
    const menu = useCatalogMenu()
    const { allLessons, allGraphs } = useJournal()
    const { subjects, groups } = useMemo(() => {
        const subjects = new Set<Pk>(), groups = new Set<Pk>()
        for (const lesson of allLessons) {
            if (!unfinished(lesson, allGraphs)) continue
            subjects.add(lesson.fields.subject_pk)
            if (lesson.fields.subject_pk === props.selectedSubjectPk) groups.add(lesson.fields.class_pk)
        }
        return { subjects, groups }
    }, [allLessons, allGraphs, props.selectedSubjectPk])
    const help = useRef<HTMLDialogElement>(null)
    const mobile = useSyncExternalStore(subscribe, () => compact?.matches ?? false)
    const senior = props.period.startsWith('s')
    const first = props.selectedQuarter <= 2 ? 1 : 3
    const year = props.years.length > 1 && <select aria-label="Учебный год" value={props.year}
        onChange={event => props.setYear(Number(event.target.value))}>
        {props.years.map(item => <option key={item} value={item}>{item}/{item + 1}</option>)}
    </select>
    return <nav id="navigation" aria-label="Выбор класса и предмета">
        <div className="window-title">
            <div className="brand"><i aria-hidden="true" />Журнал</div>
            <div id="orbit-title" />
            <Peppa />
            <button type="button" className="help-button" title="Справка" aria-label="Справка"
                onClick={() => help.current?.showModal()}>?</button>
            <Logout />
        </div>
        <dialog ref={help} className="journal-help" aria-label="Справка">
            <div className="window-title">Справка по журналу</div>
            <p>Выберите предмет, класс и период. Нажмите на ячейку, чтобы поставить оценку или отметить пропуск.</p>
            <p>Чтобы изменить занятие, нажмите на дату. Для настройки графы нажмите на её название. Кнопка «+» добавляет занятие.</p>
            <p>На клавиатуре Enter подтверждает ввод, Esc отменяет его.</p>
            <form method="dialog"><button>ОК</button></form>
        </dialog>
        <div className="topbar">

            {!mobile && <Options pending={subjects} kind="subject" items={props.allSubjects} selected={props.selectedSubjectPk} select={props.setSelectedSubjectPk} />}
            {!mobile && <Add kind="subject" />}
            <div className="top-actions">
                {isLocal() && <>
                    <YandexImport group={props.selectedClassPk} subject={props.selectedSubjectPk} year={props.year} />
                    <Dnevnik />
                </>}
                <Backups />
                <Materials {...props} />
                <Reports {...props} />
                {isLocal() && <>
                    <a className="admin-link" href="http://127.0.0.1:8000/admin/" target="_blank"
                        rel="noopener noreferrer" aria-label="Администрирование" title="Администрирование">
                        <svg viewBox="0 0 24 24" aria-hidden="true">
                            <rect width="24" height="24" fill="#092e20" />
                            <path fill="white" fillRule="evenodd" d="M11 3h3v15q-2 .5-4 .5-6 0-6-5.5t6-5.5h1zm0 7h-1q-3 0-3 3t3 3h1zm5-7h3v3h-3zm0 5h3v7q0 5-4 7l-2-2q3-1 3-5z" />
                        </svg>
                    </a>
                </>}

            </div>
        </div>
        {mobile ? <div className="mobile-filters">
            <div className="catalog-select"><select onContextMenu={event => menu(event, 'subject', props.selectedSubjectPk)}
                aria-label="Предмет" value={props.selectedSubjectPk}
                onChange={event => props.setSelectedSubjectPk(Number(event.target.value))}>
                {props.allSubjects.map(item => <option key={item.pk} value={item.pk}>{subjects.has(item.pk) ? '● ' : ''}{item.fields.title}</option>)}
            </select><Add kind="subject" /></div>
            <div className="catalog-select"><select onContextMenu={event => menu(event, 'class', props.selectedClassPk)}
                aria-label="Класс" value={props.selectedClassPk}
                onChange={event => props.setSelectedClassPk(Number(event.target.value))}>
                {props.allClasses.map(item => <option key={item.pk} value={item.pk}>{groups.has(item.pk) ? '● ' : ''}{item.fields.title}</option>)}
            </select>{!!props.selectedSubjectPk && <Add kind="class" />}</div>
            <select aria-label="Учебный период" value={senior ? first : props.selectedQuarter}
                onChange={event => props.setSelectedQuarter(Number(event.target.value))}>
                {senior
                    ? <><option value={1}>1 семестр</option><option value={3}>2 семестр</option></>
                    : QUARTERS.map(n => <option key={n} value={n}>{n} четверть</option>)}
            </select>
            {year}
        </div> : <div className="filters">
            <Options pending={groups} kind="class" items={props.allClasses} selected={props.selectedClassPk} select={props.setSelectedClassPk} />
            {!!props.selectedSubjectPk && <Add kind="class" />}
            <div className="quarters" role="group" aria-label="Учебный период">
                {year}
                {senior ?
                    <GroupButton element={[1, 2].map(n => <Button key={n} text={`${n} семестр`}
                        selected={props.period === `s${n}`}
                        onClick={() => { if (first !== n * 2 - 1) props.setSelectedQuarter(n * 2 - 1) }} />)} />
                : <GroupButton element={QUARTERS.map(quarter =>
                    <Button key={quarter} text={`${quarter} четверть`}
                        selected={quarter === props.selectedQuarter}
                        onClick={() => props.setSelectedQuarter(quarter)} />,
                )} />}
            </div>
        </div>}
    </nav>
}
