import { useState } from 'react'
import { periodFor, selectYearLessons } from '../../journalSelectors'
import { checkSession, csrfToken } from '../../session'
import { useJournal } from '../../useJournal'
import { finishEdits } from '../../utils'
import { Window98 } from '../dialog/Window98'
import { InputDate } from '../dialog/InputDate'

interface Selection {
    selectedSubjectPk: number
    selectedClassPk: number
    year: number
    period: string
}

export default function Materials(props: Selection) {
    const [open, setOpen] = useState(false)
    return <>
        <button className="button backup-trigger file-action" disabled={!props.selectedClassPk}
            onClick={() => setOpen(true)}>
            <svg viewBox="0 0 12 12" aria-hidden="true" shapeRendering="crispEdges">
                <path fill="currentColor" d="M5 0h2v5h3L6 9 2 5h3zM0 8h2v2h8V8h2v4H0z" />
            </svg>
            Выгрузить материалы
        </button>
        {open && <MaterialsDialog {...props} close={() => setOpen(false)} />}
    </>
}

function DateRange({ min, max, busy }: { min: string, max: string, busy: boolean }) {
    const [start, setStart] = useState(min)
    const [end, setEnd] = useState(max)
    return <>
        <label>С<InputDate label="С" defaultValue={start} onChange={setStart} min={min} max={end} disabled={busy} /></label>
        <label>По<InputDate label="По" defaultValue={end} onChange={setEnd} min={start} max={max} disabled={busy} /></label>
        <input type="hidden" name="start" value={start} />
        <input type="hidden" name="end" value={end} />
    </>
}

function MaterialsDialog({ selectedSubjectPk: subject, selectedClassPk: group, year, period: current, close }:
    Selection & { close: () => void }) {
    const { allLessons, allSubjects, allClasses } = useJournal()
    const [period, setPeriod] = useState(current)
    const senior = current.startsWith('s')
    const title = allClasses.find(c => c.pk === group)?.fields.title ?? ''
    const [login, setLogin] = useState(false)
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')
    const dates = selectYearLessons(allLessons, subject, group, year)
        .filter(l => periodFor(title, l.fields.quarter) === period).map(l => l.fields.date.toISOString().slice(0, 10))
    const min = dates[0], max = dates[dates.length - 1]

    async function download(form: FormData) {
        setBusy(true)
        setError('')
        try {
            await finishEdits()
            const post = async (method: string, body: FormData) => {
                const response = await fetch('/interface/' + method, {
                    method: 'POST', headers: { 'X-CSRFToken': csrfToken() }, body,
                })
                checkSession(response.status)
                if (!response.ok) {
                    const data = await response.json().catch(() => ({}))
                    if (data.login) setLogin(true)
                    throw new Error(data.error || 'Проверьте доступ к журналу.')
                }
                return response
            }
            if (login) {
                const credentials = new FormData()
                for (const key of ['username', 'password']) credentials.set(key, String(form.get(key)))
                await post('catalog_access', credentials)
                setLogin(false)
            }
            const body = new FormData()
            for (const [key, value] of Object.entries({ subject, group, period, year,
                start: form.get('start'), end: form.get('end') })) body.set(key, String(value))
            const response = await post('materials', body)
            const link = document.createElement('a')
            link.href = URL.createObjectURL(await response.blob())
            link.download = 'Материалы занятий ' + year + ' — ' + period[1] + (senior ? ' семестр.zip' : ' четверть.zip')
            link.click()
            setTimeout(() => URL.revokeObjectURL(link.href), 60000)
            close()
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : 'Не удалось скачать архив.')
        } finally { setBusy(false) }
    }

    return <Window98 title="Выгрузить материалы занятий" cancel={() => !busy && close()}>
        <form className="catalog-form" onSubmit={event => {
            event.preventDefault()
            download(new FormData(event.currentTarget))
        }}>
            <div>{allSubjects.find(s => s.pk === subject)?.fields.title} · {title}
                {' · '}{year}/{year + 1}</div>
            <label>{senior ? 'Семестр' : 'Четверть'}<select value={period} disabled={busy}
                onChange={event => { setPeriod(event.target.value); setError('') }}>
                {(senior ? ['s1', 's2'] : ['q1', 'q2', 'q3', 'q4']).map(p =>
                    <option key={p} value={p}>{p[1]}</option>)}
            </select></label>
            {dates.length ? <>
                <DateRange key={period} min={min} max={max} busy={busy} />
                <div>ZIP для проверки содержит личные данные. Храните его в защищённом месте.</div>
                {login && <>
                    <label>Имя пользователя<input required name="username" autoComplete="username" /></label>
                    <label>Пароль<input required type="password" name="password" autoComplete="current-password" /></label>
                </>}
                <button disabled={busy}>{busy ? 'Подождите…' : login ? 'Войти и скачать ZIP' : 'Скачать ZIP'}</button>
            </> : <div>В этом периоде пока нет занятий.</div>}
            {error && <div role="alert">{error}</div>}
        </form>
    </Window98>
}
