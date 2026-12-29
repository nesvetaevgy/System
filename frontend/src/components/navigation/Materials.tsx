import { useState } from 'react'
import { selectYearLessons } from '../../journalSelectors'
import { checkSession, csrfToken } from '../../session'
import { useJournal } from '../../useJournal'
import { finishEdits } from '../../utils'
import { Window98 } from '../dialog/Window98'

interface Selection {
    selectedSubjectPk: number
    selectedClassPk: number
    selectedQuarter: number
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

function MaterialsDialog({ selectedSubjectPk: subject, selectedClassPk: group, selectedQuarter, year, period, close }:
    Selection & { close: () => void }) {
    const { allLessons, allSubjects, allClasses } = useJournal()
    const [quarter, setQuarter] = useState(selectedQuarter)
    const [login, setLogin] = useState(false)
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')
    const dates = selectYearLessons(allLessons, subject, group, year)
        .filter(l => l.fields.quarter === quarter).map(l => l.fields.date.toISOString().slice(0, 10))
    const min = dates[0], max = dates[dates.length - 1]
    const first = selectedQuarter <= 2 ? 1 : 3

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
            for (const [key, value] of Object.entries({ subject, group, quarter, year,
                start: form.get('start'), end: form.get('end') })) body.set(key, String(value))
            const response = await post('materials', body)
            const link = document.createElement('a')
            link.href = URL.createObjectURL(await response.blob())
            link.download = 'Материалы занятий ' + min.slice(0, 4) + ' — ' + quarter + ' четверть.zip'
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
            <div>{allSubjects.find(s => s.pk === subject)?.fields.title} · {allClasses.find(c => c.pk === group)?.fields.title}
                {' · '}{year}/{year + 1}</div>
            {period.startsWith('s') ? <label>Четверть<select value={quarter} disabled={busy}
                onChange={event => { setQuarter(Number(event.target.value)); setError('') }}>
                {[first, first + 1].map(n => <option key={n}>{n}</option>)}
            </select></label> : <div>{quarter} четверть</div>}
            {dates.length ? <>
                <label>С<input key={'s' + quarter} type="date" name="start" min={min} max={max} defaultValue={min} required /></label>
                <label>По<input key={'e' + quarter} type="date" name="end" min={min} max={max} defaultValue={max} required /></label>
                <div>ZIP для проверки содержит личные данные. Храните его в защищённом месте.</div>
                {login && <>
                    <label>Имя пользователя<input required name="username" autoComplete="username" /></label>
                    <label>Пароль<input required type="password" name="password" autoComplete="current-password" /></label>
                </>}
                <button disabled={busy}>{busy ? 'Подождите…' : login ? 'Войти и скачать ZIP' : 'Скачать ZIP'}</button>
            </> : <div>В этой четверти пока нет занятий.</div>}
            {error && <div role="alert">{error}</div>}
        </form>
    </Window98>
}
