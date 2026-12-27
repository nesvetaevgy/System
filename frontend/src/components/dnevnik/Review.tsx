import { useDiary } from './useReview'

export function Review() {
    const { selected, report, message, busy, applying, confirm, cancel } = useDiary()
    if (!busy && !message && !report) return null
    const count = selected.reduce((total, change) => total + change.cells.length, 0)
    return <section className="diary-review" aria-label="Подтверждение изменений">
        <div className="diary-bar">
            <span role="status">{message || (count ? `К проверке — ${count}` : 'Нет изменений для этого периода.')}</span>
            {count > 0 && <button className="accept" onClick={confirm} disabled={busy || applying}>
                {applying ? 'Сохранение…' : 'Подтвердить'}
            </button>}
            <button disabled={applying} onClick={cancel}>{count ? 'Не подтверждать' : busy ? 'Отмена' : 'Закрыть'}</button>
        </div>
    </section>
}
