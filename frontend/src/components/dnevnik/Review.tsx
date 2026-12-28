import { useDiary } from './useReview'
import { formatDate } from '../../utils'

export function Review() {
    const { selected, report, message, busy, applying, confirm, cancel,
        missing, pending, checked, setChecked, themes, selectedThemes, skipped, setSkipped } = useDiary()
    if (!busy && !message && !report) return null
    const count = selected.reduce((total, change) => total + change.cells.length, 0)
    const columns = selected.filter(item => item.graph === null && !item.cells.length).length
    const ready = selected.length > 0 || pending.length > 0 || selectedThemes.length > 0
    const status = [missing.length && `Занятий — ${pending.length}`, themes.length && `Тем — ${selectedThemes.length}`,
        columns && `Граф — ${columns}`, count && `Отметок — ${count}`].filter(Boolean).join(' · ')
    function selectAll() {
        const dates = new Set(checked)
        const excluded = new Set(skipped)
        missing.forEach(item => dates.add(item.pk))
        themes.forEach(item => excluded.delete(item.lesson))
        setChecked(dates)
        setSkipped(excluded)
    }
    return <section className="diary-review" aria-label="Подтверждение изменений">
        {(missing.length > 0 || themes.length > 0) && <div className="diary-dates">
            {missing.length > 0 && <strong>Добавить занятия</strong>}
            {missing.map(({ pk, fields }) => <label key={pk}>
                <input type="checkbox" checked={checked.has(pk)} disabled={applying}
                    onChange={event => {
                        const next = new Set(checked)
                        if (event.target.checked) next.add(pk)
                        else next.delete(pk)
                        setChecked(next)
                    }} />
                {formatDate(fields.date)}{fields.theme && ` · ${fields.theme}`}
            </label>)}
            {themes.length > 0 && <strong>Темы по программе</strong>}
            {themes.map(({ lesson, date, before, theme }) => <label key={lesson}>
                <input type="checkbox" checked={!skipped.has(lesson)} disabled={applying}
                    onChange={event => {
                        const next = new Set(skipped)
                        if (event.target.checked) next.delete(lesson)
                        else next.add(lesson)
                        setSkipped(next)
                    }} />
                <span>{formatDate(new Date(date))} · {before && <><del>{before}</del> → </>}{theme}</span>
            </label>)}
        </div>}
        <div className="diary-bar">
            <span role="status">{message || status || 'Нет изменений для этого периода.'}</span>
            {(missing.length > 0 || themes.length > 0) && <button type="button" onClick={selectAll}
                disabled={applying || (pending.length === missing.length && selectedThemes.length === themes.length)}>
                Отметить все изменения
            </button>}
            {ready && <button className="accept" onClick={confirm} disabled={busy || applying}>
                {applying ? 'Сохранение…' : 'Подтвердить'}
            </button>}
            <button disabled={applying} onClick={cancel}>{ready ? 'Не подтверждать' : busy ? 'Отмена' : 'Закрыть'}</button>
        </div>
    </section>
}
