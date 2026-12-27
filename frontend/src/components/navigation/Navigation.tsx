import { Dispatch, SetStateAction, useRef, useSyncExternalStore } from 'react'
import { Class, Pk, Subject } from '../../types'
import { Button, GroupButton } from '../button/Button'
import Dnevnik from '../dnevnik/Dnevnik'
import { YandexImport } from '../yandex/Import'
import { csrfToken, isLocal } from '../../session'
import { finishEdits } from '../../utils'
import './Navigation.css'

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

function Options({ items, selected, select }: {
    items: (Class | Subject)[]
    selected: Pk
    select: (id: Pk) => void
}) {
    return <GroupButton element={items.map(({ pk, fields }) =>
        <Button key={pk} text={fields.title} selected={pk === selected} onClick={() => select(pk)} />,
    )} />
}

export default function Navigation(props: NavigationProps) {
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
            <span className="school-year">{props.year}/{props.year + 1}</span>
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

            {!mobile && <Options items={props.allSubjects} selected={props.selectedSubjectPk} select={props.setSelectedSubjectPk} />}
            <div className="top-actions">
                {isLocal() && <>
                    <YandexImport group={props.selectedClassPk} subject={props.selectedSubjectPk} year={props.year} />
                    <Dnevnik />
                    <a className="admin-link" href="http://127.0.0.1:8000/admin/" target="_blank"
                        rel="noopener noreferrer" aria-label="Администрирование" title="Администрирование">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none"
                            stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"
                            strokeLinejoin="round" aria-hidden="true">
                            <circle cx="10" cy="7.5" r="3.2" />
                            <path d="M4.5 20c.8-3.2 2.9-4.8 5.5-4.8 1.5 0 2.8.5 3.8 1.6" />
                            <circle cx="17.5" cy="17.5" r="2.3" fill="var(--surface)" />
                            <path d="M17.5 13.9v1.7M17.5 19.4v1.7M13.9 17.5h1.7M19.4 17.5h1.7M15 15l1.2 1.2M18.8 18.8l1.2 1.2M20 15l-1.2 1.2M16.2 18.8L15 20" />
                        </svg>
                    </a>
                </>}

            </div>
        </div>
        {mobile ? <div className="mobile-filters">
            <select aria-label="Предмет" value={props.selectedSubjectPk}
                onChange={event => props.setSelectedSubjectPk(Number(event.target.value))}>
                {props.allSubjects.map(item => <option key={item.pk} value={item.pk}>{item.fields.title}</option>)}
            </select>
            <select aria-label="Класс" value={props.selectedClassPk}
                onChange={event => props.setSelectedClassPk(Number(event.target.value))}>
                {props.allClasses.map(item => <option key={item.pk} value={item.pk}>{item.fields.title}</option>)}
            </select>
            <select aria-label="Учебный период" value={senior ? first : props.selectedQuarter}
                onChange={event => props.setSelectedQuarter(Number(event.target.value))}>
                {senior
                    ? <><option value={1}>1 семестр</option><option value={3}>2 семестр</option></>
                    : QUARTERS.map(n => <option key={n} value={n}>{n} четверть</option>)}
            </select>
            {year}
        </div> : <div className="filters">
            <Options items={props.allClasses} selected={props.selectedClassPk} select={props.setSelectedClassPk} />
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
