import { useDiary } from './useReview'

export function Review() {
    const { selected, message, busy, applying, confirm, cancel } = useDiary()
    if (!busy && !message && !selected.length) return null

    return <section className="diary-review" aria-label="Подтверждение изменений">
        <div className="diary-bar">
            {message && <span role="status">{message}</span>}
            {!!selected.length && <button className="accept" onClick={confirm} disabled={busy || applying}>
                {applying ? 'Сохранение…' : 'Подтвердить'}
            </button>}
            <button disabled={applying} onClick={cancel}>Не подтверждать</button>
        </div>
    </section>
}
